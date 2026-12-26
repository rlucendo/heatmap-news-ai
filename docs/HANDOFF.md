# Handoff · from the design conversation to Claude Code

This document records what was decided before the code existed, why it was decided and where the setup stands. `docs/BRIEF.md` says what to build; this document says where each decision comes from, so that what is already settled isn't reopened.

## Why it exists

To follow the AI industry visually and share it. It's not only news: also new tools, models, applicable research, labs to try things out and new information sources. The repo owner and anyone with the link will use it, so it's open source and a public site.

## Decisions made

1. **A treemap like Coin360's crypto map or Finviz's stock map.** Bigger is more relevant (see 28), color is horizon (H1 ready now, H2 emerging, H3 long term) and blocks are type. The horizon is a maturity axis: it says what can be used now and what to leave the door open to in projects that are still being designed.
2. **Relevance comes from a five-criterion rubric minus penalties** (`config/rubric.yaml`). Two criteria are measured (cross-coverage and traction) and the LLM scores three (development and architecture, applicability and impact). Without its own rubric it would be just another generic aggregator. Grouping duplicates is essential: a launch covered by 15 sites is a single large tile.
3. **The `fit` criterion is generic on purpose, and it's settled: option B.** The repo is public and the reader's focus will change over time, so it can't describe any person, company, client or project. The owner chose option B on Dec 21, 2026: development with AI and for AI, and solution architecture. The discarded alternative, A, was "agents, orchestration and enterprise integrations".
4. **One edition a day at 08:00 Madrid time.** Almost every major launch comes out during US business hours, which is late evening in Spain, so at 08:00 everything from the previous day is in. A second edition at 15:30 is left for later.
5. **Everything static: GitHub Actions generates the JSON and GitHub Pages serves it.** That way the cost doesn't grow with traffic and nobody needs a key to view the site.
6. **Claude Haiku 5.5 in batches under 100,000 tokens**, because above that it costs five times more. There's a daily spending cap in the code and a monthly one in the Console workspace.
7. **The API key lives only in the GitHub Actions secrets.** Claude Code develops with fixtures and simulated responses, and real runs happen only in Actions. Claude Code cloud sessions block Console keys, and anyone who uses the environment can read its environment variables.
8. **A weekly heartbeat commit**, because GitHub disables cron schedules in a public repo after 60 days without activity. Each edition's daily commit already prevents that; the heartbeat covers stretches when the pipeline fails.
9. **Archive and search share the map's visual language.** The details are in `docs/BRIEF.md`. Searching "Claude" has to find Opus, Haiku, Claude Code… thanks to the aliases in `config/entities.yaml`.
10. **Copyright:** for each item only the title, the link and an original summary are stored.
11. **Edition 0** was compiled by hand on Dec 21, 2026 with web search. Its coverage and traction are estimates. It's the design reference (`prototype/`) and a fixture (`data/editions/`).
12. **Everything that is published is in English**: the site UI, the content the pipeline generates (`title`, `summary`, `why`, `tags`, `date_label`), config, docs, code, comments, commit messages, branch names, and PR titles and descriptions. Dates shown to readers use the English format (`Dec 17`). The only thing in Spanish is the conversation with the repo owner in Claude Code. It was decided on Dec 21, 2026, before anything was published, so the whole kit was translated (edition 0 and the prototype included), the `type` values became `tool`, `model`, `research`, `source`, `news` and `lab`, and `schema_version` stays at 1.

13. **The Today view** (approved on Dec 21, 2026): the headline is generated as "Top three: A, B, and C." from the top of the ranking; the rubric section stays below the ranking; the footer is a generic "About this map" (method, link to the repo, original summaries). The site uses the working title "AI News Map" until there's a public name.

14. **Git conventions** (Dec 21, 2026): Conventional Commits, `type/short-description` branches, squash merges, and commits authored with the owner's GitHub noreply address, with no AI attribution lines. The details are in `CLAUDE.md`. The history up to the Today view was rewritten to follow them.

