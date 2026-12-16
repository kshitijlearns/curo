// The Creator Studio page's own controls: reading Instagram, projects, approving or
// sending back each agent's draft, and recording takes. These are the creator's buttons.
// The assistant (site.js) proposes drafts; only these buttons approve them.
import { App, KIND_LABELS, STAGE_LABELS, freshSessionToken } from "./studio.js";
import { TakeRecorder } from "./recorder.js";

const $ = (sel) => document.querySelector(sel);
const page = App.page;

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v !== false && v !== null && v !== undefined) node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

function say(msg, where = "#studio-status") {
  const n = $(where);
  if (n) n.textContent = msg;
}

async function guarded(fn, where) {
  try {
    await fn();
  } catch (e) {
    say(e.message || String(e), where);
    console.error(e);
  }
}

// ------------------------------------------------------------------ readable drafts
const list = (items, fmt) => el("ul", {}, (items || []).map((x) => el("li", {}, fmt(x))));

const VIEWS = {
  creator_profile: (p) => [
    el("p", {}, el("strong", {}, "Niche: "), p.niche, p.sub_niches?.length ? ` (${p.sub_niches.join(", ")})` : ""),
    el("p", {}, el("strong", {}, "Pillars")),
    list(p.pillars, (x) => `${x.name}: ${x.description}`),
    p.audience_signals?.length ? el("p", {}, el("strong", {}, "Audience")) : null,
    list(p.audience_signals, (x) => `${x.signal} (${x.basis})`),
    p.voice ? el("p", {}, el("strong", {}, "Voice: "), p.voice) : null,
    p.measured ? el("p", { class: "muted" }, `Measured from ${p.measured.reels_analysed} public reels.`) : null,
    p.limitations?.length ? el("p", { class: "muted" }, `Limits: ${p.limitations.join(" ")}`) : null,
    el("p", { class: "muted" }, `Confidence: ${p.confidence}`),
  ],
  trend_report: (p) => [
    list(p.trends, (t) => [el("strong", {}, t.title), ` (${t.confidence}): ${t.summary} `, el("em", {}, t.relevance)]),
    p.observed?.urls?.length ? el("p", { class: "muted" }, `Sources: ${p.observed.urls.length}, retrieved ${p.observed.retrieved_at?.slice(0, 10) || ""}`) : null,
  ],
  opportunity_set: (p) => [
    el("ol", {}, (p.opportunities || []).map((o) => el("li", {},
      el("label", {},
        el("input", { type: "radio", name: "opportunity", value: o.id }),
        " ", el("strong", {}, o.title), o.score ? ` · ${o.score.weighted_total}/100, ${o.score.confidence} confidence` : ""),
      el("div", {}, o.angle),
      o.risks?.length ? el("div", { class: "muted" }, `Risks: ${o.risks.join("; ")}`) : null,
    ))),
  ],
  idea: (p) => [
    el("p", {}, el("strong", {}, p.title), ` · ${p.format}`),
    el("p", {}, p.premise),
    el("p", {}, el("strong", {}, "Hooks")),
    list(p.hook_options, (h) => h),
    el("p", { class: "muted" }, p.why_it_fits),
  ],
  script: (p) => [
    el("p", {}, el("strong", {}, p.title), ` · target ${p.target_duration_s}s`, p.timing ? ` · estimated ${Math.round(p.timing.total_seconds)}s` : ""),
    list(p.segments, (s) => [el("strong", {}, `${s.section.toUpperCase()} `), s.text, s.delivery_notes ? el("em", {}, ` (${s.delivery_notes})`) : ""]),
    p.claims?.length ? el("p", {}, el("strong", {}, "Claims")) : null,
    list(p.claims, (c) => `${c.text} [${c.status}]`),
    p.change_note ? el("p", { class: "muted" }, `Changed: ${p.change_note}`) : null,
  ],
  storyboard: (p) => [
    el("ol", {}, (p.scenes || []).map((s) => el("li", {},
      el("strong", {}, `${s.shot}: `), s.visual,
      s.on_screen_text ? el("div", {}, `On screen: “${s.on_screen_text}”`) : null,
      s.image_ref ? el("img", { src: page.imageUrl(s.image_ref), alt: s.fallback_text, class: "scene-image" }) : el("div", { class: "muted" }, s.fallback_text),
    ))),
  ],
  take_review: (p) => [
    el("p", {}, p.summary),
    list(p.feedback, (f) => [el("strong", {}, `${f.area}: `), `${f.observation} → ${f.suggestion}`]),
  ],
  validation_report: (p) => [
    el("p", {}, p.summary),
    p.readiness ? el("p", {}, el("strong", {}, "Readiness: "), p.readiness, el("span", { class: "muted" }, ` (${p.readiness_basis || ""})`)) : null,
    list(p.checks, (c) => `${{ pass: "✓", fail: "✗", warn: "!" }[c.result] || "·"} ${c.id}: ${c.detail || ""}`),
    p.routes?.length ? list(p.routes, (r) => `Send back to ${r.to}: ${r.reason}`) : null,
  ],
};

