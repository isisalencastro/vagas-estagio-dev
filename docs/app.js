"use strict";

const STATUSES = [
  ["new", "New"], ["saved", "Saved"], ["applied", "Applied"], ["interview", "Interview"],
  ["offer", "Offer"], ["rejected", "Rejected"], ["dismissed", "Dismissed"],
];
const DEMO = document.documentElement.hasAttribute("data-demo");
const $ = (id) => document.getElementById(id);
const state = { jobs: [], view: "all", open: null, profile: "", sort: "score", down: true, backend: { n8n: DEMO, last_delivery: null } };
const SOURCES = { linkedin: "LinkedIn", gupy: "Gupy", indeed: "Indeed" };
const COLUMNS = [
  ["title", "Title"], ["score", "Score"], ["status", "Status"], ["company", "Company"], ["location", "Location"],
  ["remote", "Remote"], ["source", "Source"], ["date", "Posted"], ["reason", "Why it fits"],
];

/* The nodes of n8n/workflow-vagas-estagio.json, by step. A test keeps the names equal. */
const WORKFLOW = [
  { step: "Start", nodes: [
    { node: "Agendamento (2x ao dia)", does: "Weekdays at 08:17 and 18:17" },
    { node: "Webhook", does: "The Run workflow button" },
  ] },
  { step: "Search", nodes: [
    { node: "Configuração", does: "Your profile and the cut score" },
    { node: "Montar busca", does: "Terms, period and sources" },
    { node: "Buscar vagas (bridge)", does: "LinkedIn, Gupy and Indeed, read by a Python service" },
  ] },
  { step: "Drop repeats", nodes: [
    { node: "Separar vagas", does: "One item per posting" },
    { node: "Notion: já existe?", does: "Looks for the link in Notion" },
    { node: "Manter só as novas", does: "Only new postings go on" },
  ] },
  { step: "Score", nodes: [
    { node: "Claude: compatibilidade", does: "Compares each posting with the profile" },
    { node: "Ler score", does: "Reads the score and the reason" },
  ] },
  { step: "Save", nodes: [
    { node: "Salvar no painel", does: "Sends every scored posting to this table" },
    { node: "Corte de compatibilidade", does: "Keeps 70 or more for Notion" },
    { node: "Notion: criar vaga", does: "Creates the page in Notion" },
    { node: "Resumo", does: "Answers whoever started it" },
  ] },
];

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

const date = (iso) => (iso ? new Date(`${iso.slice(0, 10)}T12:00`).toLocaleDateString("en", { day: "numeric", month: "short", year: "numeric" }) : "");
const statusName = (id) => STATUSES.find(([key]) => key === id)[1];
const sourceName = (id) => SOURCES[id] ?? id;
const inView = (job, view) => view === "all" || job.status === view;
const VALUE = {
  score: (job) => job.score,
  status: (job) => STATUSES.findIndex(([id]) => id === job.status),
  remote: (job) => Number(job.remote),
  date: (job) => job.posted_at || null,
};

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `#i-${name}`);
  svg.setAttribute("aria-hidden", "true");
  svg.append(use);
  return svg;
}

function visible() {
  const text = $("text").value.trim().toLowerCase();
  const min = Number($("min").value);
  const value = VALUE[state.sort] ?? ((job) => job[state.sort]?.toLowerCase() || null);
  return state.jobs.filter((job) =>
    inView(job, state.view)
    && (!text || `${job.title} ${job.company}`.toLowerCase().includes(text))
    && (!$("source").value || job.source === $("source").value)
    && (!$("remote").checked || job.remote)
    && (min === 0 || (job.score ?? -1) >= min))
    .sort((a, b) => {
      const [x, y] = [value(a), value(b)];
      if (x === null || y === null) return (x === null) - (y === null); // empty cells always last
      const order = typeof x === "string" ? x.localeCompare(y, "pt") : x - y;
      return state.down ? -order : order;
    });
}

function show(view) {
  state.view = view;
  state.open = null;
  draw();
  $("view-title").focus();
}

function drawViews() {
  const item = (id, name, mark, count) => {
    const button = el("button", { type: "button", className: "item", onclick: () => show(id) }, mark, name,
      count === null ? null : el("span", { className: "count" }, String(count)));
    if (id === state.view) button.setAttribute("aria-current", "page");
    return button;
  };
  const count = (view) => state.jobs.filter((job) => inView(job, view)).length;
  $("views").replaceChildren(
    item("all", "All postings", icon("table"), count("all")),
    ...STATUSES.map(([id, name]) => item(id, name, el("i", { className: `dot ${id}` }), count(id))),
    item("flow", "n8n workflow", icon("flow"), null),
  );
  $("views").querySelector("[aria-current]").scrollIntoView({ block: "nearest", inline: "nearest" });
}

