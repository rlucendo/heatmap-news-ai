"""Temporary: do the candidate feeds work, how much do they publish and what does robots.txt say."""
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from pipeline.http import USER_AGENT, HttpClient, SourceError
from pipeline.sources.rss import ACCEPT, parse

C = """press|AI News (site)|https://www.artificialintelligence-news.com/feed/rss/
press|InfoWorld|https://www.infoworld.com/feed/
press|Computerworld|https://www.computerworld.com/feed/
press|AIwire|https://www.aiwire.net/feed/
press|TechXplore ML|https://techxplore.com/rss-feed/machine-learning-ai-news/
press|heise online EN|https://www.heise.de/en/rss/news-atom.xml
press|TestingCatalog|https://www.testingcatalog.com/rss/
press|Analytics India Magazine|https://analyticsindiamag.com/feed/
press|Tech Policy Press|https://www.techpolicy.press/rss/feed.xml
press|Semafor|https://www.semafor.com/rss.xml
press|BleepingComputer|https://www.bleepingcomputer.com/feed/
press|The Hacker News (security)|https://feeds.feedburner.com/TheHackersNews
press|Gizmodo AI|https://gizmodo.com/category/artificial-intelligence/feed
press|TechRadar AI|https://www.techradar.com/feeds/tag/artificial-intelligence
press|Euronews Next|https://www.euronews.com/rss?level=vertical&name=next
press|Business Insider AI|https://www.businessinsider.com/artificial-intelligence/rss
press|Neowin|https://www.neowin.net/news/rss/
press|9to5Google|https://9to5google.com/guides/gemini/feed/
press|Fast Company AI|https://www.fastcompany.com/section/artificial-intelligence/rss
press|Rest of World|https://restofworld.org/feed/latest/
press|HPCwire|https://www.hpcwire.com/feed/
press|MIT News AI|https://news.mit.edu/rss/topic/artificial-intelligence2
press|DataCenterDynamics|https://www.datacenterdynamics.com/en/rss/
press|The Batch alternative (AlphaSignal)|https://alphasignal.ai/rss
vendor|LangChain (site)|https://www.langchain.com/blog/rss.xml
vendor|Microsoft Source AI|https://news.microsoft.com/source/topics/ai/feed/
vendor|Microsoft blog|https://blogs.microsoft.com/feed/
vendor|Azure blog|https://azure.microsoft.com/en-us/blog/feed/
vendor|Google Developers (rss)|https://developers.googleblog.com/rss/
vendor|Google Cloud all|https://cloudblog.withgoogle.com/rss/
vendor|Amazon Science|https://www.amazon.science/index.rss
vendor|Snowflake|https://www.snowflake.com/feed/
vendor|Elastic|https://www.elastic.co/blog/feed
vendor|Supabase|https://supabase.com/rss.xml
vendor|Replicate|https://replicate.com/blog/rss
vendor|OpenRouter|https://openrouter.ai/blog/rss
vendor|Perplexity|https://www.perplexity.ai/hub/rss.xml
vendor|xAI|https://x.ai/news/rss.xml
vendor|Salesforce AI|https://www.salesforce.com/blog/feed/
vendor|IBM Research|https://research.ibm.com/rss
vendor|Figma|https://www.figma.com/blog/feed/atom.xml
vendor|Stack Overflow blog|https://stackoverflow.blog/feed/
vendor|Trail of Bits|https://blog.trailofbits.com/feed/
news|Zvi|https://thezvi.wordpress.com/feed/
news|Pragmatic Engineer|https://blog.pragmaticengineer.com/rss/
news|Ben's Bites|https://www.bensbites.com/feed
news|Tomasz Tunguz|https://tomtunguz.com/index.xml
news|Normal Tech|https://www.normaltech.ai/feed
news|BAIR|https://bair.berkeley.edu/blog/feed.xml"""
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
    for i in sorted(ai, key=lambda i: i.published, reverse=True)[:7]:
        print(f"##{name}|{i.published:%m-%d %H:%M}|{(i.title or '')[:120]}")

TERMS = """InfoQ|https://www.infoq.com/terms-and-conditions
MarkTechPost|https://www.marktechpost.com/terms-conditions/
MarkTechPost privacy|https://www.marktechpost.com/privacy-policy/
Techmeme|https://www.techmeme.com/about
Techmeme robots|https://www.techmeme.com/robots.txt
Tom's Hardware (Future)|https://www.futureplc.com/terms-conditions/
Tom's Hardware robots|https://www.tomshardware.com/robots.txt
404 Media|https://www.404media.co/terms-of-service/
404 Media terms|https://www.404media.co/terms/
Axios|https://www.axios.com/terms
Axios robots|https://www.axios.com/robots.txt
The Next Web|https://thenextweb.com/terms-of-service
The Next Web about|https://thenextweb.com/terms
Decrypt|https://decrypt.co/terms-of-use
Decrypt terms|https://decrypt.co/terms
Engadget (Yahoo)|https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html
Cloudflare|https://www.cloudflare.com/website-terms/
Databricks|https://www.databricks.com/legal/terms-of-use
Vercel|https://vercel.com/legal/terms
NVIDIA|https://www.nvidia.com/en-us/about-nvidia/terms-of-service/
Docker|https://www.docker.com/legal/docker-terms-service/
InfoWorld (Foundry)|https://foundryco.com/terms-of-service-agreement/
TestingCatalog|https://www.testingcatalog.com/terms/
Analytics India|https://analyticsindiamag.com/terms-of-use/
heise|https://www.heise.de/en/news-feeds
BleepingComputer|https://www.bleepingcomputer.com/terms-of-use/
GitHub RSS|https://docs.github.com/en/site-policy/github-terms/github-terms-of-service"""
KEY = re.compile(r"robot|spider|scrap|crawl|automated|data mining|text and data|machine learning|artificial intelligence|\bAI\b|\bRSS\b|feeds?\b|commercial|headline|syndicat|excerpt|\blink(s|ing)? to\b", re.I)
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
    for s in hits[:14]:
        print(f"%%   - {s[:420]}")
