import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const api = process.env.PFA_API_PROXY ?? "http://127.0.0.1:8010";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5273,
    // The landing page imports the same example cuts and subtitles as the README.
    fs: { allow: [".", "../docs/film", "../agent/pfa/assets/ui"] },
    proxy: {
      "/api": api,
      "/media": api,
      "/f/": api,
      "/learn/": api,
      "/example/": api,
      "/embed/": api,
      "/oembed": api,
      "/skill.md": api,
      "/llms.txt": api,
      "/install.sh": api,
    },
  },
  test: {
    environment: "jsdom",
  },
});