function artifactCard(kind, entry, state) {
  const a = entry.latest;
  const card = el("article", { class: "artifact", "data-kind": kind });
  card.append(el("h3", {}, KIND_LABELS[kind]));
  if (!a) {
    card.append(el("p", { class: "muted" }, "Nothing yet."));
    return card;
  }
  card.append(el("p", { class: `badge badge-${a.status}` }, `Version ${a.version} · ${a.status}${a.status === "approved" ? " by you" : ""}`));
  if (a.stale_reason) card.append(el("p", { class: "muted" }, `Out of date: ${a.stale_reason}`));
  try {
    card.append(...(VIEWS[kind]?.(a.payload) || [el("pre", {}, JSON.stringify(a.payload, null, 2))]).filter(Boolean));
  } catch {
    card.append(el("pre", {}, JSON.stringify(a.payload, null, 2)));
  }
  const waiting = state.awaiting_creator_approval.includes(kind) && a.status === "draft";
  if (waiting) {
    const note = el("input", { type: "text", placeholder: "What should change? (for “Ask for changes”)", "aria-label": "What should change" });
    const approve = el("button", {
      class: "primary",
      onclick: () => guarded(async () => {
        let selection = null;
        if (kind === "opportunity_set") {
          const picked = card.querySelector('input[name="opportunity"]:checked');
          if (!picked) throw new Error("Choose one opportunity first.");
          selection = { opportunity_id: picked.value };
        }
        if (kind === "take_review") selection = { take_id: a.payload.take_id };
        await page.approve(a.id, selection);
        say(`Approved: ${KIND_LABELS[kind]}. Ask the assistant for the next step.`);
      }),
    }, kind === "opportunity_set" ? "Approve the one I chose" : "Approve");
    const reject = el("button", {
      onclick: () => guarded(async () => {
        await page.reject(a.id, note.value.trim() || "The creator asked for changes.");
        say(`Sent back: ${KIND_LABELS[kind]}. Tell the assistant what to change.`);
      }),
    }, "Ask for changes");
    card.append(el("div", { class: "actions" }, approve, reject, note));
  }
  return card;
}

function render(state) {
  const project = state.project;
  $("#project-title").textContent = project.title;
  const stages = $("#stages");
  stages.replaceChildren(...state.stages.map((s) => {
    const idx = state.stages.indexOf(project.stage);
    const mine = state.stages.indexOf(s);
    return el("li", { class: mine < idx ? "done" : mine === idx ? "current" : "" , "aria-current": mine === idx ? "step" : null }, STAGE_LABELS[s] || s);
  }));
  const status = project.status === "active" ? "" : ` · ${project.status}${project.blocked_reason ? `: ${project.blocked_reason}` : ""}`;
  $("#project-meta").textContent = `Stage: ${STAGE_LABELS[project.stage]}${status} · agent revisions ${project.revision_count}/${project.max_agent_revisions}`;
  $("#resume").hidden = project.status !== "blocked";
  const waiting = state.awaiting_creator_approval;
  $("#waiting").textContent = waiting.length
    ? `Waiting for you: ${waiting.map((k) => KIND_LABELS[k]).join(", ")}.`
    : "Nothing waits for your approval right now.";
  $("#artifacts").replaceChildren(...Object.entries(state.artifacts).map(([k, v]) => artifactCard(k, v, state)));
  const script = state.artifacts.script?.approved_version ? state.artifacts.script.latest : null;
  $("#record").hidden = !script || !["STORYBOARD_APPROVED", "RECORDING", "VALIDATION"].includes(project.stage);
  if (script && script.payload?.segments) {
    $("#teleprompter").replaceChildren(...script.payload.segments.map((s) => el("p", {}, s.text)));
  }
  $("#takes").replaceChildren(...state.takes.map((t) => el("li", {}, `Take ${t.take_no}: ${t.duration_s ? `${t.duration_s.toFixed(1)}s` : ""} · ${t.status}`)));
}

