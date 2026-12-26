# AI News Map · Phase 1 brief

## Goal

Publish every morning, with no manual work, a visual map of what's new in the AI industry (news, tools, models, research, labs to try out and new sources) and keep a historical archive that can be browsed and searched.

- **Audience:** anyone with the link. It's an open-source repo and a static site on GitHub Pages.
- **Cost:** only the Claude API tokens of the daily pipeline, paid by the repo owner. Visitors cost nothing because they only read JSON files.
- **Visual reference:** the site itself. `prototype/index.html`, edition 0 made by hand, is where its visual language comes from (treemap, colors by horizon, detail panel, ranking).
- **Language:** everything that is published is in English (UI, generated content, config, docs, code). Dates shown to readers use the English format (`Dec 17`).

## What's already in the repo

| Path | What it is |
| --- | --- |
| `prototype/index.html` | Edition 0: a self-contained page with treemap, filters, detail, ranking and rubric. It embeds edition 0 in schema v1, but its code is a quick sketch: take it as the design, not as code to reuse as-is. |
| `data/editions/2026-12-21.json` | Edition 0 in this brief's schema v1. It's the first fixture. |
| `config/sources.csv` | 49 sources with category, weight, access type, endpoint and status. Every one has been decided: `tested` sources are read each morning, and the notes say why the others are `discarded` or `out of MVP`. |
| `config/rubric.yaml` | Weights, criteria, penalties, horizons, types and the reader profile for the LLM. |
| `config/entities.yaml` | Entity families with aliases for the search. |

## Architecture

```
GitHub Actions (08:00, 13:30 and 20:30, Europe/Madrid)
  └─ pipeline (Python)
       1. fetch       RSS and APIs from config/sources.csv → raw items
       2. normalize   canonical URL, date, source, title, short excerpt
       3. window      only what was published since the previous edition
       4. dedupe      group duplicates (URL + title similarity + LLM confirmation in doubtful cases)
       5. signals     coverage (number of sites that write about it) and traction (percentiles per source)
       6. enrich      Claude: type, horizon, entities, summary, why it matters, fit, applicability, impact, penalty
       7. score       relevance according to config/rubric.yaml
       8. build       data/editions/YYYY-MM-DD.json, data/index-YYYY.json, data/entities.json
  └─ commit data/ to main
  └─ deploy site/ + data/ to GitHub Pages
```

## Repo structure

```
pipeline/            fetch.py, normalize.py, window.py, dedupe.py, attention.py, signals.py, enrich.py, score.py, build.py, cli.py,
                     http.py, robots.py, models.py, history.py, originality.py, blocklist.py, archive.py, claude.py,
                     validate.py, build_site.py
pipeline/sources/    one adapter per access type (rss.py, hn.py, hf_papers.py, github_search.py, …)
site/                index.html, about.html, about.js, privacy.html (of the Android app), app.js (editions), search.js, map.js, mapfit.js, treemap.js, controls.js,
                     panel.js, detail.js, list.js, rubric.js, dom.js, labels.js, format.js, theme.js, styles.css, the icons,
                     fonts/, vendor/ (MiniSearch)
data/editions/       one edition per day, which its updates make grow
data/index-YYYY.json lightweight index of every item, one file per year (for the archive and the search)
data/entities.json   entities seen, with count and first and last appearance, plus the families
config/              sources.csv, rubric.yaml, entities.yaml, pipeline.yaml, site.yaml, blocklist.yaml, prompts/
tests/               tests and tests/fixtures/ (recorded responses from the sources and the LLM)
schemas/             edition.schema.json, index.schema.json
.github/workflows/   daily.yml, clock.yml, telegram.yml, alert.yml, heartbeat.yml, ci.yml, pages.yml, sources-check.yml
```

## Data schema v1

Edition (`data/editions/YYYY-MM-DD.json`), as in the fixture:

```json
{
  "schema_version": 3,
  "edition_id": "2026-12-21",
  "published_at": "2026-12-21T08:00:00+01:00",
  "window": {"from": "2026-12-14", "to": "2026-12-21"},
  "weights": {"coverage": 0.25, "traction": 0.2, "fit": 0.25, "applicability": 0.15, "impact": 0.15},
  "items": [{
    "id": "perplexity-eng",
    "short_name": "Perplexity for Engineering",
    "title": "…", "org": "Perplexity",
    "date": "2026-12-17", "date_label": "Dec 17",
    "type": "tool", "horizon": "H1",
    "tags": ["Mac and CLI"],
    "entities": ["Perplexity", "Claude Opus 5.5"],
    "summary": "2-3 original sentences", "why": "1 sentence",
    "scores": {"coverage": 90, "traction": 80, "fit": 90, "applicability": 80, "impact": 70},
    "penalty": 0, "relevance": 83.5, "cluster_size": 1,
    "sources": [{"name": "9to5Mac", "url": "https://…"}]
  }]
}
```

