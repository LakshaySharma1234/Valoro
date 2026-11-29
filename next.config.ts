import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  skipTrailingSlashRedirect: true,
  async rewrites() {
    if (process.env.NODE_ENV !== "development") return [];
    const django = process.env.DJANGO_DEV_ORIGIN ?? "http://127.0.0.1:8000";
    return {
      beforeFiles: [
        { source: "/api/:path*/", destination: `${django}/api/:path*/` },
        { source: "/media/:path*", destination: `${django}/media/:path*` },
      ],
    };
  },
  experimental: {
    agentFeedback: true,
  },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
