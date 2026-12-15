// CURO Creator Studio: the page the agent network works on.
//
// Every operation here calls CURO's own API under /api/v1/agentic, with the creator's
// CURO session. The page's own buttons and the site actions (site-actions.js) call the
// same methods, so the assistant and the manual UI share one set of rules. The API owns
// the workflow rules (stages, approvals, grounding, staleness); this file only wraps
// them. Approving and rejecting work, recording takes and reading Instagram are the
// creator's own buttons: no site action does them.

const API = "/api/v1/agentic";

export const KIND_LABELS = {
  creator_profile: "Creator profile (A1)",
  trend_report: "Trend report (A2)",
  opportunity_set: "Opportunities (A3)",
  idea: "Idea (A4)",
  script: "Script (A4)",
  storyboard: "Storyboard (A5)",
  take_review: "Take review (A6)",
  validation_report: "Validation report (A7)",
};

export const STAGE_LABELS = {
  PROFILE: "Profile",
  DISCOVERY: "Discovery",
  OPPORTUNITY_SELECTED: "Opportunity chosen",
  IDEA_APPROVED: "Idea approved",
  SCRIPT_APPROVED: "Script approved",
  STORYBOARD_APPROVED: "Storyboard approved",
  RECORDING: "Recording",
  VALIDATION: "Validation",
  READY: "Ready to post",
};

/** Read the CURO sign-in the main app keeps in this browser. */
export function readSessionToken(storage = globalThis.localStorage) {
  if (!storage) return null;
  const now = Date.now();
  try {
    const local = JSON.parse(storage.getItem("curo.session") || "null");
    if (local && local.token && local.expires > now) return local.token;
  } catch {
    // ignore a damaged entry
  }
  for (let i = 0; i < storage.length; i += 1) {
    const key = storage.key(i);
    if (!key || !key.startsWith("sb-") || !key.endsWith("-auth-token")) continue;
    try {
      const s = JSON.parse(storage.getItem(key));
      const expires = (s?.expires_at || 0) * 1000;
      if (s?.access_token && expires > now) return s.access_token;
    } catch {
      // ignore
    }
  }
  return null;
}

/**
 * A sign-in token, renewed when the one in this browser has run out. Supabase access tokens
 * last an hour and the main app renews them only while it is open, so the studio renews the
 * stored session itself with Supabase's refresh-token grant and writes it back where
 * supabase-js keeps it. The URL and public key come from auth-config.json, which
 * scripts/build-studio.mjs writes from the site's public Supabase settings.
 */
let renewing = null;
export async function freshSessionToken(storage = globalThis.localStorage, fetchFn = globalThis.fetch) {
  const token = readSessionToken(storage);
  if (token || !storage) return token;
  if (!renewing) {
    renewing = renewSession(storage, fetchFn).finally(() => { renewing = null; });
  }
  return renewing;
}