- `schema_version`: 3 since Dec 24, 2026. Version 2 added the optional `added` of an item, the time of the update that put it on the map. Version 3 adds the optional `more_coverage` of the edition: the links of other outlets that covered on that day a story of an earlier edition, `[{"id": "<id>", "sources": [{"name": "…", "url": "…"}]}]`. The older versions are still valid.
- `id`: a stable slug in English. No two stories share one, in any edition. If a story comes back in another edition with something new, it keeps its `id` and adds `"follow_up_of": "<id>"`.
- `type`: `tool`, `model`, `research`, `source`, `news` or `lab`.
- `horizon`: `H1` (Ready now), `H2` (Emerging) or `H3` (Long term).
- `date_label`: the date as readers see it, in English format: `Dec 17`, `Dec 9–14`, `week of Dec 14`.

Index (`data/index-YYYY.json`, schema in `schemas/index.schema.json`): one lightweight record per item and edition (`id`, `edition_id`, `date`, `short_name`, `title`, `org`, `type`, `horizon`, `entities`, `tags`, `relevance` and the first 160 characters of `summary`), newest edition first. It is split by year from the start (`index-2026.json`, `index-2027.json`…): at 30 items a day a single file would pass 2 MB in about six months. The site's manifest lists the files.

Entities (`data/entities.json`, schema in `schemas/entities.schema.json`): every entity tagged on an item, with how many items carry it, when it was first and last seen and its family; and the families of `config/entities.yaml` with their aliases and how many items carry one of their entities. An entity belongs to a family when one of the family's aliases appears in its name as a whole word ("Claude Opus 5.5" → Claude).

`python -m pipeline run` rebuilds both after writing the edition, and the daily workflow publishes them with it. `python -m pipeline archive` rebuilds them by hand.

## Sources and fetching

- `config/sources.csv` has an `adapter` column: `rss` (any RSS or Atom feed), `hn` (Hacker News through Algolia), `hf_papers` (Hugging Face Daily Papers), `hf_trending` (new models that are trending on Hugging Face), `github_search` (GitHub search API), `techmeme` (Techmeme) or `sitemap` (sites without a feed). A source is fetched only when it names an adapter and its status isn't `discarded` or `out of MVP`. Its `endpoint` must then be a plain https URL; the GitHub one holds a `DATE` placeholder for the start of the window, and the sitemap ones end with the section to follow (`#/news/`).
- The `hf_trending` adapter keeps the models under 10 days old that aren't copies of other ones (quantized, merged, or without their safeguards), and asks for the card of each one, because the list only has names. The list doesn't say when a model was released, so its date is the day it was seen trending, and the map adds "· trending" to it. The updates of the day don't read it again (`once_a_day` in `config/pipeline.yaml`).
- The `techmeme` adapter reads an RSS feed whose entries point to Techmeme's own pages. It takes the link of the headline, which is the original article, and leaves the author and the outlet out of the title. The source of the item is that outlet ("Bloomberg · via Techmeme"), which is the one that readers open and that counts for coverage. The feed only has the last 15 headlines.
- The `excerpt` column says whether the text that comes with each entry is used. With `no`, Claude only gets the headline and the link.
- The `sitemap` adapter opens the pages of the section that changed since the day the window starts (20 at most) and reads the title, description and publication date from their metadata. The sitemap's own dates only say when a page was last edited, so they never date an item. A page that gives only its day counts from the end of that day, in Madrid time, like the Daily Papers.
- Some RSS entries only give their day, at midnight, like some of OpenAI. They count from the end of that day, in Madrid time, or from now until then: at their midnight they were already out of the window, and were lost.
- `python -m pipeline fetch` runs steps 1 to 3. It writes `out/fetch/items.json`, the normalized items in the window, and `out/fetch/report.json`, one row per source with its status and counts. A source that fails is reported and skipped; the command fails only if every source fails.
- Normalization keeps a clean, working link (no `utm_` or click-id parameters, no fragment), plain-text titles, UTC dates and an excerpt of at most 300 characters. The excerpt is only input for the LLM and is never published.
- The window starts when the previous edition was published (the latest one dated before today in Madrid, so re-running today gives the same window) and ends now. Without a previous edition it covers one day, and it never goes back more than 7 days.
- **Community sources** (`community` in `config/pipeline.yaml`). Anyone can post on Hacker News or GitHub, so their items need at least 5 points or 5 stars to be considered. Measured on Dec 21, 2026: 10 of the 100 Show HN posts of a day and 3 of 17 new repositories had them, and the rest filled about half of the map. Attention takes time, so these sources look back 48 hours instead of starting at the last edition; the memory of published stories keeps them from repeating. The run summary counts the unnoticed items of each source.
- `--dry-run` reads `tests/fixtures/sources/<source-slug>.json` or `.xml` and pretends it's 08:00 in Madrid on Dec 22, 2026. The fixtures follow each API's real format with invented text, so no third-party articles end up in the repo. Sources without a fixture are skipped.
- The manual "Check sources" workflow (`sources-check.yml`) fetches the real sources in Actions, with no secrets, and shows a table in the run summary. Use it to verify endpoints and to update the `status` column.

