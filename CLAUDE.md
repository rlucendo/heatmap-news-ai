# AI News Map

A static site that publishes a daily map (treemap) of what's new in AI. The bigger the tile, the more relevant the story; its color is its horizon (H1, H2, H3) and the blocks are its type. It has a browsable archive and a search.

Before starting any new task, read:

- `docs/HANDOFF.md`: why each decision was made, the state of the setup and how to work with the repo owner.
- `docs/BRIEF.md`: what to build: architecture, data schema, frontend, search, workflows, security and milestones.

## How it's built

- `pipeline/` (Python 3.12): fetches the sources in `config/sources.csv`, normalizes them, groups duplicates, scores them with the Claude API according to `config/rubric.yaml` (settings in `config/pipeline.yaml`, prompts in `config/prompts/`) and writes JSON to `data/`.
- `site/`: static frontend (HTML, CSS and JavaScript, with no framework and no build step). It reads the JSON in `data/` and is published on GitHub Pages. `python -m pipeline.build_site` puts `site/` and `data/` together in `_site/`, rebuilds the archive index and `data/entities.json` there from the editions, and adds the generated files the frontend needs (`data/editions.json`, `data/panels/`, with what the map of each day shows, `data/rubric.json` and `data/site.json`); none of them is committed. In each deploy, `python -m pipeline.share_image` draws the image of shared links.
- `.github/workflows/`: `daily.yml` builds and publishes the edition; `clock.yml` starts it on time; `telegram.yml` sends the post of the day to the Telegram channel; `alert.yml` opens an issue when one of them fails; `heartbeat.yml` makes a weekly commit; `ci.yml` runs the tests; `pages.yml` deploys the site by hand; `sources-check.yml` checks the real sources by hand.
- `prototype/index.html`: edition 0, made by hand. It's the design reference for the frontend.
- `data/editions/2026-12-21.json`: edition 0 in schema v1. It's used as a fixture.

## Rules

- **Secrets.** There are two keys: `ANTHROPIC_API_KEY`, in the GitHub Actions secrets, and `TELEGRAM_BOT_TOKEN`, in the `telegram` environment, which only `main` can use. Each one goes to a single step (a test checks it) and lives nowhere else. Don't ask for them, don't write them to any file, don't print them in logs and don't put them in the session's environment variables.
- **No real calls to the Claude API, to the sources or to Telegram from the Claude Code session.** The cloud environment has limited network access and Console keys are blocked there. Everything is tested with `--dry-run` and fixtures recorded in `tests/fixtures/`. Real runs happen only in GitHub Actions.
- **One milestone, one branch, one PR.** The milestones are in `docs/BRIEF.md`. Don't mix milestones in one PR.
- **Tests before every push:** `make lint test` (ruff, JSON Schema validation and pytest). CI runs the same.
- **Don't hand-edit** `data/editions/*`, `data/index-*.json` or `data/entities.json`: the pipeline generates them (`python -m pipeline archive` rebuilds the last two). Edition 0 is the exception.
- **Versioned data schema.** If you change the schema, bump `schema_version` and keep the frontend able to read older editions.
- **The Android app reads the site.** AI News Accordion depends on two files in `data/` and on three pages ("What the Android app reads", in `docs/BRIEF.md`). Before changing any of that, tell the owner and wait: the installed apps can't be changed at once.
- **Copyright.** Store only the title, the link and an original 2–3 sentence summary. Never the full text of an article.
- **Language.** Everything that is published is in English: the site UI, the content the pipeline generates (`title`, `summary`, `why`, `tags`, `date_label`), config (`sources.csv`, `rubric.yaml`, `entities.yaml`), docs (`CLAUDE.md`, `BRIEF.md`, `HANDOFF.md`, `README.md`), code, comments, commit messages, branch names, and PR titles and descriptions. Dates shown to readers use the English format (`Dec 17`). The only thing in Spanish is what you write to the repo owner in the Claude Code conversation.
- **Dependencies.** The `requirements/*.in` files have what the project uses, and the `.txt` files every library with its fingerprint. Never install in a workflow without `--require-hashes`.
- **Workflows.** Pin third-party actions to a commit SHA. Minimal permissions per job. No `pull_request_target` triggers.

## Git and GitHub

- **Commit messages** follow [Conventional Commits](https://www.conventionalcommits.org/): `type(scope): summary`.
  - Types: `feat`, `fix`, `docs`, `test`, `build`, `ci`, `refactor`, `chore`. Optional scopes: `pipeline`, `site`, `schemas`, `config`, `data`, `ci`, `docs`.
  - The summary is imperative, lowercase, with no final period and at most 72 characters. It says what changes, without internal references such as milestone numbers or option letters.
  - The body, wrapped at 72 characters, explains what changed and why.
- **Authorship.** Commits are authored by the repo owner with the GitHub noreply address `rlucendo <25509487+rlucendo@users.noreply.github.com>` (set it with `git config user.name` and `git config user.email` in the clone). Never use the owner's personal email. Don't add `Co-authored-by` trailers, session links or "generated with" lines to commits or PR descriptions.
- **Branches:** `type/short-description`, for example `feat/core-sources` or `fix/rubric-quotes`.
- **Pull requests.** The title follows the commit format, because PRs are squash-merged and the title becomes the commit on `main`. The description has three sections: Summary, Changes and How to test. The owner reviews every PR; merge only after the owner says it's OK. GitHub deletes the branch on merge.

## Commands

- `make install`: installs the libraries and the dev tools (pytest, ruff) in the versions of `requirements/dev.txt`. Use a Python 3.12 virtualenv.
- `make lock`: writes `requirements/*.txt` again after a change in a `requirements/*.in` file. It needs pip-tools and Python 3.12.
- `make test`: validates `data/` and runs the tests, including the browser tests (Chromium through Playwright; in a new machine run `python -m playwright install chromium` once).
- `make lint`: style and formatting checks (`make format` fixes them).
- `python -m pipeline.validate [DIR]`: checks the editions and the index in `data/` (or `DIR`) against `schemas/` and the rubric.
- `python -m pipeline fetch --dry-run`: fetches the enabled sources from `tests/fixtures/sources/`, normalizes them and keeps the window; writes `out/fetch/`.
- `python -m pipeline group`: groups the fetched items that are the same news and measures coverage and traction; writes `out/group/`.
- `python -m pipeline enrich --dry-run`: classifies, scores and describes each group with recorded Claude answers from `tests/fixtures/claude/`; writes `out/enrich/`. Without `--dry-run` it calls the Claude API, which only happens in Actions.
- `python -m pipeline run --dry-run`: full pipeline with fixtures and recorded Claude answers; writes the edition to `out/data/editions/`, never to `data/`.
- `python -m pipeline run`: real run, only in Actions (`daily.yml`, with `ANTHROPIC_API_KEY`); writes `data/editions/YYYY-MM-DD.json`.
- `python -m pipeline run --update`: adds what's new to today's edition instead of building it again.
- `python -m pipeline due`: says what `daily.yml` has to do now: `build`, `update` or `none`.
- `python -m pipeline archive`: applies `config/blocklist.yaml` to the editions in `data/` and rebuilds `data/index-YYYY.json` and `data/entities.json` from them.
- `python -m pipeline.post --out DIR`: writes the Telegram post of the latest edition in `_site/`, without sending it.
- `make share`: builds the site and draws the image of shared links, `_site/share.png`.
- `make serve`: builds the site into `_site/` and serves it at http://127.0.0.1:8000/.
