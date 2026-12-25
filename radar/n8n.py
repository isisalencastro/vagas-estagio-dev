"""Starts the n8n workflow through its webhook. The workflow delivers its results to POST /api/jobs."""

from __future__ import annotations

import os

import httpx

from .pipeline import Report
from .store import Store

TIMEOUT = httpx.Timeout(1800.0, connect=10.0)  # the webhook only answers when the workflow ends


class WorkflowError(Exception):
    """The workflow did not run. The message is safe to show in the interface."""


def webhook_url() -> str:
    return os.getenv("N8N_WEBHOOK_URL", "").strip()


async def run(store: Store, options: dict) -> Report:
    headers = {
        os.getenv("N8N_WEBHOOK_HEADER", "").strip() or "X-Webhook-Secret": os.getenv(
            "N8N_WEBHOOK_SECRET", ""
        ).strip()
    }
    total, scored = store.counts()
    delivery = store.last_delivery()
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.post(webhook_url(), json=options, headers=headers)
    except httpx.TimeoutException as exc:
        raise WorkflowError("n8n took too long. Look at the execution in n8n.") from exc
    except httpx.TransportError as exc:
        raise WorkflowError("n8n did not answer. Check that it is running.") from exc
    if response.status_code in (401, 403):
        raise WorkflowError("n8n refused the webhook secret. Check N8N_WEBHOOK_SECRET.")
    if response.status_code == 404:
        raise WorkflowError("n8n does not know this webhook. Check that the workflow is active.")
    # With nothing new the workflow stops before its last node, and n8n reports that as a 500.
    nothing_new = "No item to return" in response.text
    if response.is_error and not nothing_new:
        raise WorkflowError(f"The workflow failed ({response.status_code}). Look at the execution in n8n.")

    try:
        answer = response.json()
    except ValueError:
        answer = {}
    answer = answer if isinstance(answer, dict) else {}
    new_total, new_scored = store.counts()
    found = answer.get("total_encontradas")
    report = Report(found, found, new_total - total, new_scored - scored)
    report.warnings = [line for line in str(answer.get("texto", "")).splitlines() if line.startswith("⚠️")]
    if answer.get("aprovadas") and store.last_delivery() == delivery:
        report.warnings.append(
            "n8n found postings but did not deliver them. Check the node Salvar no painel."
        )
    return report
