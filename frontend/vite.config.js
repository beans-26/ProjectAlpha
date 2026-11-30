import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Backend for the dev proxy; override with VITE_API_PROXY (e.g. for test runs).
const API_TARGET = process.env.VITE_API_PROXY || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: API_TARGET,
        changeOrigin: true,
      },
      "/media": {
        target: API_TARGET,
        changeOrigin: true,
      },
    },
  },
});
