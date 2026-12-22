"""Command line: search, score, review and track postings."""

from __future__ import annotations

import argparse
import asyncio
import csv
import os
import sys
from pathlib import Path

from . import evaluate, pipeline, scoring
from .adapters import REGISTRY
from .http_utils import make_client
from .store import STATUSES, Store, data_dir

DEFAULT_DB = data_dir() / "jobs.db"
COLUMNS = ("id", "score", "status", "title", "company", "location", "remote", "posted_at", "url", "reason")


def show(rows) -> None:
    if not rows:
        print("No postings to show.")
    for row in rows:
        score = "  -" if row["score"] is None else f"{row['score']:3}"
        place = "remote" if row["remote"] else row["location"] or "location not informed"
        print(f"{score}  #{row['id']}  {row['title']}\n         {row['company']} · {place} · {row['status']}")
        if row["reason"]:
            print(f"         {row['reason']}")
        print(f"         {row['url']}\n")


async def search(args) -> int:
    profile = args.profile.read_text(encoding="utf-8") if args.profile else ""
    async with make_client() as client:
        with Store(args.db) as store:
            report = await pipeline.run(
                client,
                store,
                profile=profile,
                max_score=args.max_score,
                keywords=args.keyword,
                sources=args.source,
                since_days=args.days,
                remote_only=args.remote,
                limit_per_source=args.limit,
            )
            for warning in report.warnings:
                print(f"! {warning}", file=sys.stderr)
            print(f"{report.found} found, {report.unique} unique, {report.new} new.\n")
            if report.scoring_error:
                print(f"Could not score: {report.scoring_error}\nRun again to score them.", file=sys.stderr)
                return 1
            if not profile:
                show(store.list(status="new", limit=args.show))
                print("Add --profile profile.md to have Claude score them.")
                return 0
            print(f"{report.scored} scored. Best matches, {args.min} or more:\n")
            show(store.list(min_score=args.min, status="new", limit=args.show))
    return 0


def list_jobs(args) -> int:
    with Store(args.db) as store:
        show(store.list(min_score=args.min, status=args.status, limit=args.show))
    return 0


def mark(args) -> int:
    with Store(args.db) as store:
        if store.mark(args.id, args.status):
            print(f"#{args.id} is now {args.status}.")
            return 0
    print(f"There is no posting #{args.id}.", file=sys.stderr)
    return 1


def export(args) -> int:
    with Store(args.db) as store, args.file.open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(COLUMNS)
        rows = store.list(limit=-1)
        # A leading quote stops spreadsheets from running text that looks like a formula.
        for row in rows:
            cells = (row[c] for c in COLUMNS)
            writer.writerow(f"'{c}" if isinstance(c, str) and c[:1] in "=+-@" and c else c for c in cells)
    print(f"{len(rows)} postings saved to {args.file}.")
    return 0


async def run_eval(args) -> int:
    profile, cases = evaluate.load(args.file)
    try:
        outcomes = await scoring.score_jobs([c.job for c in cases], profile)
    except scoring.ScoringUnavailable as exc:
        print(f"Could not score: {exc}", file=sys.stderr)
        return 1
    result = evaluate.report(cases, outcomes, args.min)
    print(f"Model: {scoring.MODEL}")
    print(f"In the expected range: {result['in_range']} of {result['cases']}")
    print(f"False alarms: {result['false_alarms']}  Missed: {result['misses']}  Failed: {result['failed']}")
    for title, expected, got in result["wrong"]:
        print(f"  {title}: {expected}, {got}")
    return 0


def serve(args) -> int:
    import uvicorn

    os.environ["JOB_RADAR_DB"] = str(args.db)
    print(f"Job Radar: http://{args.host}:{args.port}")
    uvicorn.run("radar.main:app", host=args.host, port=args.port)
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="job-radar", description=__doc__)
    p.add_argument("--db", type=Path, default=DEFAULT_DB, help="SQLite file (default: %(default)s)")
    sub = p.add_subparsers(required=True)

    s = sub.add_parser("search", help="find new postings and score them")
    s.add_argument("-k", "--keyword", action="append", help="search term, can be repeated")
    s.add_argument("--source", action="append", choices=sorted(REGISTRY))
    s.add_argument("--days", type=int, default=7, help="published in the last N days")
    s.add_argument("--remote", action="store_true", help="only remote postings")
    s.add_argument("--limit", type=int, default=25, help="per source and term")
    s.add_argument("--profile", type=Path, help="text file that describes you; turns scoring on")
    s.add_argument("--min", type=int, default=70, help="lowest score to show")
    s.add_argument("--max-score", type=int, default=40, help="most postings to send to Claude in one run")
    s.add_argument("--show", type=int, default=20)
    s.set_defaults(run=search)

    s = sub.add_parser("list", help="show saved postings")
    s.add_argument("--min", type=int)
    s.add_argument("--status", choices=STATUSES)
    s.add_argument("--show", type=int, default=20)
    s.set_defaults(run=list_jobs)

    s = sub.add_parser("mark", help="change the status of a posting")
    s.add_argument("id", type=int)
    s.add_argument("status", choices=STATUSES)
    s.set_defaults(run=mark)

    s = sub.add_parser("export", help="save everything to CSV")
    s.add_argument("file", type=Path)
    s.set_defaults(run=export)

    s = sub.add_parser("eval", help="check the scores against labelled postings")
    s.add_argument("file", type=Path, nargs="?", default=Path("examples/eval.json"))
    s.add_argument("--min", type=int, default=70)
    s.set_defaults(run=run_eval)

    s = sub.add_parser("serve", help="open the web interface and the API")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.set_defaults(run=serve)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    result = args.run(args)
    return asyncio.run(result) if asyncio.iscoroutine(result) else result


if __name__ == "__main__":
    sys.exit(main())
