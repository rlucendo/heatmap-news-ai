"""Temporary: second reading of the terms of some sources, to draft config/sources.csv."""

import html
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.robotparser import RobotFileParser

from pipeline.http import HttpClient, SourceError

http = HttpClient(timeout=15, retries=1)
ASK = [
    ("OpenAI", "https://openai.com/policies/row-terms-of-use/", r"programmatic|automatic|extract|websites?|our services include|What you cannot"),
    ("Anthropic", "https://www.anthropic.com/legal/consumer-terms", r"the .Services|website|crawl|personal"),
    ("Crunchbase", "https://about.crunchbase.com/terms-of-service", r"excerpt|fair use|criticism|news reporting|commercial|personal|compet"),
    ("Hacker News API", "https://github.com/HackerNews/API", r"licen[sc]e|rate limit|terms|use of the|MIT|partnership"),
    ("Hacker News", "https://www.ycombinator.com/legal/", r"scrape|commercial purposes|\\bAPI\\b|Hacker News"),
    ("Mistral", "https://legal.mistral.ai/terms", r"."),
    ("Mistral legal", "https://mistral.ai/legal", r"."),
    ("Meta legal", "https://research.meta.ai/blog/muse-glimmer-1-5", r"terms|privacy|copyright|\u00a9"),
    ("Meta about", "https://about.meta.com/terms/", r"."),
    ("The Decoder home", "https://the-decoder.com/", r"terms|imprint|legal|copyright|licen[sc]|\u00a9"),
    ("Import AI", "https://jack-clark.net/", r"copyright|\u00a9|licen[sc]e|creative commons"),
    ("Simon Willison", "https://simonwillison.net/", r"copyright|\u00a9|licen[sc]e|creative commons"),
    ("Latent Space", "https://www.latent.space/", r"copyright|\u00a9|licen[sc]e|terms"),
    ("Interconnects", "https://www.interconnects.ai/", r"copyright|\u00a9|licen[sc]e|terms"),
    ("Hugging Face", "https://huggingface.co/terms-of-service", r"scrap|automated|\\bAPI\\b|commercial"),
    ("Hugging Face blog", "https://huggingface.co/blog", r"copyright|licen[sc]e|\u00a9"),
    ("Google blog", "https://blog.google/technology/ai/", r"copyright|terms|\u00a9"),
    ("Microsoft Research", "https://www.microsoft.com/en-us/research/blog/", r"terms of use|copyright|\u00a9"),
    ("AWS", "https://aws.amazon.com/terms/", r"data mining|commercial|creative commons|blog|RSS"),
    ("Vox", "https://www.voxmedia.com/legal/terms-of-use", r"artificial intelligence|machine learning|\\bAI\\b|RSS|robot|link to"),
    ("SiliconANGLE", "https://siliconangle.com/terms-of-use/", r"You must not|redistribut|commercial|RSS|link"),
    ("Substack", "https://substack.com/content", r"copyright|reproduc"),
]
ROBOTS = [
    ("The Verge", "https://www.theverge.com", "/rss/ai-artificial-intelligence/index.xml"),
    ("TechCrunch", "https://techcrunch.com", "/category/artificial-intelligence/feed/"),
    ("GitHub", "https://github.com", "/ollama/ollama/releases.atom"),
    ("Simon Willison", "https://simonwillison.net", "/atom/everything/"),
    ("Crunchbase News", "https://news.crunchbase.com", "/sections/ai/feed/"),
    ("SiliconANGLE", "https://siliconangle.com", "/category/ai/feed/"),
    ("The Decoder", "https://the-decoder.com", "/feed/"),
    ("Latent Space", "https://www.latent.space", "/feed"),
    ("Interconnects", "https://www.interconnects.ai", "/feed"),
    ("Hugging Face", "https://huggingface.co", "/api/daily_papers"),
    ("Microsoft", "https://www.microsoft.com", "/en-us/research/feed/"),
    ("AWS", "https://aws.amazon.com", "/blogs/machine-learning/feed/"),
    ("OpenAI", "https://openai.com", "/news/rss.xml"),
    ("Google", "https://blog.google", "/technology/ai/rss/"),
    ("Import AI", "https://jack-clark.net", "/feed/"),
    ("Mistral", "https://mistral.ai", "/news/rss"),
    ("Commission", "https://digital-strategy.ec.europa.eu", "/en/rss.xml"),
    ("DeepMind", "https://deepmind.google", "/blog/rss.xml"),
]


def text_of(body: bytes) -> list[str]:
    text = body.decode("utf-8", "replace")
    text = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", text)
    text = re.sub(r"(?i)</?(p|li|div|h\d|br|tr|section|dd|dt)\b[^>]*>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return [re.sub(r"\s+", " ", line).strip() for line in text.splitlines() if line.strip()]


def ask(entry) -> str:
    name, url, pattern = entry
    out = [f"== ASK {name} {url}"]
    try:
        lines = text_of(http.get(url))
    except SourceError as error:
        return "\n".join([*out, f"  {error}"])
    shown = 0
    for line in dict.fromkeys(lines):
        for match in list(re.finditer(pattern, line, re.I))[:1]:
            if shown < 14:
                start = max(0, match.start() - 260)
                out.append(f"    * {line[start:start + 560]}")
                shown += 1
    return "\n".join(out)


def robots(entry) -> str:
    name, site, path = entry
    try:
        body = http.get(f"{site}/robots.txt").decode("utf-8", "replace")
    except SourceError as error:
        return f"== ROBOTS {name}: {error}"
    rules = RobotFileParser()
    rules.parse(body.splitlines())
    agents = ("ai-news-map", "ClaudeBot", "Claude-User", "GPTBot")
    allowed = {agent: rules.can_fetch(agent, site + path) for agent in agents}
    comments = [line.strip()[:260] for line in body.splitlines() if line.strip().startswith("#")][:8]
    return "\n".join([f"== ROBOTS {name} {path}: {allowed}", *[f"    {c}" for c in comments]])


with ThreadPoolExecutor(8) as pool:
    for block in [*pool.map(ask, ASK), *pool.map(robots, ROBOTS)]:
        print(block)
