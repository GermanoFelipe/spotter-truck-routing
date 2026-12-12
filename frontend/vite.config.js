import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  // maplibre v6 loads its worker relative to its own module; prebundling breaks that path
  optimizeDeps: { exclude: ["maplibre-gl"] },
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
