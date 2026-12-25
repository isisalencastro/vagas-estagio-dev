import json
import re
import time
from pathlib import Path

import httpx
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
    monkeypatch.delenv("N8N_WEBHOOK_URL", raising=False)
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


POSTING = {
    "title": "Dev Intern", "company": "Beta", "url": "https://b.com/2?utm_source=x", "source": "linkedin",
    "found_at": "2026-12-21", "score": 80, "reason": "Fits.",
}  # fmt: skip


def test_n8n_delivery_keeps_your_status_and_existing_scores(client):
    assert client.get("/api/backend").json() == {"n8n": False, "last_delivery": None}
    failed = POSTING | {"score": None, "reason": ""}
    assert client.post("/api/jobs", json={"jobs": [failed]}).json() == {"received": 1, "new": 1}
    [row] = [j for j in client.get("/api/jobs").json() if j["company"] == "Beta"]
    client.patch(f"/api/jobs/{row['id']}", json={"status": "applied"})
    for score in (80, 10):  # the first fills the gap, the second changes nothing
        assert client.post("/api/jobs", json={"jobs": [POSTING | {"score": score}]}).json()["new"] == 0
    [row] = [j for j in client.get("/api/jobs").json() if j["company"] == "Beta"]
    assert (row["score"], row["status"]) == (80, "applied")
    assert client.get("/api/backend").json()["last_delivery"]
    bad = POSTING | {"url": "javascript:alert(1)"}
    assert client.post("/api/jobs", json={"jobs": [bad]}).status_code == 422


@pytest.mark.parametrize("status, expected", [(200, ""), (403, "secret"), (404, "active"), (500, "failed")])
def test_run_starts_the_n8n_workflow(client, monkeypatch, status, expected):
    sent = []

    def answer(request):
        sent.append(request)
        if status == 200:
            with webapp.open_store() as store:
                store.deliver([(Job("New", "C", "https://c.com/3", "gupy"), 75, "ok", "n8n")])
        text = "Fim\n⚠️ indeed: blocked"
        return httpx.Response(status, json={"total_encontradas": 5, "aprovadas": 1, "texto": text})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        webapp.n8n.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer))
    )
    monkeypatch.setenv("N8N_WEBHOOK_URL", "http://n8n/webhook/buscar-vagas")
    monkeypatch.setenv("N8N_WEBHOOK_SECRET", "s3")
    assert client.post("/api/run", json={"since_days": 3}).status_code == 202
    while (state := client.get("/api/run").json())["running"]:
        time.sleep(0.01)
    assert sent[0].headers["X-Webhook-Secret"] == "s3"
    assert json.loads(sent[0].content) == {"since_days": 3, "remote_only": False}
    if expected:
        assert expected in state["error"]
    else:
        report = state["report"]
        assert (report["found"], report["new"], report["scored"]) == (5, 1, 1)
        assert report["warnings"] == ["⚠️ indeed: blocked"]


def test_n8n_with_nothing_new_is_not_a_failure(client, monkeypatch):
    body = {"code": 0, "message": "No item to return was found"}
    transport = httpx.MockTransport(lambda request: httpx.Response(500, json=body))
    real = httpx.AsyncClient
    monkeypatch.setattr(webapp.n8n.httpx, "AsyncClient", lambda **kw: real(transport=transport))
    monkeypatch.setenv("N8N_WEBHOOK_URL", "http://n8n/webhook/buscar-vagas")
    client.post("/api/run", json={})
    while (state := client.get("/api/run").json())["running"]:
        time.sleep(0.01)
    assert state["error"] == "" and state["report"]["new"] == 0


def test_the_workflow_page_shows_the_real_n8n_nodes():
    root = Path(__file__).parents[1]
    workflow = json.loads((root / "n8n/workflow-vagas-estagio.json").read_text(encoding="utf-8"))
    script = (root / "radar/web/app.js").read_text(encoding="utf-8")
    drawn = re.search(r"const WORKFLOW = (\[.*?\n\]);", script, re.S).group(1)
    assert set(re.findall(r'\{ node: "([^"]+)"', drawn)) == {node["name"] for node in workflow["nodes"]}
