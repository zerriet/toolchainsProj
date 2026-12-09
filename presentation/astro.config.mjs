import { defineConfig } from "astro/config";

// DECK_BASE=/presentation when the deck is hosted inside the dashboard site (UI build:public).
export default defineConfig({ output: "static", base: process.env.DECK_BASE ?? "/" });