function drawBackend() {
  const { n8n, last_delivery: last } = state.backend;
  const when = last && new Date(last).toLocaleString("en", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });
  const text = DEMO ? "Demo with invented postings. The real ones are found and scored by the workflow."
    : when ? `Last delivery ${when}`
    : n8n ? "Connected. Nothing delivered yet." : "Not connected. Searches use the built-in Python engine.";
  $("backend").replaceChildren(
    el("b", { className: "n8n" }, "n8n"), el("strong", {}, "Back-end"),
    el("span", { className: "what" }, text), el("span", { className: "more" }, "See workflow"));
  $("backend").classList.toggle("off", !n8n && !last);
  $("backend").hidden = state.view === "flow";
  $("run-label").textContent = n8n ? "Run workflow" : "Search now";
}

function statusPicker(job, where) {
  const select = el("select", { id: `${where}-${job.id}`, className: `tag ${job.status}` },
    ...STATUSES.map(([id, name]) => el("option", { value: id, selected: id === job.status }, name)));
  select.setAttribute("aria-label", `Status of ${job.title}`);
  select.onchange = guard(async () => {
    try {
      await mark(job, select.value);
      document.getElementById(select.id)?.focus();
    } finally {
      select.value = job.status;
    }
  });
  return select;
}

function scoreCell(job) {
  if (job.score === null) return el("span", { className: "none", title: "Not scored yet" }, "Not scored");
  const fill = el("i");
  fill.style.width = `${job.score}%`;
  return el("span", { className: "points" }, el("b", {}, String(job.score)), el("span", { className: "bar" }, fill));
}

function remoteCell(job) {
  const box = el("span", { className: job.remote ? "box on" : "box" });
  box.setAttribute("role", "img");
  box.setAttribute("aria-label", job.remote ? "Remote" : "Not remote");
  return box;
}

const sourceTag = (job) => el("span", { className: `tag ${job.source}` }, sourceName(job.source));

function drawTable(jobs) {
  $("head").replaceChildren(...COLUMNS.map(([id, name]) => {
    const sorted = id === state.sort;
    const button = el("button", { type: "button", id: `sort-${id}`, onclick: () => {
      state.down = sorted ? !state.down : ["score", "date", "remote"].includes(id);
      state.sort = id;
      draw();
      $(`sort-${id}`).focus();
    } }, icon(id), name, sorted ? el("span", { className: "arrow" }, state.down ? "↓" : "↑") : null);
    const cell = el("th", { className: id, scope: "col" }, button);
    if (sorted) cell.setAttribute("aria-sort", state.down ? "descending" : "ascending");
    return cell;
  }));
  $("rows").replaceChildren(...jobs.map((job) => {
    const cells = {
      title: el("button", { type: "button", id: `open-${job.id}`, onclick: () => open(job.id) }, job.title),
      score: scoreCell(job), status: statusPicker(job, "row"), company: job.company, location: job.location,
      remote: remoteCell(job), source: sourceTag(job), date: date(job.posted_at), reason: job.reason || "",
    };
    const row = el("tr", { className: job.id === state.open ? "on" : "" },
      ...COLUMNS.map(([id]) => el("td", { className: id }, cells[id])));
    row.onclick = (event) => { if (!event.target.closest("button, select")) open(job.id); };
    return row;
  }));
  $("empty").hidden = jobs.length > 0;
  $("empty").textContent = state.jobs.length === 0
    ? "Nothing here yet. Run a search to fill the table."
    : state.jobs.some((job) => inView(job, state.view)) ? "No posting matches these filters." : "No postings with this status.";
  const scores = jobs.map((job) => job.score).filter((score) => score !== null);
  $("totals").textContent = [
    `${jobs.length} ${jobs.length === 1 ? "posting" : "postings"}`,
    scores.length ? `Average score ${Math.round(scores.reduce((a, b) => a + b) / scores.length)}` : "",
  ].filter(Boolean).join("  ·  ");
}

function drawDetail(job) {
  $("detail").hidden = !job;
  if (!job) return $("detail").replaceChildren();
  const property = (id, name, value) => el("div", {}, el("dt", {}, icon(id), name), el("dd", {}, value || "Not informed"));
  const shut = el("button", { type: "button", className: "close", onclick: close }, icon("close"));
  shut.setAttribute("aria-label", "Close the posting");
  const safe = /^https?:\/\//i.test(job.url);
  $("detail").replaceChildren(
    el("div", { className: "bar-top" }, shut,
      safe ? el("a", { className: "primary", href: job.url, target: "_blank", rel: "noopener noreferrer" }, "Open the posting") : null),
    el("h2", {}, job.title),
    el("dl", {},
      property("score", "Score", scoreCell(job)), property("status", "Status", statusPicker(job, "detail")),
      property("company", "Company", job.company), property("location", "Location", job.location),
      property("remote", "Remote", remoteCell(job)), property("source", "Source", sourceTag(job)),
      property("date", "Posted", date(job.posted_at))),
    el("div", { className: "why" }, el("h3", {}, "Why it fits, or not"), el("p", {}, job.reason || "Not scored yet.")),
    el("h3", {}, "Description"),
    el("p", { className: "description" }, job.description || "The source did not provide a description."),
  );
}

