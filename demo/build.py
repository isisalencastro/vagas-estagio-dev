"""Build the public demo in docs/: the real interface with invented postings.  python demo/build.py"""

import json
import shutil
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).parents[1]
WEB, DOCS = ROOT / "radar/web", ROOT / "docs"
SITE = "https://isisalencastro.github.io/vagas-estagio-dev"
ABOUT = "Finds software internships, scores them with AI and tracks each application."
PREVIEW = f"""  <meta name="description" content="{ABOUT}">
  <meta property="og:type" content="website">
  <meta property="og:title" content="Job Radar: internships, scored for you">
  <meta property="og:description" content="{ABOUT}">
  <meta property="og:url" content="{SITE}/">
  <meta property="og:image" content="{SITE}/img/cover.png">
  <meta name="twitter:card" content="summary_large_image">
</head>"""

if __name__ == "__main__":
    shutil.copytree(WEB, DOCS, dirs_exist_ok=True)
    page = (WEB / "index.html").read_text(encoding="utf-8")
    page = page.replace('<html lang="en">', '<html lang="en" data-demo>').replace("</head>", PREVIEW)
    (DOCS / "index.html").write_text(page, encoding="utf-8")
    jobs = json.loads((ROOT / "demo/jobs.json").read_text(encoding="utf-8"))
    for i, job in enumerate(jobs, 1):
        day = date(2026, 12, 21) - timedelta(days=job.pop("days_ago"))
        job |= {"id": i, "posted_at": day.isoformat(), "url": "https://example.com/"}
    jobs.sort(key=lambda job: -1 if job["score"] is None else job["score"], reverse=True)
    (DOCS / "demo.json").write_text(json.dumps(jobs, ensure_ascii=False, indent=1), encoding="utf-8")
    (DOCS / ".nojekyll").touch()
