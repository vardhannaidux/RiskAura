import react from "@vitejs/plugin-react";
import path from "node:path";
import { defineConfig } from "vite";

// Vite reads VITE_* from the repo-root .env (shared with Compose) so the Mapbox token lives in one place.
export default defineConfig({
  envDir: path.resolve(__dirname, ".."),
  plugins: [react()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  server: { port: 5173 },
});
