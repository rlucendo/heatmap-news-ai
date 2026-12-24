"""Temporary: do the candidate feeds work, how much do they publish and what does robots.txt say."""
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from pipeline.http import USER_AGENT, HttpClient, SourceError
from pipeline.sources.rss import ACCEPT, parse

C = """press|Techmeme|https://www.techmeme.com/feed.xml
press|TestingCatalog|https://www.testingcatalog.com/rss/
press|MarkTechPost|https://www.marktechpost.com/feed/
press|Tom's Hardware AI|https://www.tomshardware.com/feeds/tag/artificial-intelligence
press|InfoQ AI|https://feed.infoq.com/ai-ml-data-eng/
press|AlphaSignal|https://alphasignal.ai/rss
press|Analytics India Magazine|https://analyticsindiamag.com/feed/
press|The Next Web|https://thenextweb.com/feed
press|Decrypt|https://decrypt.co/feed
press|Axios|https://api.axios.com/feed/
press|404 Media|https://www.404media.co/rss/
press|The Hacker News (security)|https://feeds.feedburner.com/TheHackersNews
press|Tech Policy Press|https://www.techpolicy.press/rss/feed.xml
press|TechRadar AI|https://www.techradar.com/feeds/tag/artificial-intelligence
vendor|GitHub Changelog|https://github.blog/changelog/feed/
vendor|GitHub Blog AI|https://github.blog/ai-and-ml/feed/
vendor|Vercel|https://vercel.com/atom
vendor|LangChain|https://www.langchain.com/blog/rss.xml
vendor|AWS What's New|https://aws.amazon.com/about-aws/whats-new/recent/feed/
vendor|Google Cloud AI|https://cloudblog.withgoogle.com/products/ai-machine-learning/rss/
vendor|Google Research|https://research.google/blog/rss/
vendor|Azure blog|https://azure.microsoft.com/en-us/blog/feed/
vendor|Snowflake|https://www.snowflake.com/feed/
vendor|IBM Research|https://research.ibm.com/rss
vendor|Stack Overflow blog|https://stackoverflow.blog/feed/
news|Zvi|https://thezvi.wordpress.com/feed/
comm|Lobsters AI|https://lobste.rs/t/ai.rss"""
AI = re.compile(r"\b(A\.?I\.?|LLMs?|GPT|Claude|Gemini|OpenAI|Anthropic|agents?|agentic|models?|machine learning|chatbots?|Copilot|Mistral|DeepSeek|Qwen|Llama|Nvidia|neural|inference|Codex|MCP|Grok|xAI|superintelligence|robots?)\b", re.I)
TOP = ["Perplexity", "Mistral", "Gemini", "Skydive", "DeepSeek", r"(Sonnet|Opus) 5\.6", "Roam|Earendil", "Kimi", "Muse", "Instinct", "Voyager|GPT-Ada", "INTELLECT-4|Prime Intellect", "METR", "ZDR|OpenRouter", "safety case", "swarm"]
BOTS = ("ClaudeBot", "anthropic-ai", "GPTBot", "CCBot", "Google-Extended")
http = HttpClient(retries=1)
now = datetime.now(UTC)
robots = {}
for line in C.splitlines():
    kind, name, url = line.split("|", 2)
    host = f"{urlsplit(url).scheme}://{urlsplit(url).netloc}"
    try:
        items = parse(http.get(url, headers={"Accept": ACCEPT}))
    except (SourceError, OSError, ValueError) as error:
        print(f"@@{kind}|{name}|FAIL {str(error)[:90]}")
        continue
    dated = [i for i in items if i.published]
    last = max((i.published for i in dated), default=None)
    week = [i for i in dated if i.published > now - timedelta(days=7)]
    four = [i for i in dated if i.published > now - timedelta(days=4)]
    ai = [i for i in week if AI.search(i.title or "")]
    hits = [t for t in TOP if any(re.search(t, i.title or "", re.I) for i in week)]
    site = f"{urlsplit(items[0].url).scheme}://{urlsplit(items[0].url).netloc}" if items and items[0].url else host
    if site not in robots:
        try:
            robots[site] = http.get(site + "/robots.txt").decode("utf-8", "replace")
        except (SourceError, OSError) as error:
            robots[site] = f"ERR {error}"
    text = robots[site]
    from urllib.robotparser import RobotFileParser
    rp = RobotFileParser(); rp.parse(text.splitlines())
    allowed = rp.can_fetch(USER_AGENT, items[0].url) if items else None
    blocked = [b for b in BOTS if re.search(rf"^user-agent:\s*{b}\b", text, re.I | re.M) and not rp.can_fetch(b, items[0].url)]
    hours = sorted(i.published.hour for i in week)
    print(f"@@{kind}|{name}|ok|{len(items)}|7d {len(week)}|AI {len(ai)}|4d {len(four)}|last {last:%m-%d %H:%M}|us {'yes' if allowed else 'NO'}|blocks {','.join(blocked) or '-'}|tops {';'.join(hits) or '-'}" if last else f"@@{kind}|{name}|ok|{len(items)}|no dates")
    for i in sorted(ai, key=lambda i: i.published, reverse=True)[:45]:
        print(f"##{name}|{i.published:%m-%d %H:%M}|{(i.title or '')[:150]}|{i.url[:110]}")

