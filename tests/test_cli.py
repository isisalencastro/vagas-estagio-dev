import asyncio
import csv

import httpx
import pytest

from radar import cli, collect, http_utils, pipeline, scoring
from radar.models import Job
from radar.scoring import Outcome, Score
from radar.store import Store


def job(n, **kw):
    return Job(
        **{"title": f"Intern {n}", "company": "Acme", "url": f"https://a.com/{n}", "source": "gupy", **kw}
    )


@pytest.fixture
def radar(monkeypatch, tmp_path):
    """The CLI with fake postings and a fake scorer that counts its calls."""
    asked = []

    async def fake_collect(client, **kw):
        return collect.Result([job(1), job(2)], 3, {"gupy": 3}, {"gupy": ["ok"], "indeed": ["blocked"]})

    async def fake_score(jobs, profile):
        asked.extend(j.title for j in jobs)
        return [
            Outcome(
                j,
                Score(
                    is_internship=True, remote=True, score=90 if j.title == "Intern 1" else 20, reason="why"
                ),
            )
            for j in jobs
        ]

    monkeypatch.setattr(pipeline, "collect", fake_collect)
    monkeypatch.setattr(scoring, "score_jobs", fake_score)
    profile = tmp_path / "profile.md"
    profile.write_text("Python")
    db = tmp_path / "data" / "jobs.db"
    return lambda *args: cli.main(["--db", str(db), *args]), asked, str(profile)


def test_search_scores_each_posting_once(radar, capsys):
    run, asked, profile = radar
    assert run("search", "--profile", profile) == 0
    out = capsys.readouterr()
    assert "3 found, 2 unique, 2 new" in out.out and "Intern 1" in out.out and "Intern 2" not in out.out
    assert "indeed: blocked" in out.err
    run("search", "--profile", profile)
    assert "0 new" in capsys.readouterr().out
    assert sorted(asked) == ["Intern 1", "Intern 2"]


def test_search_without_a_profile_never_calls_the_model(radar):
    run, asked, _ = radar
    assert run("search") == 0
    assert asked == []


def test_mark_list_and_export(radar, capsys, tmp_path):
    run, _, _ = radar
    run("search")
    assert run("mark", "1", "applied") == 0
    assert run("mark", "99", "applied") == 1
    capsys.readouterr()
    run("list", "--status", "applied")
    assert "Intern 1" in (out := capsys.readouterr().out) and "Intern 2" not in out
    run("export", str(tmp_path / "jobs.csv"))
    assert len(list(csv.DictReader((tmp_path / "jobs.csv").open()))) == 2


def test_failed_postings_stay_pending():
    with Store(":memory:") as store:
        assert store.add([job(1), job(1)]) == 1
        [pending] = store.pending(10)
        store.save_score(pending, Score(is_internship=True, remote=False, score=70, reason=""), "m")
        assert store.pending(10) == []


def test_retries_when_the_site_is_busy(monkeypatch):
    monkeypatch.setattr(http_utils, "RETRY_WAITS", (0, 0))
    replies = [httpx.Response(429), httpx.ConnectError("x"), httpx.Response(200, text="hi")]

    def handle(request):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await http_utils.fetch_html(client, "https://a.com")

    assert asyncio.run(go()) == "hi"
