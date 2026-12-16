/**
 * The web app calls only /api/v1/*. In development (and on any single host) Next proxies that
 * to CURO's FastAPI backend at API_ORIGIN. On Vercel later, the API runs as its own service on
 * the same domain under /api (docs/DEPLOY_VERCEL.md); this rewrite is then unused.
 */
const API_ORIGIN = process.env.API_ORIGIN || 'http://127.0.0.1:8000';

// Demo mode (D211): deployed on Vercel with no backend to call, play back the recorded demo.
// Set API_ORIGIN (or NEXT_PUBLIC_DEMO_MODE=false) once the API is hosted.
const DEMO_MODE =
  process.env.NEXT_PUBLIC_DEMO_MODE ??
  ((process.env.VERCEL && !process.env.API_ORIGIN) || process.env.npm_lifecycle_event === 'dev:demo'
    ? 'true'
    : 'false');

const DIST = process.env.npm_lifecycle_event === 'dev:demo' ? '.next-demo' : '.next';

/** @type {import('next').NextConfig} */
const nextConfig = {
  distDir: DIST,
  reactStrictMode: true,
  env: { NEXT_PUBLIC_DEMO_MODE: DEMO_MODE },
  async rewrites() {
    return [
      { source: '/api/v1/:path*', destination: `${API_ORIGIN}/v1/:path*` },
      // The Creator Studio's MCP tools (spec MCP baseline), on the site's own origin.
      { source: '/api/mcp', destination: `${API_ORIGIN}/mcp` },
    ];
  },
  async redirects() {
    // The studio is a static agentic page in public/studio/ (served as files, so its
    // relative links need the real file path).
    return [{ source: '/studio', destination: '/studio/index.html', permanent: false }];
  },
  async headers() {
    // Other agentic sites and runtimes read the studio's public agent files (spec: public
    // GET with CORS). They hold no secrets and no creator data.
    const cors = [
      { key: 'Access-Control-Allow-Origin', value: '*' },
      { key: 'Access-Control-Allow-Methods', value: 'GET, OPTIONS' },
    ];
    return [
      {
        source:
          '/studio/:file(agent-manifest\\.json|creator_studio\\.network\\.json|links\\.json|agent-mcp\\.json)',
        headers: cors,
      },
      { source: '/studio/.well-known/:file*', headers: cors },
      { source: '/studio/bridge/:file*', headers: cors },
    ];
  },
};

export default nextConfig;