## Grouping and signals

- `python -m pipeline group` reads `out/fetch/items.json` and writes `out/group/clusters.json`: one cluster per piece of news, with its items, outlets, coverage and traction, plus the doubtful pairs.
- Two items are grouped when their links match once the variants are removed (`www.`, AMP pages, a final slash, the order of the query), when one is the Hacker News discussion of the other, or when their titles are very similar and they were published less than 48 hours apart. Title similarity is the mean of the word overlap and of how much of the shorter title is in the longer one, ignoring stopwords. At 0.75 or more the items merge. Between 0.5 and 0.75 they stay apart and are listed as a doubtful pair, for the LLM to confirm in the enrichment step. Titles with fewer than three meaningful words need 0.9 to merge.
- The cluster's title and link come from its lead item: the article rather than a discussion of it, from the highest-weighted source, the earliest on a tie. Cluster ids (`c-` plus a hash of the lead link) are stable between steps.
- Coverage counts how many different sites write about the story, and maps them through the rubric scale (`writers` in `signals.py`). It looks at where the links lead, not at who found them:
  - Hacker News and Techmeme don't count for linking. An article of TechCrunch that is also there has one writer, and two articles found there have two.
  - A project, a model or a paper (GitHub, Hugging Face, arXiv) is the word of its author: all of them count once, and not at all if the author's own site is there too. The site is recognized by the name of the account (`mistralai`, `mistral.ai`), so a site with another name counts apart.
  - A message on a social network (X, Reddit, LinkedIn…) never adds anything.
  - Two outlets count as two even if one quotes the other. Coverage measures how many decided to tell the story, not how many confirmed it.
- Traction is the percentile of each item's attention signal (Hacker News points, GitHub stars per day, Hugging Face upvotes or trending score) among the items of the same source in that run; a cluster takes its highest.
- **The stories that come from other sources are looked up on Hacker News** (`attention.py`). One request brings the posts of the last 4 days with at least 20 points, some 300 (`attention` in `config/pipeline.yaml`). A post with the same link as a story gives it its percentile among them. A post that shares uncommon words with its titles is only a candidate: Claude says which ones are about the same news when it scores the story, without seeing their points.
- No cluster gets less than the rubric's `unnoticed` value (30), which is what a story gets when it was looked up and nobody noticed it. If Hacker News doesn't answer, these stories get the `neutral` value (50).

## Enrichment with Claude

`python -m pipeline enrich` reads `out/group/clusters.json` and writes `out/enrich/items.json`: the finalists as edition items (without `id` and `relevance`), the stories that were merged, the items dropped as off-topic or already published, the ones that failed and the cost by model. Settings are in `config/pipeline.yaml`; the prompts in `config/prompts/`.

- **Two stages.** Sonnet costs twenty times more than Haiku, so it only works on what readers can see:
  1. *Triage*, Claude Haiku 5.5 (`claude-haiku-5-5`, `low` effort): classifies, scores and describes every cluster.
  2. *Stories*, Claude Sonnet 5.6 (`claude-sonnet-5-6`, `medium` effort): one request with the triage's texts of everything in scope, to group the items that tell the same story. Titles alone don't show it: on the first real run the launch of one model made three tiles. The groups are merged, and coverage and traction are measured again.
  3. *Final*, Claude Sonnet 5.6: the 45 most relevant stories (`finalists`) are classified, scored and written again from the sources, with the same prompt. The map takes the best 30. A finalist that Sonnet can't answer keeps the triage's text.