async function renewSession(storage, fetchFn) {
  let key = null;
  let session = null;
  for (let i = 0; i < storage.length; i += 1) {
    const k = storage.key(i);
    if (!k || !k.startsWith("sb-") || !k.endsWith("-auth-token")) continue;
    try {
      const s = JSON.parse(storage.getItem(k));
      if (s?.refresh_token) { key = k; session = s; break; }
    } catch {
      // ignore
    }
  }
  if (!session) return null;
  try {
    const cfgRes = await fetchFn(new URL("./auth-config.json", import.meta.url));
    if (!cfgRes.ok) return null;
    const cfg = await cfgRes.json();
    if (!cfg?.supabaseUrl || !cfg?.anonKey) return null;
    const res = await fetchFn(`${cfg.supabaseUrl.replace(/\/$/, "")}/auth/v1/token?grant_type=refresh_token`, {
      method: "POST",
      headers: { apikey: cfg.anonKey, "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: session.refresh_token }),
    });
    if (!res.ok) return null;
    const next = await res.json();
    if (!next?.access_token) return null;
    if (!next.expires_at && next.expires_in) next.expires_at = Math.floor(Date.now() / 1000) + next.expires_in;
    storage.setItem(key, JSON.stringify({ ...session, ...next }));
    return next.access_token;
  } catch {
    return null;
  }
}

/** True when a response is the hosting gateway's, sent while CURO's API is still waking. */
export async function isWakingResponse(res) {
  if (![502, 503, 504].includes(res.status)) return false;
  try {
    const body = await res.clone().json();
    return !body?.detail; // CURO's own refusals carry a detail; a gateway's page doesn't
  } catch {
    return true;
  }
}

/** An API refusal, with the server's code and message. */
export class StudioError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

/**
 * The page object: the creator's current project and every operation on it.
 * Operations return plain JSON. A refusal the creator or the agent can act on comes back
 * as {ok: false, reason, code} and changes nothing; anything else unexpected throws.
 */
export class StudioPage {
  constructor({
    fetchImpl = globalThis.fetch?.bind(globalThis),
    storage = globalThis.localStorage,
    wakeWaitMs = 90000,
    wakeStepMs = 5000,
    sleep = (ms) => new Promise((r) => setTimeout(r, ms)),
  } = {}) {
    this.fetch = fetchImpl;
    this.storage = storage;
    // CURO's API runs on a free plan that sleeps when idle and takes up to a minute to
    // wake. Reads wait for it (wakeWaitMs) instead of failing, and onWaking lets the page
    // say so meanwhile.
    this.wakeWaitMs = wakeWaitMs;
    this.wakeStepMs = wakeStepMs;
    this.sleep = sleep;
    this.onWaking = null;
    this.projectId = null;
    this.state = null;
    this.listeners = new Set();
  }

  onChange(fn) {
    this.listeners.add(fn);
  }

  _changed() {
    for (const fn of this.listeners) {
      try { fn(this.state); } catch (e) { console.error(e); }
    }
  }

  async _call(method, path, body, { form = false } = {}) {
    const token = await freshSessionToken(this.storage, this.fetch);
    if (!token) throw new StudioError(401, "signed_out", "Sign in to CURO first, then reload this page.");
    const headers = { Authorization: `Bearer ${token}` };
    let payload;
    if (form) payload = body;
    else if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      payload = JSON.stringify(body);
    }
    const res = await this._send(method, `${API}${path}`, { method, headers, body: payload });
    let data = null;
    try { data = await res.json(); } catch { data = null; }
    if (!res.ok) {
      const d = data?.detail;
      const code = typeof d === "object" && d ? d.code || "error" : "error";
      const message = typeof d === "object" && d ? d.message || JSON.stringify(d) : String(d || `HTTP ${res.status}`);
      throw new StudioError(res.status, code, message);
    }
    return data;
  }

  /**
   * Send one request. A read (GET) that finds the API still waking (no answer, or a
   * gateway error with no CURO reason) is tried again until wakeWaitMs runs out. Writes
   * are sent once, so a slow start never makes one happen twice.
   */
  async _send(method, url, init) {
    const started = Date.now();
    for (;;) {
      let res = null;
      let failure = null;
      try {
        res = await this.fetch(url, init);
      } catch (e) {
        failure = e;
      }
      const waking = failure || (res && await isWakingResponse(res));
      if (!waking) return res;
      if (method !== "GET" || Date.now() - started + this.wakeStepMs > this.wakeWaitMs) {
        if (failure) throw new StudioError(503, "api_unreachable", "CURO's server didn't answer. Wait a minute, then press Refresh.");
        return res;
      }
      try { this.onWaking?.(); } catch (e) { console.error(e); }
      await this.sleep(this.wakeStepMs);
    }
  }

  /** Run an operation; turn an API refusal (4xx, 503) into {ok: false} for the agent. */
  async _attempt(fn) {
    try {
      return await fn();
    } catch (e) {
      if (e instanceof StudioError && (e.status < 500 || e.status === 503)) {
        return { ok: false, code: e.code, reason: e.message };
      }
      throw e;
    }
  }

  _need() {
    if (!this.projectId) {
      throw new StudioError(409, "no_project", "No project is open. Ask the creator to start or open one on the page.");
    }
    return `/projects/${this.projectId}`;
  }

  // ------------------------------------------------------------- the creator's buttons
  async collectInstagram(username) {
    const handle = String(username || "").trim().replace(/^@/, "");
    return this._call("POST", "/profile/collect", { username: handle });
  }

  async jobStatus(jobId) {
    const token = await freshSessionToken(this.storage, this.fetch);
    const res = await this.fetch(`/api/v1/jobs/${jobId}`, { headers: { Authorization: `Bearer ${token}` } });
    return res.ok ? res.json() : null;
  }

  async listProjects() {
    return this._call("GET", "/projects");
  }

  async openProject(id) {
    this.projectId = id;
    return this.refresh();
  }

  async refresh() {
    this.state = await this._call("GET", this._need());
    this._changed();
    return this.state;
  }

  async approve(artifactId, selection = null, note = "", override = false) {
    this.state = await this._call("POST", `${this._need()}/artifacts/${artifactId}/approve`, {
      selection, note, override,
    });
    this._changed();
    return this.state;
  }

  async reject(artifactId, note) {
    this.state = await this._call("POST", `${this._need()}/artifacts/${artifactId}/reject`, { note });
    this._changed();
    return this.state;
  }

  async resume() {
    await this._call("POST", `${this._need()}/resume`, {});
    return this.refresh();
  }

  async addTake(wavBlob, { consentAnalysis, consentTranscription, visual }) {
    const form = new FormData();
    form.append("audio", wavBlob, "take.wav");
    form.append("consent_analysis", consentAnalysis ? "true" : "false");
    form.append("consent_transcription", consentTranscription ? "true" : "false");
    if (visual) form.append("visual", JSON.stringify(visual));
    const take = await this._call("POST", `${this._need()}/takes`, form, { form: true });
    await this.refresh();
    return take;
  }

  imageUrl(ref) {
    return `${API}${this._need()}/images/${String(ref).split("/").pop()}`;
  }

  // ------------------------------------------------------------- operations agents call
  /** The project's stage, what waits on the creator, and the latest version of each artifact. */
  async getStudioState() {
    return this._attempt(async () => {
      const s = await this.refresh();
      return { ok: true, ...s };
    });
  }

  async startProject(title) {
    return this._attempt(async () => {
      const p = await this._call("POST", "/projects", { title });
      this.projectId = p.project?.id || p.id;
      await this.refresh();
      return { ok: true, project: this.state.project };
    });
  }

  async readProfileData() {
    return this._attempt(() => this._call("GET", `${this._need()}/tools/profile_data`));
  }

  async searchTrends(queries, recentDays) {
    return this._attempt(() => this._call("POST", `${this._need()}/tools/search_trends`, {
      queries, recent_days: recentDays ?? 30,
    }));
  }

  async instagramHashtag(tag) {
    return this._attempt(() => this._call("POST", `${this._need()}/tools/instagram_hashtag`, { tag }));
  }

  async researchClaims(queries) {
    return this._attempt(() => this._call("POST", `${this._need()}/tools/research_claims`, { queries }));
  }

  async scriptTiming(segments, targetDurationS) {
    return this._attempt(() => this._call("POST", `${this._need()}/tools/script_timing`, {
      segments, target_duration_s: targetDurationS,
    }));
  }

  async sceneImage(sceneId, prompt) {
    return this._attempt(() => this._call("POST", `${this._need()}/tools/scene_image`, {
      scene_id: sceneId, prompt,
    }));
  }

  async takeMeasurements(takeId) {
    return this._attempt(() => this._call("GET", `${this._need()}/takes/${takeId}`));
  }

  async validationChecks() {
    return this._attempt(() => this._call("POST", `${this._need()}/tools/validation_checks`, {}));
  }

  /** Save a draft for the creator to review. Never approves anything. */
  async submitDraft(kind, payload) {
    return this._attempt(async () => {
      const a = await this._call("POST", `${this._need()}/artifacts/${kind}`, { payload });
      await this.refresh();
      return { ok: true, saved: { id: a.id, kind: a.kind, version: a.version, status: a.status }, payload: a.payload };
    });
  }

  /** A7 sends work back to A4, A5 or A6. The creator confirms first (irreversible). */
  checkRevision(kind) {
    if (!this.projectId || !this.state) return { ok: false, reason: "No project is open." };
    const s = this.state;
    if (s.project.status !== "active") return { ok: false, reason: `The project is ${s.project.status}.` };
    const left = s.project.max_agent_revisions - s.project.revision_count;
    if (left <= 0) return { ok: false, reason: "The agents have used all their revisions; the creator decides what happens next." };
    const affected = { script: "storyboard, takes and reviews", storyboard: "the validation", take_review: "the validation" }[kind] || "later work";
    return { ok: true, revisionsLeft: left, affected };
  }

  async requestRevision(kind, reason) {
    return this._attempt(async () => {
      const r = await this._call("POST", `${this._need()}/revisions`, { kind, reason, requested_by: "A7" });
      await this.refresh();
      return { ok: true, ...r };
    });
  }
}

/** The one page object, shared by the page's buttons, site-actions.js and site.js. */
export const App = { page: new StudioPage() };
