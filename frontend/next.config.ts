import type { NextConfig } from "next";

const origin = (process.env.NEXUS_API_ORIGIN || process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8010").replace(/\/$/, "");
const config: NextConfig = {
  output: "standalone",
  agentRules: false,
  poweredByHeader: false,
  async rewrites() {
    return [
      { source: "/api/:path*", destination: origin + "/api/:path*" },
      { source: "/api-docs", destination: origin + "/docs" },
      { source: "/openapi.json", destination: origin + "/openapi.json" }
    ];
  },
  async headers() {
    return [{ source: "/:path*", headers: [
      { key: "X-Frame-Options", value: "DENY" },
      { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
      { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" }
    ] }];
  }
};
export default config;
