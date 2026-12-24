"""Temporary: do the candidate feeds work, how much do they publish and what does robots.txt say."""
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from pipeline.http import USER_AGENT, HttpClient, SourceError
from pipeline.sources.rss import ACCEPT, parse

C = """press|Ars Technica AI|https://arstechnica.com/ai/feed/
press|MIT Technology Review AI|https://www.technologyreview.com/topic/artificial-intelligence/feed
press|WIRED AI|https://www.wired.com/feed/tag/ai/latest/rss
press|The Register AI|https://www.theregister.com/software/ai_ml/headlines.atom
press|InfoQ AI|https://feed.infoq.com/ai-ml-data-eng/
press|IEEE Spectrum AI|https://spectrum.ieee.org/feeds/topic/artificial-intelligence.rss
press|The Guardian AI|https://www.theguardian.com/technology/artificialintelligenceai/rss
press|MarkTechPost|https://www.marktechpost.com/feed/
press|AI News (artificialintelligence-news)|https://www.artificialintelligence-news.com/feed/
press|ZDNET AI|https://www.zdnet.com/topic/artificial-intelligence/rss.xml
press|404 Media|https://www.404media.co/rss/
press|CNBC Technology|https://www.cnbc.com/id/19854910/device/rss/rss.html
press|BBC Technology|https://feeds.bbci.co.uk/news/technology/rss.xml
press|The New Stack|https://thenewstack.io/feed/
press|Techmeme|https://www.techmeme.com/feed.xml
press|Sifted|https://sifted.eu/feed
press|Tech.eu|https://tech.eu/feed/
press|Tom's Hardware AI|https://www.tomshardware.com/feeds/tag/artificial-intelligence
press|Engadget|https://www.engadget.com/rss.xml
press|VentureBeat (other feed)|https://venturebeat.com/feed/
press|Axios|https://api.axios.com/feed/
press|The Next Web|https://thenextweb.com/feed
press|Decrypt AI|https://decrypt.co/feed
press|SD Times|https://sdtimes.com/feed/
vendor|GitHub Changelog|https://github.blog/changelog/feed/
vendor|GitHub Blog AI|https://github.blog/ai-and-ml/feed/
vendor|Cloudflare AI|https://blog.cloudflare.com/tag/ai/rss/
vendor|NVIDIA Blog|https://blogs.nvidia.com/feed/
vendor|NVIDIA Developer|https://developer.nvidia.com/blog/feed/
vendor|Google Developers|https://developers.googleblog.com/feeds/posts/default
vendor|Google Research|https://research.google/blog/rss/
vendor|Google Cloud AI|https://cloudblog.withgoogle.com/products/ai-machine-learning/rss/
vendor|Microsoft Foundry|https://devblogs.microsoft.com/foundry/feed/
vendor|Microsoft AI blog|https://blogs.microsoft.com/ai/feed/
vendor|Microsoft Agent Framework|https://devblogs.microsoft.com/agent-framework/feed/
vendor|VS Code|https://code.visualstudio.com/feed.xml
vendor|AWS What's New|https://aws.amazon.com/about-aws/whats-new/recent/feed/
vendor|Apple ML|https://machinelearning.apple.com/rss.xml
vendor|LangChain|https://blog.langchain.com/rss/
vendor|Databricks|https://www.databricks.com/feed
vendor|Vercel|https://vercel.com/atom
vendor|Cohere|https://cohere.com/blog/rss.xml
vendor|Qwen|https://qwenlm.github.io/blog/index.xml
vendor|PyTorch|https://pytorch.org/feed/
vendor|vLLM|https://blog.vllm.ai/feed.xml
vendor|Claude Code releases|https://github.com/anthropics/claude-code/releases.atom
vendor|Cursor changelog|https://cursor.com/changelog/rss.xml
vendor|Together AI|https://www.together.ai/blog/rss.xml
vendor|Meta Engineering|https://engineering.fb.com/feed/
vendor|JetBrains AI|https://blog.jetbrains.com/ai/feed/
vendor|Red Hat AI|https://www.redhat.com/en/rss/blog/channel/artificial-intelligence
vendor|Docker|https://www.docker.com/blog/feed/
news|Ahead of AI|https://magazine.sebastianraschka.com/feed
news|Last Week in AI|https://lastweekin.ai/feed
news|TLDR AI|https://tldr.tech/api/rss/ai
news|One Useful Thing|https://www.oneusefulthing.org/feed
news|The Gradient|https://thegradient.pub/rss/
news|METR|https://metr.org/feed.xml
comm|Lobsters AI|https://lobste.rs/t/ai.rss
comm|Product Hunt|https://www.producthunt.com/feed
reg|EU AI Act Newsletter|https://artificialintelligenceact.substack.com/feed
reg|NIST AI|https://www.nist.gov/news-events/artificial-intelligence/rss.xml"""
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
