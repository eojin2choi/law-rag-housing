import type { NextConfig } from "next";

const BRAIN = process.env.BRAIN_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${BRAIN}/api/:path*` }];
  },
};

export default nextConfig;
