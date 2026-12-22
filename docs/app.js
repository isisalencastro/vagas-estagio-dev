"use strict";

const STATUSES = [
  ["new", "New"], ["saved", "Saved"], ["applied", "Applied"], ["interview", "Interview"],
  ["offer", "Offer"], ["rejected", "Rejected"], ["dismissed", "Dismissed"],
];
const DEMO = document.documentElement.hasAttribute("data-demo");
const $ = (id) => document.getElementById(id);
const state = { jobs: [], tab: "new", open: null, profile: "" };

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((c) => c !== null));
  return node;
}

/* Talking to the server */

function ask(dialog) {
  return new Promise((done) => {
    dialog.returnValue = "";
    dialog.addEventListener("close", () => done(dialog.returnValue === "ok"), { once: true });
    dialog.showModal();
  });
}

async function call(method, path, body) {
  const headers = { "X-API-Key": sessionStorage.getItem("key") ?? "" };
  if (body) headers["Content-Type"] = "application/json";
  const response = await fetch(`api/${path}`, { method, headers, body: body && JSON.stringify(body) });
  if (response.status === 401) {
    if (!$("key-dialog").open && (await ask($("key-dialog")))) {
      sessionStorage.setItem("key", $("key").value.trim());
      return call(method, path, body);
    }
    throw new Error("The access key is missing.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "The server refused this.");
  return data;
}

function notice(text) {
  $("notice").textContent = text;
  $("notice").hidden = !text;
}

const guard = (fn) => async (...args) => {
  try {
    return await fn(...args);
  } catch (error) {
    notice(error instanceof TypeError ? "No connection to the server." : error.message);
  }
};

/* Drawing */

const place = (job) => (job.remote ? "Remote" : job.location || "Location not informed");
const date = (iso) => (iso ? new Date(`${iso.slice(0, 10)}T12:00`).toLocaleDateString("en", { day: "numeric", month: "short", year: "numeric" }) : "");

function visible() {
  const text = $("text").value.trim().toLowerCase();
  const min = Number($("min").value);
  return state.jobs.filter((job) =>
    job.status === state.tab
    && (!text || `${job.title} ${job.company}`.toLowerCase().includes(text))
    && (!$("remote").checked || job.remote)
    && (min === 0 || (job.score ?? -1) >= min));
}

function drawTabs() {
  $("tabs").replaceChildren(...STATUSES.map(([id, name]) => {
    const count = state.jobs.filter((job) => job.status === id).length;
    const button = el("button", { type: "button", onclick: () => { state.tab = id; state.open = null; draw(); } }, name, el("span", {}, String(count)));
    button.setAttribute("aria-pressed", String(id === state.tab));
    return button;
  }));
}

function drawList(jobs) {
  $("list").replaceChildren(...jobs.map((job) => {
    const button = el("button", { type: "button", onclick: () => open(job.id) },
      el("span", { className: "number" }, job.score === null ? "?" : String(job.score)),
      el("span", {}, el("strong", {}, job.title), el("small", {}, `${job.company} · ${place(job)}`)));
    button.setAttribute("aria-current", String(job.id === state.open));
    if (job.score === null) button.firstChild.title = "Not scored yet";
    return el("li", {}, button);
  }));
  $("empty").hidden = jobs.length > 0;
  $("empty").textContent = state.jobs.length === 0
    ? "Nothing here yet. Write your profile, then search."
    : state.jobs.some((job) => job.status === state.tab) ? "No posting matches these filters." : "No postings with this status.";
}

function drawDetail(job) {
  if (!job) return $("detail").replaceChildren();
  const scale = el("div", { className: "scale" });
  scale.setAttribute("aria-hidden", "true");
  for (let i = 0; i < 10; i += 1) scale.append(el("i", { className: i < Math.round((job.score ?? 0) / 10) ? "on" : "" }));
  const steps = el("div", { className: "steps" }, ...STATUSES.map(([id, name]) => {
    const button = el("button", { type: "button", onclick: guard(() => mark(job, id)) }, name);
    button.setAttribute("aria-pressed", String(id === job.status));
    return button;
  }));
  steps.setAttribute("role", "group");
  steps.setAttribute("aria-label", "Status of this posting");
  const facts = [job.company, place(job), date(job.posted_at), job.source].filter(Boolean).join(" · ");
  const safe = /^https?:\/\//i.test(job.url);
  $("detail").replaceChildren(
    el("button", { type: "button", className: "ghost back", onclick: () => document.body.classList.remove("reading") }, "Back to the list"),
    el("h2", {}, job.title),
    el("p", { className: "facts" }, facts),
    el("div", { className: "verdict" },
      el("span", { className: "number" }, job.score === null ? "?" : String(job.score)),
      el("div", {}, scale, el("p", {}, job.reason || "Not scored yet. Run a search with scoring turned on."))),
    ...(safe ? [el("a", { className: "apply", href: job.url, target: "_blank", rel: "noopener noreferrer" }, "Open the posting")] : []),
    steps,
    el("h3", {}, "Description"),
    el("p", { className: "description" }, job.description || "The source did not provide a description."),
  );
}

function draw() {
  const jobs = visible();
  if (!jobs.some((job) => job.id === state.open)) state.open = jobs[0]?.id ?? null;
  if (state.open === null) document.body.classList.remove("reading");
  drawTabs();
  drawList(jobs);
  drawDetail(jobs.find((job) => job.id === state.open));
}

function open(id) {
  state.open = id;
  draw();
  document.body.classList.add("reading");
  if (matchMedia("(max-width: 860px)").matches) { scrollTo(0, 0); $("detail").focus(); }
  else document.querySelector('#list [aria-current="true"]')?.focus();
}

/* Actions */

async function mark(job, status) {
  if (!DEMO) await call("PATCH", `jobs/${job.id}`, { status });
  job.status = status;
  notice("");
  draw();
}

async function load() {
  state.jobs = DEMO ? await (await fetch("demo.json")).json() : await call("GET", "jobs");
  draw();
}

function summary({ report, error }) {
  if (error || !report) return error;
  const lines = [`${report.found} found, ${report.unique} unique, ${report.new} new, ${report.scored} scored.`];
  if (report.scoring_error) lines.push(`Could not score: ${report.scoring_error}`);
  return [...lines, ...report.warnings].join("\n");
}

async function follow() {
  $("open-search").disabled = true;
  notice("Searching. This can take a few minutes.");
  try {
    let run = await call("GET", "run");
    while (run.running) {
      await new Promise((next) => setTimeout(next, 2000));
      run = await call("GET", "run");
    }
    await load();
    notice(summary(run));
  } finally {
    $("open-search").disabled = false;
  }
}

$("open-search").onclick = guard(async () => {
  if (DEMO) return notice("This is a demo. Install Job Radar to search the real sites.");
  $("with-score").disabled = !state.profile.trim();
  $("with-score").checked &&= !$("with-score").disabled;
  if (!(await ask($("search-dialog")))) return;
  await call("POST", "run", {
    keywords: $("keywords").value.split("\n").map((k) => k.trim()).filter(Boolean),
    since_days: Number($("days").value),
    remote_only: $("only-remote").checked,
    score: $("with-score").checked,
  });
  await follow();
});

$("open-profile").onclick = guard(async () => {
  $("profile").value = state.profile;
  if (!(await ask($("profile-dialog")))) return;
  if (!DEMO) await call("PUT", "profile", { text: $("profile").value });
  state.profile = $("profile").value;
  notice(DEMO ? "This is a demo: the profile was not saved." : "Profile saved.");
});

for (const id of ["text", "remote", "min"]) $(id).addEventListener("input", () => { $("min-out").textContent = $("min").value; draw(); });

guard(async () => {
  $("demo").hidden = !DEMO;
  await load();
  if (DEMO) { state.profile = "Computer Science student in Brazil, looking for a software internship.\nStack: Python and SQL."; return; }
  state.profile = (await call("GET", "profile")).text;
  if ((await call("GET", "run")).running) await follow();
})();
