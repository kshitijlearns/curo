# CURO Creator Studio on the Agentic Web

The Creator Studio is CURO's entry to the Cognizant Open Agentic Web Challenge (deadline
11 Jan 2027, 16:00 UTC). It is an eight-agent Neuro SAN network that a creator talks to on
`/studio`, built on the `agentify-website` reference skill and the Worldwide Agentic Web MVP
Spec Profile 0.3. Everything below runs on free plans: nothing here needs a payment card.

## What the creator sees

`/studio` signs in with the same CURO session as the rest of the app. The creator reads their
Instagram (through Apify), starts a project and talks to CURO. The agents draft each step; the
creator approves or asks for changes with buttons on the page. Agents can't approve anything,
and the API refuses a stage jump that skips the creator.

```
PROFILE → DISCOVERY → OPPORTUNITY_SELECTED → IDEA_APPROVED → SCRIPT_APPROVED
        → STORYBOARD_APPROVED → RECORDING → VALIDATION → READY
```

| Agent | Role | Its tools (site actions unless marked) |
|---|---|---|
| A0 `curo_studio` | Front agent: talks to the creator, routes work | `get_studio_state`, `start_project`, the seven specialists |
| A1 `creator_intelligence` | Creator profile from their real reels | `read_profile_data`, `submit_creator_profile` |
| A2 `trend_scout` | Trend report from web search and Instagram hashtags | `search_trends`, `instagram_hashtag`, `submit_trend_report` |
| A3 `opportunity_strategist` | Ranked opportunities | MCP `score_opportunity`, `submit_opportunity_set` |
| A4 `creative_writer` | Idea, then a timed script with sourced claims | `research_claims`, `script_timing`, `submit_idea`, `submit_script` |
| A5 `storyboard_artist` | Scene-by-scene storyboard | `scene_image` (off on the free plan), `submit_storyboard` |
| A6 `performance_coach` | Reviews recorded takes from measured numbers | `take_measurements`, `submit_take_review` |
| A7 `validation_agent` | Final checks; can send a step back | `validation_checks`, `submit_validation_report`, `request_revision` (asks the creator first) |

Every agent is told to treat tool results as data, never to invent numbers or sources, never to
infer emotion and never to predict views, likes or virality. The API enforces the same rules:
a claim must cite a source this project's tools returned, a script's timings come from code,
and a take review can only use the take's measured numbers.

## Where things live

