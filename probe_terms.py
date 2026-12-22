"""Temporary: passages about reuse in the terms of each source, to draft config/sources.csv."""

import html
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from pipeline.http import HttpClient, SourceError
from pipeline.sources import load_sources

TERMS = {
    "Hugging Face": ["https://huggingface.co/terms-of-service", "https://huggingface.co/content-policy"],
    "Hacker News": ["https://www.ycombinator.com/legal/", "https://hn.algolia.com/api", "https://github.com/HackerNews/API"],
    "Ollama": ["https://ollama.com/terms"],
    "OpenAI": ["https://openai.com/policies/row-terms-of-use/", "https://openai.com/policies/terms-of-use/"],
    "Anthropic": ["https://www.anthropic.com/legal/consumer-terms", "https://www.anthropic.com/legal/website-terms-of-use"],
    "Google": ["https://policies.google.com/terms?hl=en&gl=ES", "https://deepmind.google/about/terms-of-service/"],
    "Meta": ["https://www.facebook.com/legal/automated_data_collection_terms", "https://www.facebook.com/legal/terms", "https://opensource.fb.com/legal/terms/"],
    "Mistral": ["https://legal.mistral.ai/terms", "https://mistral.ai/terms", "https://mistral.ai/legal"],
    "Microsoft": ["https://www.microsoft.com/en-us/legal/terms-of-use"],
    "AWS": ["https://aws.amazon.com/terms/"],
    "TechCrunch": ["https://techcrunch.com/rss-terms-of-use/", "https://techcrunch.com/terms-of-service/"],
    "The Decoder": ["https://the-decoder.com/imprint/", "https://the-decoder.com/legal-notice/", "https://the-decoder.com/terms-and-conditions/", "https://the-decoder.com/about/"],
    "The Verge": ["https://www.voxmedia.com/legal/terms-of-use", "https://www.voxmedia.com/pages/terms-of-use"],
    "Crunchbase": ["https://about.crunchbase.com/terms-of-service", "https://news.crunchbase.com/about-news/"],
    "SiliconANGLE": ["https://siliconangle.com/terms-of-use/"],
    "Import AI": ["https://jack-clark.net/about/", "https://jack-clark.net/"],
    "Substack": ["https://substack.com/tos", "https://www.latent.space/about", "https://www.interconnects.ai/about"],
    "Simon Willison": ["https://simonwillison.net/about/"],
    "European Commission": ["https://commission.europa.eu/legal-notice_en", "https://digital-strategy.ec.europa.eu/en/pages/legal-notice"],
}
WORDS = re.compile(
    r"non-?commercial|commercial (?:use|purpose)|\bRSS\b|\bfeeds?\b|scrap(?:e|ing)|crawl|spider|automated (?:means|access|data)"
    r"|robots?\.txt|data mining|machine learning|artificial intelligence|train(?:ing)? (?:any|an|AI|of)|creative commons|CC[- ]BY"
    r"|personal(?:,)? (?:and )?(?:non|use)|reproduc|republish|redistribut|syndicat|attribution|reuse|re-use",
    re.I,
)
http = HttpClient(timeout=15, retries=1)


def text_of(body: bytes) -> list[str]:
    text = body.decode("utf-8", "replace")
    text = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", text)
    text = re.sub(r"(?i)</?(p|li|div|h\d|br|tr|section|dd|dt)\b[^>]*>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return [re.sub(r"\s+", " ", line).strip() for line in text.splitlines() if line.strip()]


def terms(name: str) -> str:
    out = [f"== TERMS {name}"]
    for url in TERMS[name]:
        try:
            lines = text_of(http.get(url))
        except SourceError as error:
            out.append(f"  {url} -> {error}")
            continue
        out.append(f"  {url} -> {sum(map(len, lines))} chars")
        shown = 0
        for line in dict.fromkeys(lines):
            match = WORDS.search(line)
            if match and len(line) > 40 and shown < 16:
                start = max(0, match.start() - 220)
                out.append(f"    * {line[start:start + 480]}")
                shown += 1
    return "\n".join(out)


def signals(source) -> str:
    out = [f"== SIGNALS {source.name}"]
    endpoint = source.endpoint.split("#")[0]
    parts = urlsplit(endpoint)
    try:
        robots = http.get(f"{parts.scheme}://{parts.netloc}/robots.txt").decode("utf-8", "replace")
        for line in robots.splitlines():
            if re.search(r"content-signal|ai-input|ai-train|tdm|license", line, re.I):
                out.append(f"  robots: {line.strip()[:300]}")
        bots = [b for b in ("ClaudeBot", "Claude-User", "GPTBot", "ChatGPT-User", "CCBot", "Google-Extended", "anthropic-ai", "PerplexityBot") if re.search(rf"user-agent:\s*{b}\b", robots, re.I)]
        out.append(f"  robots names AI bots: {bots}")
    except SourceError as error:
        out.append(f"  robots: {error}")
    if source.adapter == "rss":
        try:
            head = http.get(endpoint).decode("utf-8", "replace")
            for tag in ("copyright", "rights", "license", "creativeCommons:license", "cc:license"):
                for value in re.findall(rf"<{tag}\b[^>]*>(.*?)</{tag}>", head[:200000], re.S)[:1]:
                    out.append(f"  feed <{tag}>: {value.strip()[:300]}")
        except SourceError as error:
            out.append(f"  feed: {error}")
    return "\n".join(out)


with ThreadPoolExecutor(8) as pool:
    for block in pool.map(terms, TERMS):
        print(block)
    seen, unique = set(), []
    for s in load_sources():
        host = urlsplit(s.endpoint).netloc
        if s.enabled and (host, s.adapter) not in seen:
            seen.add((host, s.adapter))
            unique.append(s)
    for block in pool.map(signals, unique):
        print(block)
sys.stdout.flush()
