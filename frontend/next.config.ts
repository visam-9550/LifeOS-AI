import type { NextConfig } from "next";

const backendUrl = process.env.BACKEND_URL ?? "http://localhost:8000";

// A hosted build (Netlify, Vercel, CI) cannot reach "localhost": every /api/v1 call (login included) would fail. Say so loudly in the build log.
if (process.env.NETLIFY || process.env.VERCEL || process.env.CI) {
  if (!process.env.BACKEND_URL || /localhost|127\.0\.0\.1/.test(backendUrl)) {
    console.warn(`\n⚠  BACKEND_URL is ${process.env.BACKEND_URL ? `"${backendUrl}"` : "not set"}. Set it to the public URL of the FastAPI backend ` +
      "(Netlify: Site configuration > Environment variables), then redeploy. Until then sign-in and all API calls will fail.\n");
  }
}


const nextConfig: NextConfig = {
  reactStrictMode: true,
  output: "standalone",
  // Pin the workspace root to this folder (a stray lockfile exists one level up).
  turbopack: { root: __dirname },
  outputFileTracingRoot: __dirname,
  // Disable gzip so server-sent events from the assistant stream are not buffered.
  compress: false,
  // Same-origin proxy: the browser only ever talks to /api/v1, so auth cookies stay first-party.
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${backendUrl}/api/v1/:path*` }];
  },
};

export default nextConfig;
