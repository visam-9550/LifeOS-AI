import type { NextConfig } from "next";

const backendUrl = process.env.BACKEND_URL ?? "http://localhost:8000";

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
