import type { NextConfig } from "next";

const backendUrl = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

// Next.js blocks unknown hosts in development, so allow this Codespace's forwarded URL.
const codespaceName = process.env.CODESPACE_NAME;
const codespaceDomain =
  process.env.GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN ?? "app.github.dev";

const nextConfig: NextConfig = {
  allowedDevOrigins: codespaceName
    ? [`${codespaceName}-3000.${codespaceDomain}`]
    : [],
  // The browser calls /api/* on this app and Next.js forwards it to FastAPI.
  rewrites() {
    return [
      { source: "/api/:path*", destination: `${backendUrl}/api/:path*` },
    ];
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