// ------------------------------------------------------------------ setup
async function loadProjects() {
  page.onWaking = () => say("Waking up CURO's server. This can take up to a minute after a quiet spell.");
  let projects;
  try {
    projects = await page.listProjects();
  } finally {
    page.onWaking = null;
  }
  say("");
  const select = $("#project-select");
  select.replaceChildren(el("option", { value: "" }, projects.length ? "Open a project…" : "No projects yet"),
    ...projects.map((p) => el("option", { value: p.id }, `${p.title} · ${STAGE_LABELS[p.stage] || p.stage}`)));
  if (!page.projectId && projects.length) {
    select.value = projects[0].id;
    await page.openProject(projects[0].id);
  }
}

async function collect(e) {
  e.preventDefault();
  const handle = $("#ig-handle").value;
  say("Reading your public Instagram profile and latest reels. This takes a minute or two.", "#collect-status");
  const job = await page.collectInstagram(handle);
  for (let i = 0; i < 90; i += 1) {
    await new Promise((r) => setTimeout(r, 4000));
    const j = await page.jobStatus(job.job_id);
    if (j?.status === "succeeded") {
      say("Done. Start a project, then ask the assistant to build your creator profile.", "#collect-status");
      return;
    }
    if (j?.status === "failed") {
      say(`That didn't work: ${j.error || "the Instagram read failed"}.`, "#collect-status");
      return;
    }
  }
  say("Still working. Check back in a few minutes.", "#collect-status");
}

let recorder = null;
async function toggleRecording() {
  const btn = $("#record-btn");
  if (!recorder) {
    if (!$("#consent-analysis").checked) {
      say("Tick the box to let CURO measure this take first.", "#record-status");
      return;
    }
    recorder = new TakeRecorder({ camera: $("#use-camera").checked, videoEl: $("#preview") });
    await recorder.start();
    btn.textContent = "Stop and analyse";
    say("Recording… read the script above at your own pace.", "#record-status");
    return;
  }
  btn.disabled = true;
  const r = await recorder.stop();
  recorder = null;
  btn.textContent = "Record a take";
  say(`Analysing a ${r.seconds.toFixed(1)}s take…`, "#record-status");
  try {
    const take = await page.addTake(r.wav, {
      consentAnalysis: true,
      consentTranscription: $("#consent-transcription").checked,
      visual: r.visual,
    });
    say(`Take ${take.take_no} saved. ${r.notes.join(" ")} Ask the assistant to review it.`, "#record-status");
  } finally {
    btn.disabled = false;
  }
}

export async function init() {
  page.onChange(render);
  if (!(await freshSessionToken())) {
    $("#signed-out").hidden = false;
    say("Sign in to CURO to use the studio.");
    return;
  }
  $("#studio").hidden = false;
  $("#collect-form").addEventListener("submit", (e) => guarded(() => collect(e), "#collect-status"));
  $("#project-select").addEventListener("change", (e) => guarded(async () => {
    if (e.target.value) await page.openProject(e.target.value);
  }));
  $("#new-project").addEventListener("submit", (e) => guarded(async () => {
    e.preventDefault();
    const title = $("#new-title").value.trim() || "New reel";
    const r = await page.startProject(title);
    if (r.ok === false) throw new Error(r.reason);
    await loadProjects();
    $("#project-select").value = page.projectId;
  }));
  $("#refresh").addEventListener("click", () => guarded(() => page.refresh()));
  $("#resume").addEventListener("click", () => guarded(() => page.resume()));
  $("#record-btn").addEventListener("click", () => guarded(toggleRecording, "#record-status"));
  await guarded(loadProjects);
}

if (typeof window !== "undefined" && typeof document !== "undefined" && document.readyState) {
  init();
}