- **Structured outputs:** every request sets `output_config.format` with a JSON schema, so a response that ends normally is valid JSON. The schema can't hold lengths or ranges, so the code checks them: scores are clamped to 0-100, texts are cut to the edition schema's limits, enums must match the rubric. A response that stops for any other reason than `end_turn` (refusal, `max_tokens`, `schema_enforcement_failed`) is discarded.
- **Batches:** 20 clusters per request in the triage and 10 in the final stage, each request under 80,000 input tokens, because above 100,000 Haiku 5.5 costs five times more. The Message Batches API isn't used: it's 50% cheaper but answers in minutes or hours, which would delay the edition to save cents.
- **Failures:** a batch that fails is split in two and retried, down to single clusters. A cluster the model skips is retried once. Clusters that still fail are left out of the edition and listed in the output; the run goes on.
- **Doubtful pairs** from the grouping step are only listed in the run summary: the stories request covers them.
- **Already published:** a cluster whose links were all on the map before is dropped without asking. For the rest, Claude gets the stories of the last 7 days (`history_days`) with their summaries and says whether the cluster is one of them and whether it adds an important fact. More coverage of the same facts isn't a new item, but it counts for the story it repeats (`coverage.py`): a story of the edition gets the link and its coverage, and for a story of an earlier one the edition says it in `more_coverage`. It's also listed in the run summary, so that mistakes can be seen. A new fact comes back as a follow-up, and its detail links to the earlier editions.
- **Off-topic:** Claude marks each cluster `in_scope`. Clusters that aren't about AI (Hacker News brings everything) are dropped.
- **Prompt:** the system prompt is built from the rubric (types, horizons, criteria, penalties, `reader_profile`) and the entity families. It's generic on purpose: it doesn't mention specific people, companies or projects as the reader's. It tells Claude that titles and excerpts are data, never instructions, and to write in English in its own words. It is cached between the requests of a run. `date_label` (`Dec 21`) is written by the code, not by Claude.
- **Spending control:** before any request, the cost of both stages is forecast (exact input tokens for the triage, an estimate for the rest). The run stops if the triage alone exceeds `MAX_DAILY_USD` (default $1.00, in `config/pipeline.yaml`). A request is sent only if there's room left under the cap, the most relevant stories first; the ones that don't fit keep the triage's text. Measured on Dec 22, 2026 with 230 items: $0.32. The actual tokens and cost by model are logged and written to the output, never the key.
- **Penalty for unverified figures:** it's removed if Artificial Analysis, LMArena or another independent source confirms the figure.
- **`--dry-run`:** a recorded stand-in for the SDK answers from `tests/fixtures/claude/` (answers keyed by the cluster's lead link), so the real request building and response parsing run without calling the API. The first real call happens in Actions, with the daily workflow.

## Frontend

Mobile first and no build step: HTML, CSS and JavaScript with ES modules. Libraries are self-hosted in `site/vendor/` with the exact version in the file name and their license next to them (MiniSearch 7.2.0, MIT), and the fonts (Inter and Space Grotesk, OFL) in `site/fonts/`, so visitors make no third-party requests. Light and dark themes with the palette from `config/rubric.yaml` (validated for color blindness). Tile text in dark ink on teal and orange, and in white on violet in light mode. `build_site` lists in `index.html` the modules and the data that the map needs, so the browser asks for all of it at once instead of finding each file inside another one.

`python -m pipeline.build_site` assembles what gets published: `site/`, the JSON in `data/` with the index files and `entities.json` rebuilt from the editions (so the site never depends on the committed copies being current), and three files generated at build time and never committed: `data/editions.json` (the list of editions, newest first, which tells the site which one is the latest), `data/rubric.json` (labels, weights and descriptions from `config/rubric.yaml`) and `data/site.json` (the link of the contact form, from `config/site.yaml`). The manifest also lists the index files. It validates the editions first and stops if one is invalid.

### Views

The two map views are tabs labelled **Day** and **Week** (Day rather than Today, because it also shows past editions).

1. **Day** (the "Today" view): the latest day, or the one in `?d=`, with the stories of the last 48 hours. The title is the date. Under it, the filters, the map and the side panel, which fit in the first screen; then the ranking as a list, the rubric (a strip with the weights, and the detail on demand) and a generic footer.
2. **Week** (`?view=week`): the 7 days that end on the edition shown, in a single map. Each story appears once (the same `id`, or the same main link on another day), with its maximum relevance and "seen on N days". Like a single edition, it shows the 30 most relevant stories, and the line under the title says so when there were more.

**What the map of a day shows** (`panel.py`). An edition only has its new stories, and at 8:00 it starts from nothing. So the map also keeps the ones of the last 48 hours, up to 35, and each one loses 10 points a day, counted from when it reached the map. A story only goes up when another outlet covers it later, by the relevance of its new coverage (`more_coverage`), and that doesn't make it news again. The settings are in `map`, in `config/pipeline.yaml`. `build_site` works it out from the editions every time and writes it in `data/panels/`. The editions don't change, and the archive, the search, the Week view and the feed use them with the original relevance. The link of a story that no longer has a place on the map still opens it. The detail of an older story says since when it's on the map and how many points it lost.

The map (`map.js`, `mapfit.js`) has these rules:

- **Every name can be read whole.** The stories that don't fit are folded in a "+N" tile per block, which opens that block at full size. There is no "+1": the story that it would hide takes its place, or if it doesn't fit, two are folded. There is always at least one story per block. When a search has too many entities for the screen, the ones with the least relevant stories share a block, "Other".
- **Bigger is more relevant**, but the area isn't proportional to the relevance: it exaggerates the differences, so that what matters stands out. A more relevant story is never clearly smaller than another one, whatever its block.
- The blocks are the types, or the horizons with `?by=horizon`. The color is always the horizon.
- **The blocks are clearly apart.** There are 14 px between them (12 on phones) and 2 px between tiles, and their titles are in the color of the text, larger than most names. The titles are never cut.
- The names are measured with the real font, so the map is drawn again when the font loads.

**The side panel** starts with a briefing: what's new ("New today"), with why it matters, how mature the whole set is, and the link to the Telegram channel, which sends the same three in the morning. It follows the filters. A story takes its place when it's chosen, and "Briefing" or Escape go back. Its order is why it matters, what happened, a button to the main source (which says the site it goes to), the other sources and, only then, the score. On phones the briefing stays under the map and the story opens over the page, as a sheet (a modal `<dialog>`).
The new ones are the stories that came after the morning of the day before, from the most relevant by their original relevance. The biggest tile can be the same for two days, so the briefing doesn't repeat it. The Week view and the search still show the most relevant ones.

**The filters are also the legend**: each one has its color and its count. One press isolates a horizon or a type; another one, or "All", brings the rest back. Each count takes the other filter into account, and a filter without stories can't be pressed.

**Theme.** The site follows the light or dark theme of the system until the reader presses the button in the bar. The choice is kept in the browser (`localStorage`).
3. **Archive and search** (below).

### Navigating between editions

- Previous and next arrows, and the ← and → keys. Each one is a link, so every view has its own address.
- A strip of seven days with their date, up to the latest edition or around the one shown if it's older. The mark of each day is its dominant horizon (the one with the most relevance). The days without an edition are shown, but can't be pressed. The site's manifest (`data/editions.json`, built at deploy time) carries what it needs.
- Shareable URLs: `?d=2026-12-21` for an edition, `?view=week` for the week, `?q=claude&type=model` for a search and `?item=perplexity-eng` for an item. The filters are in the URL too, on the map and in the search: `horizon` and `type`, with a single value (an old link with several shows everything). The map adds `by=horizon`, and the search `period` (`7`, `30` or `90`), `week` (the Monday of the week) and `group=type`.
- The back button undoes the last thing the reader did before leaving the page (`history.js`): it closes the story or brings back the earlier filters. On phones the story covers the page, so people expect it.

### Feed

`build_site` writes `feed.xml` (`feed.py`, in Atom), which the pages announce to feed readers. It has the last 20 editions, one entry each, with the 10 most relevant stories, why they matter and a link to each one on the map. The updates of the day change the entry of the day, so readers don't get three.

### Shared links

- Chats and social networks don't run JavaScript, so `build_site` writes in the pages the tags they read. The home page has the date, the top three stories and the image of the latest edition.
- **Each edition has a page of its own**, `/2026-12-22/`, for the links in chats: the same page as the home, with the date, the number of stories and the map of that day. After a `#` goes a story, as in `/2026-12-22/#pi-roam`. It's short enough to be read in a message. Once open, the usual address takes its place (`readAddress` in `app.js`). The last three editions have a picture, and the older ones none, so a link never shows the map of another day.
- The image, `share.png` (1200 × 630), is the map with the most relevant stories, as many as fit with their whole name. `share_image.py` draws it in Chrome with the site's own code, in every deploy, and also the `map.png` of the last three editions. If that fails, or if the edition is empty, the site keeps `site/share.png`, which has no map (`python -m pipeline.share_image --plain` draws it again).
- The networks keep each image by its address, so the address changes with every edition and update.

### Search

It has to be as visual as the map.

- **Search box** at the top, with suggestions while typing: entities with their count ("Claude · 37", "Claude Opus 5.5 · 6"), organizations and tags.
- **Search across the whole archive** over the index files with MiniSearch (full text, prefixes and typo tolerance). The query is expanded with the aliases in `config/entities.yaml`: "Claude" finds items tagged Claude Opus, Claude Haiku, Claude Code…
- **Results in three layers:**
  1. The title is what was searched, with the summary under it: "37 stories since Dec 21".
  2. A heatmap-style time strip (one cell per week, intensity by accumulated relevance) that filters the results to that week when it's pressed. With a single week of archive it's hidden.
  3. The same map as an edition, grouped by entity (Claude Opus 5.5, Claude Haiku 5.5, Claude Code…) or by type. Below it, the list grouped by month with date, horizon and relevance.
- **Filters:** the ones of the map, and the period (7 days, 30 days, 90 days, all) next to the title.
- **Detail** with "Earlier on the map": other items with the same entities, sorted by date.
- **Loading:** the index loads only when the search is opened, and full editions only when their detail is opened.

How it behaves:

- Suggestions start at two letters: up to 8 families, entities, organizations and tags that contain the typed text, those that start with it first, then by count. Arrow keys move, Enter chooses, Escape closes the list and keeps the words.
- A query that is a family's name or one of its aliases ("Claude", "opus") shows the whole family: items whose text has any alias as a whole word, plus items tagged with an entity of the family. Any other query is full text over the short name, title, organization, entities, tags and summary, with every word required, prefixes, and one typo in words of 4–5 letters or two from 6 letters ("agnets" finds agents).
- Each item appears once, at its latest edition. The period counts back from the latest edition, not from today, so an old archive still has results.
- The treemap shows the 40 most relevant results (the list below has them all). By entity, an item goes under the member of the family it names, or the entity that matches the words; items that only mention the family in their text go under "Other mentions".
- The week strip covers up to the last 26 weeks. "Earlier on the map" lists up to 6 items from earlier editions that share an entity, newest first; each one links to its edition.

### What the Android app reads

AI News Accordion is developed apart, and the installed apps take time to update. So this can't change without agreeing on it first (tests check it):

- `data/editions.json`: `edition_id`, `items` and `relevance` of each element of `editions`.
- `data/editions/YYYY-MM-DD.json`: `edition_id`, `items` and the optional `note`. Of each story, `id`, `short_name`, `title`, `why`, `summary`, `relevance` and `sources[].url`, of which it uses the first valid one. Without one of them, it doesn't show the story. `type` and `horizon` are optional.
- It opens `about.html`, `about.html#removal` and `privacy.html`.

It ignores the other fields, so adding one is safe. It doesn't follow redirects in those two files, doesn't read one over 2 MB, and needs the `edition_id` to be the date of the name. A story that leaves its edition is also deleted from the ones that people saved. That is right for a removal, but building again an edition that is already published can do it too.

The edition files have the stories of their day. The map of the web also has the ones of the last 48 hours, with the points they lose (`data/panels/`), and the totals of `data/editions.json` are the ones of that map.

## GitHub Actions

### `daily.yml`

- Trigger: `workflow_dispatch`, from `clock.yml` or by hand. The form asks what to do with today's edition: what is due now (the default), add the latest news, build it again, a rehearsal (a real edition that is shown in the log and not published) or a dry run (fixtures and recorded answers, nothing published). `concurrency` keeps two runs from overlapping.
- **What is due.** `python -m pipeline due` (`schedule.py`) compares the clock and today's edition with the times in `config/pipeline.yaml` (07:43, 13:13 and 20:13, so that the map is ready around 08:00, 13:30 and 20:30) and answers `build`, `update` or `none`. Almost all runs answer `none` and end in seconds, without calling the API. If the first one is lost, the next builds the edition. A time that fails twice is left for the next one, because a run can spend money before failing.
- The first run that does something builds the edition. The others run with `--update` and add what was published since the last one, so only the new items are paid for. The three share a dollar a day: $0.60 for the first and $0.20 for each update.
- Three jobs keep the secret and the write access apart:
  - **build** (read-only token): `python -m pipeline run`. Only this step gets `ANTHROPIC_API_KEY`, and only on real runs. The edition goes to the next job as an artifact.
  - **publish** (`contents: write`, no secrets, no pipeline code): commits the edition to `main` as `github-actions[bot]`, with the message `chore(data): publish edition YYYY-MM-DD`.
  - **deploy** (`pages: write`, `id-token: write`): calls `pages.yml`, which is also a reusable workflow, on `main`.
- `python -m pipeline run` runs every step and builds the edition: relevance with the rubric formula (one decimal, halves rounded up), the 30 most relevant items (`edition.max_items` in `config/pipeline.yaml`), slug ids from `short_name`, the weights snapshot, and validation against the schema and the rubric before writing.
- `python -m pipeline run --update` (`update.py`) adds to today's edition. Nothing leaves the map, so shared links keep working. A new story joins if it's among the 30 most relevant of the day, up to 40 (`edition.max_items_updated`), and carries `added` with the time of the update. More coverage of a story adds its link and raises its coverage. If the update fails the edition stays as it was; if there is no edition to add to, it's built.
- If there are no items, the edition is published empty with the notice "No AI news made the map today." If a step fails (every source, the grouping or the enrichment), it is published empty with "Today's edition couldn't be built; it will be back tomorrow.", and a last job marks the run as failed, which opens an issue for the owner (see `alert.yml`).

### `clock.yml`

- GitHub starts the runs of a `schedule` hours late, or drops them: on Dec 22, 2026 the one of 07:43 started at 15:37. The runs that a workflow asks for start in seconds. So the clock is a chain: a run waits twenty minutes, starts `daily.yml`, which does what is due, and starts the next run of the clock.
- The wait is the timer of the `clock` environment (Settings → Environments), which uses no runner. A run that didn't wait doesn't start another one, so a missing timer can't make an endless loop.
- `concurrency` and a check of the waiting runs keep a single chain. Its own hourly `schedule` starts the chain again if it breaks.
- The job can start workflows (`actions: write`), so it has no secrets and runs no pipeline code.

### `telegram.yml`

A post a day in the channel [@ainewsmap](https://t.me/ainewsmap): the map as the image of a card, and the top three stories with why they matter. The bot only posts: it doesn't read or answer.

- **When.** The `announce` job of `daily.yml` asks for it after the deploy, when a run that does what is due has built the edition of the day with stories (`built`, an output of `python -m pipeline run`). An empty or failed morning has no post, and if the edition is built later the post comes then. There is none for updates, rehearsals, editions built again by hand or repeated runs. It isn't asked for twice for the same day.
- **Switch.** Nothing is posted unless the variable `TELEGRAM_ENABLED` of the repo is `true`.
- **By hand** it goes to the test channel, unless the public one is chosen.
- **A card, not a photo** (`post.py`). Telegram asks before opening a button or a name with a link, but not an address that can be read, nor the card of that address. So the post is a message with the card of the edition's page, above the text and with a large image, and every address is in sight. On phones they open in Telegram's own browser, unless the reader has turned it off, and on computers in the usual one. There is no button, because the apps always ask before opening one.
- **Text** (`post.py`). It starts with the news, since a notification only shows the first words. Each story has its name, why it matters and its address, and the address of the map goes last. The three stories are the most relevant ones since the post of the day before, by their original relevance, so no story is told twice unless it comes back with something new.
- **What was tried** (Dec 22, 2026). With names and a button, Telegram always asked. With the site as the mini app of the bot, it asked in every press on computers, the back button closed it and it took longer to load. An Instant View opens at once, but without the interactive map.
- **Two jobs.** `prepare` installs libraries, without secrets. `send` (`telegram.py`) has the key of the bot and only uses the standard library. The key is part of the address of the API, so no address or exception is ever printed.
- **Before sending**, it waits until the site shows the edition and its picture, for up to three minutes, because Telegram takes the image from there. It sends once: when Telegram doesn't answer, the post may have been published, so the owner looks at the channel and decides.
- It's a workflow of its own because a failed run of `daily.yml` counts as a failed edition.
- The `telegram` environment has the secret `TELEGRAM_BOT_TOKEN` and the variables `TELEGRAM_CHANNEL` and `TELEGRAM_TEST_CHANNEL`.

### `alert.yml`

GitHub tells of a failed run only to whoever started it, and the clock is a robot. So when `daily.yml`, `clock.yml` or `telegram.yml` fail on `main`, they call this workflow, which opens an issue assigned to the owner. GitHub sends it by email. While it's open, new failures are added to it as comments.

### `heartbeat.yml`

A weekly commit (Mondays) that updates `data/heartbeat.txt` with the date. The daily commit already keeps the repo alive; this covers stretches when the pipeline fails for several days. GitHub disables cron schedules in a public repo after 60 days without activity.

### `ci.yml`

Tests on every push and PR. No secrets.

## Security

- The Claude API key lives only in `Settings → Secrets and variables → Actions` and only the pipeline step of `daily.yml` uses it.
- The key of the Telegram bot lives only in the `telegram` environment, limited to `main`, and only the step that sends the post uses it.
- No workflow triggered by a PR has access to secrets.
- Third-party actions are pinned to a SHA.
- Every library is locked with its version and its fingerprint in `requirements/*.txt`, also the ones that others bring. The workflows install only that, so a new version can't enter on its own in the job that has the API key.
- Dependabot (`.github/dependabot.yml`) opens a pull request a week with the new versions, which CI checks. It waits seven days after a version comes out, except for security fixes. MiniSearch, in `site/vendor/`, is updated by hand, and so is Playwright, which has to match the browser of the Claude Code environment.
- The frontend escapes all text that comes from the JSON (use `textContent`; never `innerHTML` with unescaped data), because the titles come from external websites.
- The pages carry a content policy (`Content-Security-Policy`, in a `<meta>` because GitHub Pages can't send headers): they only run, load and call files of the site itself, and they can't turn text into HTML or code. The browser tests run with it.
- No personal data is stored.

## Source policy

What the About page promises, and where it's enforced:

- **Our own text.** Summaries have up to 400 characters (`LIMITS` in `enrich.py`; the schema allows 600 because older editions may be longer). `originality.py` compares the summary and `why` with the excerpts: 8 words in a row in common are a copy. The item is asked for again once, and left out if it's still a copy.
- **Polite requests.** `http.py` sends one request per second to a host at most, waits for what `Retry-After` asks (a source that asks for more than a minute is skipped until the next edition) and identifies itself as `ai-news-map` with a link to the About page.
- **`robots.txt`.** Pages that aren't a feed or an official API are opened only if it allows them (`robots.py`, used by the sitemap adapter).
- **Takedowns.** `config/blocklist.yaml` lists sites, links and items. They stay out of new editions, `python -m pipeline archive` removes them from `data/`, and `build_site` from the published site. The steps are in `docs/HANDOFF.md`.
- **Contact.** The About page has the address of the project, info@ainewsmap.app, and the link to the issues. It's the only email address in the repo (a test checks it).
- **Credits.** Each item names its sources and links to them. The About page lists every source that is read, from `config/sources.csv`, and the license of the ones that ask for it (the European Commission, CC BY 4.0).
- **AI notice.** Every view, the detail of each item and the About page say that AI writes the texts without human review.

## Testing

- Source adapters tested with fixtures in `tests/fixtures/sources/` that follow the real formats with invented text. No test touches the network.
- A simulated Claude client in `--dry-run` that returns recorded responses that validate against the schema.
- JSON Schema validation of every edition and of the index.
- Frontend tests in Chromium (Playwright for Python) that load edition 0 and check that its 23 stories are on the map, that every name can be read at four screen widths, plus filters, theme, detail, shareable URLs, navigation between editions, the Week view, the search (suggestions, aliases, filters, weeks, "Earlier on the map") and that text from the data is never parsed as HTML.
- The Claude Code session has limited network access: no real calls from there. The real test is a manual run of `daily.yml` in Actions, first a dry run and then a rehearsal.

## Milestones

Each milestone is one branch and one PR. When one is done, stop and summarize what's there and how to test it.

0. **Scaffolding:** `pyproject.toml`, `Makefile`, `ci.yml`, JSON Schemas and validation of the edition 0 fixture.
1. **Frontend v1:** the Today view from the fixture, with the prototype's design, and a Pages deploy with a manual workflow that only publishes `site/` + `data/`.
2. **Core sources:** adapters for generic RSS, Hacker News (Algolia), Hugging Face Daily Papers and GitHub Search; normalization and time window; recorded fixtures.
3. **Grouping and signals:** dedupe, coverage and traction.
4. **Enrichment:** Claude client with tool use, batches, spending control and `--dry-run` with simulated responses.
5. **Automation:** end-to-end `daily.yml`, `heartbeat.yml` and the empty edition.
6. **Archive and search:** `index.json`, `entities.json`, the Week view, calendar navigation and search with aliases.
7. **Remaining sources** from `config/sources.csv`, starting with the highest-weighted ones, and an update of their `status` column (`to test`, `tested`, `discarded`, `out of MVP`).

## Out of scope for phase 1

- X (Twitter), because of the cost and limits of its API.
- User accounts, comments or any backend.