function drawFlow() {
  const connect = state.backend.n8n ? "" : " To connect it, set N8N_WEBHOOK_URL as the README explains.";
  $("flow-view").replaceChildren(
    el("ol", { className: "canvas" }, ...WORKFLOW.map(({ step, nodes }) => el("li", {},
      el("h3", {}, step),
      el("ul", {}, ...nodes.map(({ node, does }) => el("li", {}, el("strong", {}, node), el("span", {}, does))))))),
    el("p", { className: "hint" }, `These are the nodes of the workflow that comes with the project, with their names in n8n.${connect}`),
  );
}

function draw() {
  const flow = state.view === "flow";
  const jobs = flow ? [] : visible();
  if (!jobs.some((job) => job.id === state.open)) state.open = null;
  $("view-title").textContent = flow ? "n8n workflow" : state.view === "all" ? "All postings" : statusName(state.view);
  $("view-about").textContent = flow
    ? "The back-end: n8n finds the postings, asks Claude for a score and fills the table."
    : "Software internships, scored against your profile.";
  $("table-view").hidden = flow;
  $("flow-view").hidden = !flow;
  document.body.classList.toggle("reading", state.open !== null);
  drawViews();
  drawBackend();
  if (flow) drawFlow();
  else drawTable(jobs);
  drawDetail(jobs.find((job) => job.id === state.open));
}

function open(id) {
  state.open = id;
  draw();
  $("detail").scrollTop = 0;
  $("detail").focus({ preventScroll: true });
}

function close() {
  const id = state.open;
  state.open = null;
  draw();
  document.getElementById(`open-${id}`)?.focus();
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
  if (!DEMO) state.backend = await call("GET", "backend");
  const chosen = $("source").value;
  const sources = [...new Set(state.jobs.map((job) => job.source))].sort();
  $("source").replaceChildren(el("option", { value: "" }, "Any source"),
    ...sources.map((id) => el("option", { value: id, selected: id === chosen }, sourceName(id))));
  draw();
}

function summary({ report, error }) {
  if (error || !report) return error;
  const lines = [[[report.found, "found"], [report.unique, "unique"], [report.new, "new"], [report.scored, "scored"]]
    .filter(([number]) => number !== null).map(([number, name]) => `${number} ${name}`).join(", ")];
  if (report.scoring_error) lines.push(`Could not score: ${report.scoring_error}`);
  return [...lines, ...report.warnings].join("\n");
}

async function follow() {
  $("open-search").disabled = true;
  notice(state.backend.n8n ? "The n8n workflow is running. This can take a few minutes." : "Searching. This can take a few minutes.");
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
  if (DEMO) return notice("This is a demo: there is no n8n behind it. Install Job Radar to run the workflow.");
  const { n8n } = state.backend;
  $("search-title").textContent = n8n ? "Run the n8n workflow" : "New search";
  $("search-about").textContent = n8n
    ? "n8n searches, scores the new postings with Claude (uses the API credits of the key saved in n8n) and fills the table."
    : "n8n is not connected, so this uses the built-in Python engine.";
  $("score-option").hidden = n8n;
  $("with-score").disabled = n8n || !state.profile.trim();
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
  if (state.backend.n8n && !DEMO) return notice("n8n does the scoring, so your profile is in the workflow: node Configuração, field perfil_system.");
  $("profile").value = state.profile;
  if (!(await ask($("profile-dialog")))) return;
  if (!DEMO) await call("PUT", "profile", { text: $("profile").value });
  state.profile = $("profile").value;
  notice(DEMO ? "This is a demo: the profile was not saved." : "Profile saved.");
});

for (const id of ["text", "remote", "min", "source"]) $(id).addEventListener("input", draw);
$("backend").onclick = () => show("flow");
addEventListener("keydown", (event) => {
  if (event.key === "Escape" && state.open !== null && !document.querySelector("dialog[open]")) close();
});

guard(async () => {
  await load();
  if (DEMO) { state.profile = "Computer Science student in Brazil, looking for a software internship.\nStack: Python and SQL."; return; }
  state.profile = (await call("GET", "profile")).text;
  if ((await call("GET", "run")).running) await follow();
})();
