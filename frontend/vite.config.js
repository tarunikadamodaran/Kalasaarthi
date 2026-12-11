import { defineConfig } from "vite";

export default defineConfig({
  root: ".",
  base: "/app/",
  build: {
    outDir: "dist",
    emptyOutDir: true,
    target: "es2023",
  },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:8000",
      "/products": "http://localhost:8000",
      "/sitemap.xml": "http://localhost:8000",
      "/robots.txt": "http://localhost:8000",
      "/healthz": "http://localhost:8000",
      "/readyz": "http://localhost:8000",
    },
  },
});