15. **Licenses** (Dec 21, 2026): MIT for the code (`LICENSE`) and CC BY 4.0 for the data in `data/` (`data/LICENSE`). Article titles and links belong to their publishers. The fonts keep their own license, the SIL OFL.
16. **Traction without signal is neutral** (Dec 21, 2026): items that only come from feeds without points or votes get a traction of 50 (`neutral` in `config/rubric.yaml`) instead of 0, so that what can't be measured isn't treated as ignored. Since Dec 22, 2026 only what can't be looked up on Hacker News gets it (see 30).

17. **Enrichment** (approved on Dec 21, 2026): Claude Haiku 5.5 does all the writing, `why` included; Claude Sonnet isn't used for now. Clusters that Claude marks as not about AI are dropped from the map. The Message Batches API isn't used, because it would delay the morning edition to save cents.

18. **The daily edition** (approved on Dec 21, 2026): at most the 30 most relevant items, built at 07:47 Madrid time so that it's ready by 08:00. Empty editions carry the notice "No AI news made the map today." and failed ones "Today's edition couldn't be built; it will be back tomorrow." (`config/pipeline.yaml`). Edition commits follow the commit convention (`chore(data): publish edition YYYY-MM-DD`) instead of the brief's original `edition: YYYY-MM-DD`.