TERMS = """InfoQ|https://www.infoq.com/terms-and-conditions
MarkTechPost|https://www.marktechpost.com/privacy-policy/
TestingCatalog|https://www.testingcatalog.com/terms/
Future plc|https://www.futureplc.com/terms-conditions/
Future plc 2|https://www.futureplc.com/website-terms-conditions/
Tom's Hardware terms|https://www.tomshardware.com/about-us
AlphaSignal|https://alphasignal.ai/terms
AlphaSignal 2|https://alphasignal.ai/terms-of-service
LangChain|https://www.langchain.com/terms-of-service
The Next Web|https://thenextweb.com/legal
The Next Web 2|https://thenextweb.com/about
Decrypt|https://decrypt.co/terms-of-service
Axios|https://www.axios.com/terms-of-use
404 Media|https://www.404media.co/terms-of-use/
Tech Policy Press|https://www.techpolicy.press/about/
Tech Policy Press 2|https://www.techpolicy.press/terms-of-use/
The Hacker News|https://thehackernews.com/p/terms-of-use.html
The Hacker News privacy|https://thehackernews.com/p/privacy-policy.html
Stack Overflow|https://stackoverflow.com/legal/terms-of-service/public
Techmeme RSS page|https://www.techmeme.com/about
Lobsters|https://lobste.rs/about
Analytics India|https://analyticsindiamag.com/terms-and-conditions/"""
KEY = re.compile(r"robot|spider|scrap|crawl|automated|data mining|text and data|\bRSS\b|commercial|syndicat|excerpt|reproduc|republish|redistribut|personal use|prior written|without (the )?(express|permission)|copyright|licen[sc]e", re.I)
import html as H
for line in TERMS.splitlines():
    name, url = line.split("|", 1)
    try:
        body = http.get(url).decode("utf-8", "replace")
    except (SourceError, OSError) as error:
        print(f"%%{name}|FAIL {str(error)[:80]}"); continue
    if url.endswith("robots.txt"):
        text = "\n".join(l for l in body.splitlines() if re.search("user-agent|disallow: /$|claude|anthropic|gpt|ccbot|license|terms|^#", l, re.I))[:1500]
        print(f"%%{name}|" + text.replace("\n", " / ")); continue
    text = re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", " ", body))))
    hits = [s.strip() for s in re.split(r"(?<=[.;])\s", text) if KEY.search(s) and len(s) > 40]
    print(f"%%{name}|{len(text)} chars, {len(hits)} sentences")
    for s in hits[:16]:
        print(f"%%   - {s[:520]}")
