"""Looking up on Hacker News the stories that come from sources without points."""

import json
from datetime import UTC, datetime

import pytest

from pipeline import cli
from pipeline.attention import CANDIDATES, Attention, AttentionSettings, fetch_posts
from pipeline.http import SourceError
from pipeline.models import Cluster, Item
from pipeline.signals import score_clusters

NOW = datetime(2026, 12, 22, 7, tzinfo=UTC)
# 40 posts about other things, with 20, 30... 410 points.
OTHERS = [
    {
        "id": str(n),
        "title": f"Topic{n} and subject{n} today",
        "url": f"https://other.example/{n}",
        "points": p,
    }
    for n, p in enumerate(range(20, 420, 10))
]


def _post(post_id: str, title: str, points: int, url: str = "") -> dict:
    return {"id": post_id, "title": title, "url": url, "points": points}


def _cluster(
    title: str, url: str = "https://lab.example/news", source: str = "The Decoder", **signals
) -> Cluster:
    item = Item(source, "C", 3, title, url, NOW, "", {k: float(v) for k, v in signals.items()})
    return Cluster("c-1", [item])


class Answer:
    def __init__(self, body: object) -> None:
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode()

    def get(self, url, *, headers=None):
        self.url = url
        return self.body


def test_one_request_asks_for_the_posts_that_got_noticed():
    hits = [
        {"objectID": "1", "title": "A", "url": "https://a.example/", "points": 90, "story_text": "Long text"},
        {"objectID": "2", "title": "Ask HN: B?", "url": None, "points": 40},
        {"objectID": "3", "title": None, "points": 30},
        {"objectID": "4", "title": "Without points", "points": None},
    ]
    http = Answer({"hits": hits})
    settings = AttentionSettings("https://hn.algolia.com/api/v1/search?tags=story", days=4, at_least=20)
    assert fetch_posts(http, NOW, settings) == [
        _post("1", "A", 90, "https://a.example/"),
        _post("2", "Ask HN: B?", 40),
    ]
    assert f"created_at_i%3E{int(NOW.timestamp()) - 4 * 86400}%2Cpoints%3E%3D20" in http.url
    assert "tags=story" in http.url and "hitsPerPage=1000" in http.url


@pytest.mark.parametrize("body", [b"<html>", {"error": "x"}, []])
def test_a_strange_answer_is_an_error(body):
    with pytest.raises(SourceError):
        fetch_posts(Answer(body), NOW, AttentionSettings.load())


def test_a_post_with_the_same_link_measures_the_story(rubric):
    posts = [*OTHERS, _post("90", "Voyager", 635, "https://www.lab.example/news/")]
    story = _cluster("A lab presents a model")
    score_clusters([story], rubric, Attention(posts))
    assert [post.title for post in story.posts] == ["Voyager"] and story.candidates == []
    assert story.traction_measured and story.traction == 99


def test_a_story_that_nobody_noticed_gets_the_least(rubric):
    traction = rubric["criteria"]["traction"]
    story = _cluster("A lab presents a model")
    score_clusters([story], rubric, Attention(OTHERS))
    assert story.traction == traction["unnoticed"] < traction["neutral"]
    # A few points aren't worse than none.
    score_clusters([story], rubric, Attention([*OTHERS, _post("90", "V", 20, "https://lab.example/news")]))
    assert story.traction == traction["unnoticed"]
    # Without the posts there is nothing to say about it.
    score_clusters([story], rubric)
    assert story.traction == traction["neutral"] and not story.traction_measured


def test_what_comes_from_hacker_news_keeps_its_own_points(rubric):
    posts = [*OTHERS, _post("90", "Voyager", 635, "https://lab.example/news")]
    story = _cluster("Voyager", source="Hacker News · front page", hn_points=635)
    score_clusters([story], rubric, Attention(posts))
    assert story.traction == 50 and not story.posts and not story.candidates


def test_posts_with_uncommon_words_in_common_are_candidates(rubric):
    posts = [
        *OTHERS,
        _post(
            "90", "4k malicious agent skills on skills.sh deliver an infostealer", 330, "https://r.example/x"
        ),
        _post("91", "Topic3 is not a malicious topic", 300),
        # It wouldn't change anything, so nobody has to check it.
        _post("92", "Malicious skills on skills.sh", 20),
    ]
    story = _cluster("Malicious skills on skills.sh installed malware for weeks")
    score_clusters([story], rubric, Attention(posts))
    assert [post.id for post in story.candidates] == ["90"]
    assert story.candidates[0].site == "r.example"
    # Until Claude confirms it, it doesn't count.
    assert story.traction == rubric["criteria"]["traction"]["unnoticed"]


def test_only_the_closest_posts_are_candidates():
    posts = [*OTHERS, *(_post(f"9{n}", f"Voyager GPT-Ada physics part{n}", 100 + n) for n in range(5))]
    found = Attention(posts).candidates(_cluster("Voyager and GPT-Ada, for physics part3"))
    assert len(found) == CANDIDATES and found[0].id == "93"


def test_too_few_posts_measure_nothing(tmp_path):
    path = tmp_path / "attention.json"
    assert Attention.load(path) is None
    for posts, usable in ((OTHERS[:5], False), (OTHERS, True)):
        path.write_text(json.dumps({"posts": posts}), encoding="utf-8")
        assert (Attention.load(path) is not None) == usable


def test_the_edition_is_built_without_hacker_news(tmp_path, monkeypatch, caplog):
    def fail(*args):
        raise SourceError("HTTP 503 from hn.algolia.com")

    monkeypatch.setattr(cli, "fetch_posts", fail)
    data = tmp_path / "data"
    (data / "editions").mkdir(parents=True)
    assert cli.main(["run", "--dry-run", "--out", str(tmp_path / "out"), "--data", str(data)]) == 0
    assert "couldn't look up the stories on Hacker News: HTTP 503" in caplog.text
    [path] = (tmp_path / "out" / "data" / "editions").glob("*.json")
    items = json.loads(path.read_text(encoding="utf-8"))["items"]
    seed = next(i for i in items if i["short_name"] == "Agent evaluation startup")
    assert seed["scores"]["traction"] == 50


def test_the_dry_run_looks_the_stories_up(tmp_path):
    assert cli.main(["run", "--dry-run", "--out", str(tmp_path)]) == 0
    enriched = json.loads((tmp_path / "enrich" / "items.json").read_text(encoding="utf-8"))["items"]
    noticed = {i["short_name"]: [p["points"] for p in i["posts"]] for i in enriched if i["posts"]}
    # One by its link, and one that Claude confirms.
    assert noticed == {"30B model on one GPU": [210], "Agent evaluation startup": [340]}
