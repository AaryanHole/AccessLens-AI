import { fileURLToPath, URL } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Same baseline headers the API sends. The app never needs to be framed, and
// its sandboxed previews use srcdoc iframes, which these headers do not block.
const SECURITY_HEADERS = {
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
  "X-Frame-Options": "DENY",
  "Content-Security-Policy": "frame-ancestors 'none'",
};

const API_TARGET = "http://127.0.0.1:8000";

// Same-origin development: the browser never needs CORS for /api/v1, and the
// API docs link (/docs) reaches the backend Swagger UI through this proxy.
const PROXY = {
  "/api": { target: API_TARGET, changeOrigin: false },
  "/docs": { target: API_TARGET, changeOrigin: false },
  "/redoc": { target: API_TARGET, changeOrigin: false },
};

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    headers: SECURITY_HEADERS,
    proxy: PROXY,
  },
  preview: {
    host: "127.0.0.1",
    headers: SECURITY_HEADERS,
    proxy: PROXY,
  },
  build: {
    target: "es2022",
    sourcemap: false,
  },
});
