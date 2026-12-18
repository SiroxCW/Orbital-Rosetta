import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    outDir: "dist",
  },
  server: {
    // In development the API runs as its own process (WORK.md, section 3).
    proxy: {
      "/api": "http://127.0.0.1:8010",
    },
  },
});
