import asyncio
import json
from pathlib import Path

import anthropic
import httpx2
import pytest

from radar import evaluate, scoring
from radar.models import Job
from radar.scoring import Outcome, Score

JOB = Job(title="Dev Intern", company="Acme", url="https://a.com/1", source="gupy", description="Python")
GOOD = {"is_internship": True, "remote": True, "score": 91, "reason": "Matches."}


def claude(*replies):
    """A real SDK client whose HTTP layer returns canned replies and records requests."""
    sent, queue = [], list(replies)

    def handle(request):
        sent.append(json.loads(request.content))
        reply = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(reply, int):
            body = {"type": "error", "error": {"type": "api_error", "message": "nope"}}
            return httpx2.Response(reply, json=body)
        stop, content = reply
        text = content if isinstance(content, str) else json.dumps(content)
        return httpx2.Response(
            200,
            json={
                "id": "msg_1", "type": "message", "role": "assistant", "model": "test",
                "content": [{"type": "text", "text": text}] if text else [],
                "stop_reason": stop, "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )  # fmt: skip

    http = httpx2.AsyncClient(transport=httpx2.MockTransport(handle))
    return anthropic.AsyncAnthropic(api_key="test", http_client=http, max_retries=0), sent


def run(client, jobs=(JOB,)):
    return asyncio.run(scoring.score_jobs(list(jobs), "Python student", client=client))


def test_scores_a_posting():
    client, sent = claude(("end_turn", GOOD))
    [outcome] = run(client)
    assert outcome.score == Score(**GOOD)
    assert "Python student" in sent[0]["system"]
    assert sent[0]["output_config"]["format"]["type"] == "json_schema"


def test_a_job_that_is_not_an_internship_never_passes_the_cap():
    client, _ = claude(("end_turn", GOOD | {"is_internship": False, "score": 100}))
    assert run(client)[0].score.score == scoring.NOT_INTERNSHIP_CAP


@pytest.mark.parametrize(
    "reply", [("refusal", ""), ("schema_enforcement_failed", ""), ("max_tokens", '{"score": 9'), 529]
)
def test_an_unusable_answer_becomes_an_error_not_a_zero(reply):
    client, _ = claude(reply)
    [outcome] = run(client)
    assert outcome.score is None and outcome.error


def test_one_failure_does_not_stop_the_others():
    client, _ = claude(("end_turn", GOOD), 500, ("end_turn", GOOD))
    assert sorted(bool(o.score) for o in run(client, [JOB] * 3)) == [False, True, True]


def test_a_bad_key_stops_after_one_request():
    client, sent = claude(401)
    with pytest.raises(scoring.ScoringUnavailable):
        run(client, [JOB] * 5)
    assert len(sent) == 1


def test_missing_credentials_have_a_clear_error(monkeypatch, tmp_path):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    with pytest.raises(scoring.ScoringUnavailable):
        asyncio.run(scoring.score_jobs([JOB], "x"))


def test_eval_report_separates_false_alarms_from_misses():
    cases = [
        evaluate.Case(JOB, 90, 100),
        evaluate.Case(JOB, 0, 39),
        evaluate.Case(JOB, 0, 39),
        evaluate.Case(JOB, 0, 39),
    ]
    scores = [50, 80, 10]
    outcomes = [Outcome(JOB, Score(**GOOD | {"score": s})) for s in scores] + [Outcome(JOB, error="x")]
    result = evaluate.report(cases, outcomes, 70)
    assert [result[k] for k in ("in_range", "false_alarms", "misses", "failed")] == [1, 1, 1, 1]


def test_example_eval_file_is_valid():
    profile, cases = evaluate.load(Path(__file__).parents[1] / "examples/eval.json")
    assert profile and len(cases) >= 10
    assert all(0 <= c.low <= c.high <= 100 for c in cases)
