import type { NextConfig } from "next";

// A static site: `npm run build` writes plain HTML/JS to out/, which can be
// opened locally or hosted on any static host later. For a sub-path host
// (e.g. GitHub Pages), set NEXT_PUBLIC_BASE_PATH=/repo-name before building.
const basePath = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

const nextConfig: NextConfig = {
  output: "export",
  basePath,
  images: { unoptimized: true },
  trailingSlash: true,
};

export default nextConfig;
