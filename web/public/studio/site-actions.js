// Registers the Creator Studio's operations with the agent runtime.
// agent-manifest.json loads this module through "actions.module". Only the names in
// "actions.agentTools" become model tools, called website_<name>.
//
// Each action wraps a method of the page object in studio.js, which calls CURO's API. The
// API holds every workflow rule (stages, grounding, staleness, revision limits), so no
// rule is copied here. Agents save drafts; only the creator's own buttons on the page
// approve them, so no action here approves, rejects, records or reads Instagram.
import { App } from "./studio.js";
import { PAYLOAD_SCHEMAS } from "./schemas.js";

const page = App.page;
const obj = (properties, required = []) => ({ type: "object", properties, required, additionalProperties: false });
const NONE = obj({});
const QUERIES = {
  type: "array",
  minItems: 1,
  maxItems: 4,
  items: { type: "string", minLength: 3, maxLength: 200 },
  description: "One to four short web search queries.",
};

const SUBMIT_HELP = {
  creator_profile: "Save the creator profile draft (A1). Base every pillar and signal on website_read_profile_data; cite reel shortcodes. The server adds the measured numbers itself.",
  trend_report: "Save the trend report draft (A2). Every trend cites source_id values from website_search_trends or website_instagram_hashtag results in this project.",
  opportunity_set: "Save the ranked opportunities draft (A3). Score each criterion 0-10 with a rationale and evidence ids; the server computes the weighted total and confidence.",
  idea: "Save the reel idea draft (A4) for the opportunity the creator selected.",
  script: "Save the script draft (A4): a hook segment first, body segments, a cta segment last. Mark each factual claim verified only with source ids from website_research_claims.",
  storyboard: "Save the storyboard draft (A5). Scenes must cover every segment of the approved script; each scene has fallback_text.",
  take_review: "Save the take review draft (A6) for one recorded take. Feedback describes measured delivery only: never emotions or personality.",
  validation_report: "Save the validation report draft (A7). The server adds the checks and the readiness level itself; never predict views or engagement.",
};

class SiteActions {
  static registerActions(actions) {
    for (const def of SiteActions.definitions()) actions.register(def);
  }

  static definitions() {
    const defs = [
      {
        name: "get_studio_state",
        description: "Read the open project's stage, what waits for the creator's approval, which drafts each agent may write now, the latest version of every artifact with its status, and the recorded takes. Call it first in every turn: the creator also uses the page.",
        effect: "read",
        inputSchema: NONE,
        execute: () => page.getStudioState(),
      },
      {
        name: "start_project",
        description: "Start a new reel project when the creator asks for one, and open it on the page. Use the title they give, or a short one from their request.",
        effect: "write",
        inputSchema: obj({ title: { type: "string", minLength: 1, maxLength: 120, description: "Project title." } }, ["title"]),
        execute: (a) => page.startProject(a.title),
      },
      {
        name: "read_profile_data",
        description: "Read the creator's measured public Instagram data that the page collected: handle, follower count, medians, posting rate, top hashtags and recent reels with captions and counts. Returns ok false if it was never collected; then ask the creator to use the page's Read my Instagram button.",
        effect: "read",
        inputSchema: NONE,
        execute: () => page.readProfileData(),
      },
      {
        name: "search_trends",
        description: "Search the web for current trends for this creator's niche. Saves each result as a source with a source_id you can cite. Uses the free daily search allowance, so ask well-aimed queries.",
        effect: "write",
        inputSchema: obj({
          queries: QUERIES,
          recent_days: { type: "integer", minimum: 1, maximum: 365, description: "Only results from this many recent days (default 30)." },
        }, ["queries"]),
        execute: (a) => page.searchTrends(a.queries, a.recent_days),
      },
      {
        name: "instagram_hashtag",
        description: "Read public reels on one Instagram hashtag (no #), with views and dates, saved as sources you can cite. Slow and uses the free Instagram allowance: call it at most once per request.",
        effect: "write",
        inputSchema: obj({ tag: { type: "string", minLength: 1, maxLength: 60, description: "One hashtag without #." } }, ["tag"]),
        execute: (a) => page.instagramHashtag(a.tag),
      },
      {
        name: "research_claims",
        description: "Check factual claims for a script on the web. Saves results as sources with source_id values; cite them in the script's claims.",
        effect: "write",
        inputSchema: obj({ queries: QUERIES }, ["queries"]),
        execute: (a) => page.researchClaims(a.queries),
      },
      {
        name: "script_timing",
        description: "Estimate how long each script segment takes to say, before saving a script. Changes nothing.",
        effect: "read",
        inputSchema: obj({
          segments: {
            type: "array",
            minItems: 1,
            maxItems: 20,
            items: obj({ id: { type: "string", maxLength: 24 }, text: { type: "string", minLength: 1, maxLength: 1200 } }, ["id", "text"]),
          },
          target_duration_s: { type: "integer", minimum: 5, maximum: 180 },
        }, ["segments"]),
        execute: (a) => page.scriptTiming(a.segments, a.target_duration_s),
      },
      {
        name: "scene_image",
        description: "Make a reference image for one storyboard scene, after the script is approved. Returns an image_ref to put in the scene. If it returns ok false (for example images are off on this server), keep the scene's fallback_text instead.",
        effect: "write",
        inputSchema: obj({
          scene_id: { type: "string", minLength: 1, maxLength: 24 },
          prompt: { type: "string", minLength: 1, maxLength: 1500, description: "What the frame shows. No real people's names." },
        }, ["scene_id", "prompt"]),
        execute: (a) => page.sceneImage(a.scene_id, a.prompt),
      },
      {
        name: "take_measurements",
        description: "Read what CURO measured in one recorded take: pace, pauses, pitch variation, volume, script match and, if the camera was on, framing, gaze and light. Take ids come from website_get_studio_state.",
        effect: "read",
        inputSchema: obj({ take_id: { type: "string", minLength: 1, maxLength: 64 } }, ["take_id"]),
        execute: (a) => page.takeMeasurements(a.take_id),
      },
      {
        name: "validation_checks",
        description: "Run CURO's readiness checks on the approved script, storyboard and chosen take. Changes nothing.",
        effect: "read",
        inputSchema: NONE,
        execute: () => page.validationChecks(),
      },
      {
        name: "request_revision",
        description: "Send approved work back for changes when the validation checks show a real problem: idea or script (A4), storyboard (A5) or take review (A6). Later work built on it goes out of date. The browser asks the creator to confirm first.",
        effect: "irreversible",
        inputSchema: obj({
          kind: { type: "string", enum: ["idea", "script", "storyboard", "take_review"] },
          reason: { type: "string", minLength: 1, maxLength: 400, description: "What must change and which check showed it." },
        }, ["kind", "reason"]),
        execute: (a) => page.requestRevision(a.kind, a.reason),
      },
    ];
    for (const [kind, schema] of Object.entries(PAYLOAD_SCHEMAS)) {
      defs.push({
        name: `submit_${kind}`,
        description: `${SUBMIT_HELP[kind]} Saves a draft only: the creator approves it on the page. Returns ok false with the server's reason when it refuses; fix that and try once more.`,
        effect: "write",
        inputSchema: schema,
        execute: (payload) => page.submitDraft(kind, payload),
      });
    }
    return defs;
  }
}

// The runtime calls the module's registerActions export.
export const registerActions = SiteActions.registerActions;
export const definitions = SiteActions.definitions;