19. **Archive and navigation** (approved on Dec 21, 2026): the map views are tabs labelled Day and Week. The Week view, like an edition, shows only the 30 most relevant items. The index is split by year from the start. MiniSearch, for the search, is self-hosted like the fonts, so visitors make no third-party requests.
20. **Public name** (approved on Dec 22, 2026): AI News Map.
21. **Stories don't come back without news** (approved on Dec 22, 2026): Claude compares each item with the stories of the last 7 days. More coverage of the same facts isn't told again; a new fact comes back linked to the earlier edition.
22. **Written by AI, and it says so** (approved on Dec 22, 2026): every view and the detail of each item carry the notice, and the About page explains it. Article 50(4) of the EU AI Act asks for it since Aug 2, 2026, for texts that inform the public and that nobody reviews.
23. **Source policy** (approved on Dec 22, 2026): title, link, source name and our own summary of up to 400 characters, never images or text of the articles. A summary that repeats 8 words in a row of an excerpt is asked for again once, and the item is left out if it happens again. Conditional requests (ETag) were discarded: each run starts from an empty machine, so they wouldn't save anything.
24. **Sonnet writes what readers see** (approved on Dec 22, 2026): quality comes first, with up to $1 a day. Claude Haiku 5.5 looks at everything, and Claude Sonnet 5.6 groups the items that tell the same story and scores and writes the finalists.
25. **Three moments a day** (approved on Dec 22, 2026): 08:00, 13:30 and 20:30 in Madrid. It's one map per day that grows, not three editions: nothing leaves it, and what the last update added is marked as new. Measured on the feeds, labs publish 19% of their weekday posts between 08:00 and 14:00 and 83% before 21:00; 13:30 is also breakfast time in New York.
26. **A minimum of attention** (approved on Dec 22, 2026): what anyone can post, on Hacker News and GitHub, needs at least 5 points or 5 stars, and has 48 hours to get them.
27. **No commercial use for now** (approved on Dec 22, 2026). The site credits every source it reads on the About page and in each item. The Verge is no longer read, and only the headlines and links of TechCrunch are used, because of their terms of use.
28. **Redesign** (approved on Dec 22, 2026). It replaces parts of 13 and of the first design of the map. The title is the date, and the top three are now a briefing in the side panel, with why each one matters; the rubric is a strip with the weights, and the rest of it is folded. Every name on the map can be read: what doesn't fit is folded in "+N" tiles, and the area exaggerates the differences in relevance instead of being proportional to it. A filter isolates a horizon or a type instead of switching it off. The icon is the map in miniature, and a button switches between the light and the dark theme.
29. **Shared links show the map of the day** (Dec 22, 2026). The image has only the most relevant stories, on a light background, because in a chat it's seen at a quarter of its size. It's the same for every address of the site: one per story or per day would need a page for each.
30. **Every story is looked up on Hacker News** (Dec 22, 2026), because a launch with 635 points there had the same neutral traction as a post that nobody had shared. A story that nobody noticed gets 30, not 0: Hacker News isn't the whole world, and the press covers things that it ignores. In a rehearsal with the news of that day, 6 of the 44 finalists were measured this way, without false matches. It cost the same.
31. **The trending models of Hugging Face are a source** (Dec 22, 2026). They were left out at first because the API doesn't say when a model was released, and the same ones stay for days. Now what was published doesn't come back. In a trial that day, 11 of the 100 passed the filters: 2 had been published under another name, and Claude noticed, and among the other 9 there were models of NVIDIA, Prime Intellect and Apple that no other source had. Spaces are still out: most of the trending ones were old demos, and many had adult content.
32. **A Telegram channel with one post a day** (Dec 22, 2026), when the edition of the morning is on the site. The updates of the day have no post: the post leads to the map, which keeps growing. It's a card without a button, because it's the only thing that Telegram opens without asking. The channel, its photo, its description and its pinned message are the owner's, and the bot can only post.
33. **The map keeps the stories of the last 48 hours** (approved on Dec 24, 2026). Each edition used to start from nothing at 8:00: what came out in the evening was only seen at night, and on Dec 24 no story reached 50 points. Each story loses 10 points a day. With 72 hours, or with fewer points, the older ones weighed too much. It replaces the "top three" of 13 and 28 by "New today", and the post of Telegram tells those three, so it doesn't repeat itself. Two or three posts a day were left for later: the updates bring few relevant stories until there are more sources, and the second one should go in the evening, after the morning of America.
34. **More press, and later coverage counts** (Dec 24, 2026). Three days of data showed that almost every story had one source, so coverage, a quarter of the relevance, was 0: the news that OpenAI had to stop a model whose agents had their own goals got 42 points, with the title of its post as its name, "A sonnet for another machine". About 100 feeds were checked. Six were added: Techmeme, Tom's Hardware, TestingCatalog, The Hacker News, MarkTechPost and the GitHub Changelog. In reserve: InfoQ, LangChain, AWS What's New, Google Cloud and Google Research, whose posts are mostly tutorials or about their own products. And when another outlet covers a story of an earlier day, the story gains that coverage on the map.
35. **Coverage counts who writes, not who links** (approved on Dec 25, 2026). It counted sources, so the same link found in two of them had coverage: a project on GitHub and on Hacker News, or the paper and the model of one author on Hugging Face. And two articles found on Hacker News counted as one. Of the 147 stories published from Dec 22 to 25, 14 had coverage, and 3 would change: INTELLECT-4 (68 to 58), Inferrax (53 to 43) and the Dutch ban on the smart glasses of Meta (40 to 45). The published editions stay as they were.
36. **An address for the project, and the privacy policy of the app** (Dec 26, 2026). The Android app AI News Accordion reads the editions of this site, and Google Play asks for a privacy policy and for a contact by email or phone. info@ainewsmap.app is the only email address that the repo can have: the personal one of the owner never goes in it. The app opens `privacy.html` and `about.html#removal`, so those addresses can't change (a test checks them).

## Setup status (Dec 21, 2026)

