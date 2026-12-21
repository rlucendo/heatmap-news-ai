# Handoff · from the design conversation to Claude Code

This document records what was decided before the code existed, why it was decided and where the setup stands. `docs/BRIEF.md` says what to build; this document says where each decision comes from, so that what is already settled isn't reopened.

## Why it exists

To follow the AI industry visually and share it. It's not only news: also new tools, models, applicable research, labs to try things out and new information sources. The repo owner and anyone with the link will use it, so it's open source and a public site.

## Decisions made

1. **A treemap like Coin360's crypto map or Finviz's stock map.** Area is relevance, color is horizon (H1 ready now, H2 emerging, H3 long term) and blocks are type. The horizon is a maturity axis: it says what can be used now and what to leave the door open to in projects that are still being designed.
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
16. **Traction without signal is neutral** (Dec 21, 2026): items that only come from feeds without points or votes get a traction of 50 (`neutral` in `config/rubric.yaml`) instead of 0, so that what can't be measured isn't treated as ignored. Looking up each link on Hacker News to measure it is a possible improvement.

17. **Enrichment** (approved on Dec 21, 2026): Claude Haiku 5.5 does all the writing, `why` included; Claude Sonnet isn't used for now. Clusters that Claude marks as not about AI are dropped from the map. The Message Batches API isn't used, because it would delay the morning edition to save cents.

18. **The daily edition** (approved on Dec 21, 2026): at most the 30 most relevant items, built at 07:47 Madrid time so that it's ready by 08:00. Empty editions carry the notice "No AI news made the map today." and failed ones "Today's edition couldn't be built; it will be back tomorrow." (`config/pipeline.yaml`). Edition commits follow the commit convention (`chore(data): publish edition YYYY-MM-DD`) instead of the brief's original `edition: YYYY-MM-DD`.

19. **Archive and navigation** (approved on Dec 21, 2026): the map views are tabs labelled Day and Week. The Week view, like an edition, shows only the 30 most relevant items. The index is split by year from the start. MiniSearch, for the search, is self-hosted like the fonts, so visitors make no third-party requests.

## Setup status (Dec 21, 2026)

- [x] Public repo `rlucendo/heatmap-news-ai`, branch `main`.
- [x] `ANTHROPIC_API_KEY` secret created in Actions.
- [ ] Monthly spending limit in the Console workspace: to be confirmed.
- [x] GitHub Pages with "GitHub Actions" as the source. The site is public at https://rlucendo.github.io/heatmap-news-ai/ since Dec 21, 2026, deployed by hand with edition 0.
- [ ] First real run of `daily.yml`: by hand with `dry_run: true`, then with `false`. From then on it runs every morning.
- [x] GitHub connected to Claude Code. The Claude GitHub App isn't installed: a public repo doesn't need it to clone or push branches. Install it if a push fails or if PR Auto-fix is wanted.
- [x] Starter kit uploaded (if you're reading this in the repo).
- [x] Every source in `config/sources.csv` was checked or decided on Dec 21, 2026: 24 are read each morning, 9 are discarded (covered by another source, blocked for automated clients or without a feed) and 10 are out of the MVP (they need a key, or they aren't daily news). The `notes` column gives each reason. Import AI is read through the author's mirror of the newsletter.
- [x] "Keep my email addresses private" turned on in the owner's GitHub account, so that merges made through GitHub don't expose the personal email.
- [x] Only squash merges allowed, using the PR title and description; "Automatically delete head branches" turned on.
- [x] A ruleset for `main` that blocks force pushes and deletion. It doesn't require PRs, because the daily workflow will commit to `main`.

## Known risks

- If GitHub rejects pushing files under `.github/workflows/` from the session because of permissions, put the content in the PR and the owner creates the file by hand on the GitHub website.
- A feed can move or stop without an error, as AINews did in September 2026. The manual "Check sources" workflow in Actions shows the latest entry of each source; update the `status` column (`to test`, `tested`, `discarded`, `out of MVP`) when one goes quiet.
- The pipeline doesn't know what earlier editions published, so a story that another outlet covers a day later can come back. That is also why Hugging Face's trending models are out: a model stays there for days, and the API only gives the date its repository was created.

## Still to decide

- The site's public name. "AI News Map" is a working title.
- Whether to add the second daily edition.

## How to work with the repo owner

- The owner works from the Claude app (Claude Code in the cloud), on desktop and mobile: write short summaries that read well on a phone.
- Write to the owner in Spanish in the Claude Code conversation. Everything else (code, docs, commits, branches, PRs, the site and generated content) is in English.
- One milestone per branch and per PR. When a milestone is done, stop and explain what you did and how to test it.
- The owner reviews every PR. When the owner says it's OK (in the conversation or with an approval on GitHub), Claude squash-merges it. Never merge without that OK.
- Technical decisions are yours. Product decisions (visual design, rubric, sources, public copy) need the owner's approval first.
- `config/sources.csv` is the source of truth for the source catalog inside the repo.
