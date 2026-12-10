import type { NextConfig } from "next";

const onNetlify = !!process.env.NETLIFY;
const configured = process.env.BACKEND_URL?.trim().replace(/\/+$/, "");
const pointsAtLocalhost = !!configured && /\/\/(localhost|127\.0\.0\.1|0\.0\.0\.0)(:|\/|$)/.test(configured);

// On Netlify the backend must be a public URL: a missing or localhost BACKEND_URL would deploy a site whose sign-in and every /api/v1 call fail.
// Stop the build with a clear message instead of shipping that.
if (onNetlify && (!configured || pointsAtLocalhost)) {
  throw new Error(`BACKEND_URL is ${configured ? `"${configured}" (localhost)` : "not set"}. In Netlify, open Site configuration > ` +
    "Environment variables, set BACKEND_URL to the public https URL of the FastAPI backend (e.g. https://api.example.com), then redeploy.");
}
// Other hosted builds (Vercel, CI) only warn; local development uses the local backend.
if (!onNetlify && (process.env.VERCEL || process.env.CI) && (!configured || pointsAtLocalhost)) {
  console.warn(`\n⚠  BACKEND_URL is ${configured ? `"${configured}"` : "not set"}. Set it to the public URL of the FastAPI backend. ` +
    "Until then sign-in and all API calls will fail.\n");
}
const backendUrl = configured || "http://localhost:8000";


const nextConfig: NextConfig = {
  reactStrictMode: true,
  // `standalone` builds the self-contained server the Docker image runs (frontend/Dockerfile). Netlify's Next.js adapter packages the app
  // itself, so it is left off there.
  ...(onNetlify ? {} : { output: "standalone" as const }),
  // Pin the workspace root to this folder, so a lockfile elsewhere in the repository can't change what gets traced and bundled.
  turbopack: { root: __dirname },
  outputFileTracingRoot: __dirname,
  // Disable gzip so server-sent events from the assistant stream are not buffered.
  compress: false,
  // Research runs (several web searches + a written report) can take a minute or more; the proxy's default 30 s would cut them off.
  experimental: { proxyTimeout: 240_000 },
  // Same-origin proxy: the browser only ever talks to /api/v1, so auth cookies stay first-party.
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${backendUrl}/api/v1/:path*` }];
  },
};

export default nextConfig;