- [x] Public repo `rlucendo/heatmap-news-ai`, branch `main`.
- [x] `ANTHROPIC_API_KEY` secret created in Actions.
- [x] Monthly spending limit in the Console: $35.
- [x] GitHub Pages with "GitHub Actions" as the source. The site is public since Dec 21, 2026, when it was deployed by hand with edition 0.
- [x] The domain `ainewsmap.app`, since Dec 22, 2026. It's set in the Pages settings, so the repo has no `CNAME` file, and its address is in `config/site.yaml`. The first address, `rlucendo.github.io/heatmap-news-ai`, redirects to it.
- [x] First real run of `daily.yml` on Dec 22, 2026: 30 items for $0.035. From then on it runs by itself.
- [x] Telegram: the channel is on since Dec 23, 2026. The bot is `@ainewsmap_bot`, and the repo variable `TELEGRAM_ENABLED` turns the posts on and off.
- [x] Contact for removal requests: info@ainewsmap.app, on the About page. It replaces the form that was planned.
- [ ] When the Android app is on Google Play, link `privacy.html` from "Reuse and privacy", on the About page.
- [x] The files of the site that the Android app reads are in `docs/BRIEF.md` ("What the Android app reads"), with a test, so that a change here doesn't break it.
- [x] GitHub connected to Claude Code. The Claude GitHub App isn't installed: a public repo doesn't need it to clone or push branches. Install it if a push fails or if PR Auto-fix is wanted.
- [x] Starter kit uploaded (if you're reading this in the repo).
- [x] Every source in `config/sources.csv` was checked or decided on Dec 21, 2026: 24 were read at first, 9 discarded (covered by another source, blocked for automated clients or without a feed) and 10 out of the MVP (they need a key, or they aren't daily news). The `notes` column gives each reason. Import AI is read through the author's mirror of the newsletter.
- [x] "Keep my email addresses private" turned on in the owner's GitHub account, so that merges made through GitHub don't expose the personal email.
- [x] Only squash merges allowed, using the PR title and description; "Automatically delete head branches" turned on.
- [x] A ruleset for `main` that blocks force pushes and deletion. It doesn't require PRs, because the daily workflow will commit to `main`.

## Known risks

- If GitHub rejects pushing files under `.github/workflows/` from the session because of permissions, put the content in the PR and the owner creates the file by hand on the GitHub website.
- GitHub starts scheduled runs late. The first one of the project, on Dec 22, 2026, came almost eight hours late. `clock.yml` avoids the schedule: it waits with the timer of the `clock` environment and starts itself again. If the editions stop, look at the runs of "Clock" in Actions and run it by hand to start the chain again.
- A feed can move or stop without an error, as AINews did in September 2026. The manual "Check sources" workflow in Actions shows the latest entry of each source; update the `status` column (`to test`, `tested`, `discarded`, `out of MVP`) when one goes quiet.
- Claude decides whether a story was already published and whether it adds something. The run summary lists what it leaves out for that reason: check it when a story is missing.

## Still to decide

- The terms of use of each source, before earning any money with the site. Ask a lawyer about it.

## Removal requests

The About page asks, by email or in an issue, for the date of the edition, the story and what is wrong. To take something down:

1. Add it to `config/blocklist.yaml`: a whole site in `domains`, an article in `links`, or an item in `items` as `2026-12-22/some-item`. For an item, add the links of its sources too, so that it doesn't come back. The repo is public: never write who asked for it, or why, in the file, the commit or the PR.
2. Run `python -m pipeline archive`. It removes the item from the editions in `data/` and rebuilds the index. A test fails if this step is missing.
3. Open a PR, merge it and run "Deploy site" (`pages.yml`), or wait for the next edition.
4. If the story is in the Telegram post of that day, in the text or in the image, tell the owner, who edits or deletes the post by hand: the bot can't.

An item goes away when its main source is blocked; if it's another source, only that link does. The old text stays in the Git history of the repo. If the request needs it gone from there too, tell the owner: it means rewriting `main`.

## How to work with the repo owner

- The owner works from the Claude app (Claude Code in the cloud), on desktop and mobile: write short summaries that read well on a phone.
- Write to the owner in Spanish in the Claude Code conversation. Everything else (code, docs, commits, branches, PRs, the site and generated content) is in English.
- One milestone per branch and per PR. When a milestone is done, stop and explain what you did and how to test it.
- The owner reviews every PR. When the owner says it's OK (in the conversation or with an approval on GitHub), Claude squash-merges it. Never merge without that OK.
- Technical decisions are yours. Product decisions (visual design, rubric, sources, public copy) need the owner's approval first.
- `config/sources.csv` is the source of truth for the source catalog inside the repo.
