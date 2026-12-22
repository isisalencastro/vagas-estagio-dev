import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from adapters import gupy, linkedin
from http_utils import looks_blocked
from markdown_utils import iter_links
from models import UNKNOWN_COMPANY, Job, canonical_url, detect_remote

ROOT = Path(__file__).parents[1]


def job(**kw):
    return Job(**{"title": "Dev Intern", "company": "Acme", "url": "https://a.com/1", "source": "gupy", **kw})


def test_canonical_url_drops_tracking():
    assert canonical_url("https://www.X.com/job/1/?refId=9#top") == "https://x.com/job/1"


def test_canonical_url_keeps_the_indeed_job_id():
    a = canonical_url("https://br.indeed.com/viewjob?jk=aaa&from=x")
    b = canonical_url("https://br.indeed.com/viewjob?jk=bbb")
    assert a != b


@pytest.mark.parametrize(
    "text, expected",
    [("Vaga 100% remoto", True), ("Remote", True), ("Híbrido, 2 dias remoto", False), ("São Paulo", False)],
)
def test_detect_remote(text, expected):
    assert detect_remote(text) is expected


def test_dedup_by_url_and_by_title_and_company():
    jobs = [job(), job(url="https://a.com/1?utm=x"), job(url="https://b.com/2"), job(title="Other", url="https://b.com/3")]
    assert [j.url for j in main._dedup(jobs)] == ["https://a.com/1", "https://b.com/3"]


def test_dedup_keeps_same_title_when_company_is_unknown():
    jobs = [job(company=UNKNOWN_COMPANY), job(company=UNKNOWN_COMPANY, url="https://b.com/2")]
    assert len(main._dedup(jobs)) == 2


def test_gupy_card_with_nested_image():
    md = (
        "[![Image 3](logo.png) Acme ### Estágio em Software Campinas - SP Remote "
        "Internship * * * Published on: 25/05/2026](https://acme.gupy.io/job/abc)"
    )
    [(text, url)] = iter_links(md, gupy._JOB_URL_RE)
    parsed = gupy._parse_card(text, url)
    assert (parsed.title, parsed.company) == ("Estágio em Software", "Acme")
    assert (parsed.location, parsed.remote, parsed.posted_at) == ("Campinas - SP", True, "2026-05-25")


def test_linkedin_card():
    html = """<div class="base-card"><a class="base-card__full-link" href="https://br.linkedin.com/jobs/view/dev-1234567?refId=1"></a>
    <h3 class="base-search-card__title"> Dev Intern </h3><h4 class="base-search-card__subtitle"><a>Acme</a></h4>
    <span class="job-search-card__location">Porto Alegre</span><time datetime="2026-08-20"></time></div>"""
    [parsed] = linkedin._parse_cards(html)
    assert parsed.url.endswith("dev-1234567") and linkedin._job_id(parsed.url) == "1234567"
    assert (parsed.title, parsed.company, parsed.posted_at) == ("Dev Intern", "Acme", "2026-08-20")


def test_challenge_page_is_detected():
    assert looks_blocked("<title>Just a moment...</title>")


class FakeSource:
    REQUIRES_AUTH = False

    def __init__(self, result):
        self.result = result

    async def search(self, client, **kw):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_search_isolates_a_failing_source(monkeypatch):
    monkeypatch.setattr(main, "API_KEY", "secret")
    monkeypatch.setattr(main, "REGISTRY", {"good": FakeSource(([job()], "ok")), "bad": FakeSource(RuntimeError("x"))})
    body = {"sources": ["good", "bad"], "keywords": ["dev"]}
    with TestClient(main.app) as client:
        assert client.post("/search", json=body).status_code == 401
        data = client.post("/search", json=body, headers={"X-API-Key": "secret"}).json()
    assert data["stats"]["total"] == 1
    assert data["stats"]["notes"] == {"good": ["ok"], "bad": ["error: RuntimeError"]}


def test_workflow_uses_the_property_names_from_the_schema():
    """A wrong name makes Notion answer 400, and every known job is paid for again."""
    schema = set(re.findall(r"^\| `([^`]+)`", (ROOT / "notion/SCHEMA.md").read_text(), re.M))
    nodes = {n["name"]: n["parameters"] for n in json.loads((ROOT / "n8n/workflow-vagas-estagio.json").read_text())["nodes"]}
    queried = re.findall(r"property: '([^']+)'", nodes["Notion: já existe?"]["jsonBody"])
    written = re.findall(r"^\s+'([^']+)': \{", nodes["Notion: criar vaga"]["jsonBody"], re.M)
    assert queried == ["Link da vaga"]
    assert set(queried + written) <= schema
