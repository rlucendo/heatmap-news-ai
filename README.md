# AI News Map

What's new in AI, every day, on a map. **[Open the latest edition](https://rlucendo.github.io/heatmap-news-ai/)**

[![The most relevant AI news of the latest edition, drawn as a map](https://rlucendo.github.io/heatmap-news-ai/share.png)](https://rlucendo.github.io/heatmap-news-ai/)

The image shows the top stories of the latest edition. The full map has between 30 and 40.

## How to read it

- **Each tile is a story.** The bigger the tile, the more relevant the story.
- **The color says how soon you can use it:** green is ready now, orange is emerging and violet is long term.
- **The blocks are the type:** tools, models, research, sources, news and labs.

Open a tile to see why it matters, a short summary, its sources and how it was scored. Every edition stays in the archive, and the search covers all of them. To follow the map every day, add its [RSS feed](https://rlucendo.github.io/heatmap-news-ai/feed.xml) to your reader.

> The titles, summaries and scores are written by an AI model, Claude. Nobody reviews them before they're published, so they can contain mistakes. Check the linked sources before you rely on them.

## How it works

1. A Python program reads [about two dozen public sources](config/sources.csv): blogs of AI labs, news outlets, newsletters, Hacker News, GitHub and Hugging Face.
2. It groups the entries that tell the same story, and measures how many sources cover it and how much attention it gets.
3. Claude classifies each story, scores it with a [public rubric](config/rubric.yaml) and writes its title and summary. It also says which stories were already published.
4. The most relevant ones make the edition of the day, a JSON file in [`data/editions/`](data/editions/).
5. The site, in plain HTML, CSS and JavaScript, draws the map from that file.

The map is ready around 8:00 in Madrid, and gets the news of the day around 13:30 and 20:30. Everything runs on GitHub Actions and GitHub Pages, without a server or a database. Claude usually costs less than a dollar a day.

## Use the data

The editions are public, under the [CC BY 4.0](data/LICENSE) license:

- The list of editions: [`data/editions.json`](https://rlucendo.github.io/heatmap-news-ai/data/editions.json)
- One edition: [`data/editions/2026-12-22.json`](https://rlucendo.github.io/heatmap-news-ai/data/editions/2026-12-22.json)
- Their format: [`schemas/edition.schema.json`](schemas/edition.schema.json)

## Run it on your computer

You need Python 3.12.

```bash
git clone https://github.com/rlucendo/heatmap-news-ai.git
cd heatmap-news-ai
python3.12 -m venv .venv
source .venv/bin/activate
make install
```

See the site with the published editions, at http://127.0.0.1:8000/:

```bash
make serve
```

Try the whole pipeline with recorded sources and answers, without a key or a cost:

```bash
python -m pipeline run --dry-run
```

Run the checks. The first time, the browser tests need Chromium (`python -m playwright install chromium`):

```bash
make lint test
```

## Publish your own

1. Fork the repo and turn on its workflows in the **Actions** tab.
2. In **Settings → Pages**, choose GitHub Actions as the source.
3. In **Settings → Secrets and variables → Actions**, add `ANTHROPIC_API_KEY`. Set a spending limit for that key in the Claude Console.
4. In **Settings → Environments**, create `clock` with a wait timer of 20 minutes. It starts the editions on time.
5. Change the sources, the rubric, with its reader profile, and the address of the site in [`config/`](config/). The program tells each source who it is in `pipeline/http.py`: put your address there too.
6. Run the **Clock** workflow once.

## What's where

| Folder | What it has |
| --- | --- |
| [`config/`](config/) | Sources, rubric, prompts and settings |
| [`pipeline/`](pipeline/) | The program that makes each edition |
| [`site/`](site/) | The website |
| [`data/`](data/) | The editions and the archive |
| [`docs/`](docs/) | [How it's built](docs/BRIEF.md) and [why](docs/HANDOFF.md) |

## Mistakes, removals and security

- To correct a story or take it down, read [how to ask for it](https://rlucendo.github.io/heatmap-news-ai/about.html#removal).
- For a problem with the site or the code, [open an issue](https://github.com/rlucendo/heatmap-news-ai/issues).
- For a security flaw, [report it in private](https://github.com/rlucendo/heatmap-news-ai/security/advisories/new).

AI News Map is a non-commercial project. It isn't affiliated with the companies it mentions.

## License

- Code: [MIT](LICENSE).
- Data in `data/` (summaries, scores and classifications): [CC BY 4.0](data/LICENSE). Article titles and links belong to their publishers; follow the source links for the full stories.
- Fonts in `site/fonts/`: [SIL Open Font License 1.1](site/fonts/).
