import time

import pytest
from fastapi.testclient import TestClient

from radar import main, scoring, webapp
from radar.models import Job
from radar.pipeline import Report
from radar.scoring import Score
from radar.store import Store


@pytest.fixture
def client(monkeypatch, tmp_path):
    db = tmp_path / "jobs.db"
    monkeypatch.setenv("JOB_RADAR_DB", str(db))
    monkeypatch.setattr(main, "API_KEY", "")
    webapp._run.update(task=None, report=None, error="")
    with Store(db) as store:
        job = Job(title="Dev Intern", company="Acme", url="https://a.com/1", source="gupy")
        store.add([job])
        store.save_score(job, Score(is_internship=True, remote=True, score=91, reason="Fits."), "m")
    with TestClient(main.app, base_url="http://localhost") as c:
        yield c


def test_lists_and_changes_status(client):
    [job] = client.get("/api/jobs").json()
    assert (job["title"], job["score"], job["remote"], job["status"]) == ("Dev Intern", 91, True, "new")
    assert client.patch(f"/api/jobs/{job['id']}", json={"status": "applied"}).status_code == 200
    assert client.get("/api/jobs").json()[0]["status"] == "applied"
    assert client.patch(f"/api/jobs/{job['id']}", json={"status": "x"}).status_code == 422
    assert client.patch("/api/jobs/99", json={"status": "saved"}).status_code == 404


def test_run_uses_the_saved_profile_only_when_scoring(client, monkeypatch):
    seen = []

    async def fake_run(http, store, **kw):
        seen.append(kw["profile"])
        return Report(found=3, unique=2, new=1)

    monkeypatch.setattr(webapp.pipeline, "run", fake_run)
    assert client.post("/api/run", json={"score": True}).status_code == 400  # no profile yet
    client.put("/api/profile", json={"text": "Python student"})
    for body in ({}, {"score": True}):
        assert client.post("/api/run", json=body).status_code == 202
        while (state := client.get("/api/run").json())["running"]:
            time.sleep(0.01)
        assert state["report"]["new"] == 1
    assert seen == ["", "Python student"]


def test_a_crash_is_reported_not_hidden(client, monkeypatch):
    async def broken(*args, **kw):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(webapp.pipeline, "run", broken)
    client.post("/api/run", json={})
    while (state := client.get("/api/run").json())["running"]:
        time.sleep(0.01)
    assert state["error"] and "secret detail" not in state["error"]


def test_interface_is_closed_to_other_sites(client, monkeypatch):
    assert client.get("/api/jobs", headers={"Host": "evil.example"}).status_code == 403
    monkeypatch.setattr(main, "API_KEY", "secret")
    assert client.get("/api/jobs").status_code == 401
    assert client.get("/api/jobs", headers={"X-API-Key": "secret", "Host": "home.example"}).status_code == 200


def test_serves_only_the_page_files(client):
    page = client.get("/")
    assert "Job Radar" in page.text and "default-src 'self'" in page.headers["content-security-policy"]
    assert client.get("/app.js").status_code == 200
    assert client.get("/jobs.db").status_code == 404


def test_search_api_for_n8n_is_unchanged(client, monkeypatch):
    class Fake:
        REQUIRES_AUTH = False

        async def search(self, *args, **kw):
            return [Job(title="Dev Intern", company="Acme", url="https://a.com/1", source="gupy")], "ok"

    monkeypatch.setattr(main, "REGISTRY", {"gupy": Fake()})
    monkeypatch.setattr("radar.collect.REGISTRY", {"gupy": Fake()})
    body = {
        "keywords": ["dev"], "sources": ["gupy"], "location": "Brazil", "since_days": 7,
        "remote_only": False, "limit_per_source": 25, "fetch_details": True,
    }  # fmt: skip
    answer = client.post("/search", json=body).json()
    needed = {
        "title",
        "company",
        "url",
        "location",
        "remote",
        "source",
        "posted_at",
        "found_at",
        "description",
    }
    assert needed <= answer["jobs"][0].keys()
    assert {"total", "notes"} <= answer["stats"].keys()


def test_model_error_leaves_postings_for_the_next_run(client, monkeypatch, tmp_path):
    async def unavailable(jobs, profile):
        raise scoring.ScoringUnavailable("no credentials")

    async def no_jobs(http, **kw):
        from radar.collect import Result

        return Result([Job(title="Other", company="B", url="https://b.com/2", source="gupy")], 1, {}, {})

    monkeypatch.setattr(scoring, "score_jobs", unavailable)
    monkeypatch.setattr(webapp.pipeline, "collect", no_jobs)
    client.put("/api/profile", json={"text": "x"})
    client.post("/api/run", json={"score": True})
    while (state := client.get("/api/run").json())["running"]:
        time.sleep(0.01)
    assert state["report"]["scoring_error"] == "no credentials"
    assert [j["score"] for j in client.get("/api/jobs").json()] == [91, None]