| Piece | Path |
|---|---|
| Network source (HOCON, `__SITE_ORIGIN__` placeholder) | `web/studio-src/creator_studio.hocon` |
| Manifest source | `web/studio-src/agent-manifest.json` |
| Build (fills the origin, runs the skill's validator) | `web/scripts/build-studio.mjs` (runs before `next dev` and `next build`) |
| Studio page, site actions, recorder | `web/public/studio/` |
| Vendored reference skill (Apache 2.0, commit `8ed7a3d`) | `web/vendor/agentify-website/` |
| Studio API | `api/curo/routes/agentic.py`, `api/curo/agentic/` |
| Site-paid model router (OpenAI-compatible) | `api/curo/routes/llm_proxy.py` → `/api/v1/llm` |
| MCP server (JSON-RPC over HTTP) | `api/curo/routes/mcp.py` → `/api/mcp` |
| Database | `db/migrations/0019_agentic.sql` |

Public artifacts served by the web app (CORS `*`): `/studio/agent-manifest.json`,
`/studio/creator_studio.network.json`, `/studio/links.json`, `/studio/agent-mcp.json` and
`/studio/.well-known/*`.

## The free stack

| Need | Service | Free allowance | Card? |
|---|---|---|---|
| Web app and studio page | Vercel Hobby | 100 GB transfer, 1M function calls a month; personal, non-commercial use | No |
| API | Render free web service (`render.yaml`) | 750 hours a month; sleeps after 15 idle minutes and takes about a minute to wake | No (Render may ask for a $1 check that it reverses; keep every service on `plan: free`) |
| Database, sign-in, file storage | Supabase free | 500 MB Postgres, 1 GB storage, 50,000 users; pauses after a week with no activity | No |
| Counters and rate limits | Upstash Redis free | 500K commands and 256 MB a month | No |
| Agent model | Gemini API free tier (`gemini-3.5-flash-lite`, with `gemini-3.8-flash` as the backup) | Google's free-tier rate limits | No |
| Instagram data | Apify free | $5 of usage a month | No |
| Web search for trends and fact checks | Tavily free | 1,000 searches a month | No |

What can't be free, and what the free plans cost in other ways:

- **Scene images are off.** Google's image models have no free tier. A5 still writes every
  scene as text, and the page says why there's no picture. Set `AGENTIC_IMAGE_MODEL` only if
  you choose to pay.
- **Google may use free-tier prompts to improve its products.** The studio page says so before
  the creator starts, and the recording consent says so before a take's audio is sent.
- **Daily caps keep the plans inside their allowances**: 900 model calls a day for everyone
  (`LLM_PROXY_DAILY_REQUESTS`), 120 an hour per visitor, 15 Apify runs a day and 30 searches
  a day. When a cap is reached, the creator sees a plain message and can try again later or
  add their own model key in the assistant's AI model settings.
- **The API sleeps when idle** on Render's free plan, so the first request after a quiet spell
  takes about a minute. Jobs run in a thread inside the API (`QUEUE_MODE=thread`) because a
  separate worker service isn't free.

## Setting it up

Do these in your own accounts. Never paste a key into chat or commit one.

1. **Supabase**: create a project. Copy the project URL, the **secret key** (`sb_secret_…`;
   the legacy `service_role` key also works), the **publishable key** for the web app, and
   the **Session pooler** connection string with your database password filled in (Render
   can't reach the direct IPv6 one). No JWT secret is needed: sign-ins are checked against
   the project's public keys. Set `SUPABASE_JWT_SECRET` only if your project still signs
   with the legacy secret.
2. **Upstash**: create a Redis database and copy its `rediss://` URL.
3. **Google AI Studio**: create a Gemini API key on the free tier.
4. **Apify**: copy your API token from Settings → Integrations.
5. **Tavily**: copy your API key.
6. **Render**: New → Blueprint → this repo. It reads `render.yaml`; fill in the values it asks
   for: `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `REDIS_URL`, `GEMINI_API_KEY`, `APIFY_TOKEN`, `TAVILY_API_KEY`. The first start runs the database
   migrations.
7. **Vercel**: on the existing project set `API_ORIGIN` to the Render address,
   `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY` (the publishable key). `CURO_SITE_ORIGIN` is
   optional: by default the build uses the branch address on a preview and the production
   domain in production. Tick Preview as well as Production for each variable. Redeploy.
8. Open `https://<your-site>/studio`, sign in, and read your Instagram.

## Running it locally

```
./dev.ps1 local            # or: docker compose up, as before
cd web && npm run dev      # builds the studio network first, then serves /studio
```

Set `GEMINI_API_KEY` in `.env` to talk to the agents; without it the model router answers
"CURO's free AI isn't set up yet" in plain text, as the spec expects.

## Tests

```
cd api && pytest tests/test_agentic.py tests/test_contracts.py tests/test_supabase_storage.py tests/test_auth_jwks.py
cd web && npm run test:studio   # validator in strict mode, then 12 runtime tests
```

The web tests load the real browser runtime from the skill and drive the front agent with a
scripted model: the network validates, all 19 actions register against the runtime's schema
rules, each agent's prompt and tools fit one model call, a draft that breaks its schema is
refused before it reaches the API, and a revision asks the creator first.

## Not verified yet

- No call has reached Gemini, Apify or Tavily from this code: no keys were available while
  building it. The Apify parsers follow the actors' published schemas and sample output.
- Gemini's OpenAI-compatible endpoint with streaming and tool calls together is untested.
- The studio page hasn't been opened in a real browser, and nothing has been deployed.
- The submission's spec conformance checklist (§6) hasn't been run against a live deployment.
