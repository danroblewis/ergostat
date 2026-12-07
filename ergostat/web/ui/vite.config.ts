import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { copyFileSync, existsSync, mkdirSync } from "fs";
import { resolve } from "path";

// (Z3 in the page, the solver prototype: z3-solver's emscripten build (its script and its 39 MB wasm, 9 MB gzipped)
// copied beside the app at z3/, fetched only when the page asks for the z3 backend and is cross-origin isolated; not
// committed (.gitignore): docs/solver/proposals/solver-backends.md)
const z3Beside = () => ({
  name: "z3-beside",
  closeBundle() {
    const from = resolve(__dirname, "node_modules/z3-solver/build"), to = resolve(process.env.UI_OUT || "../static/app", "z3");
    if (!existsSync(from)) return;
    mkdirSync(to, { recursive: true });
    for (const f of ["z3-built.js", "z3-built.wasm"]) copyFileSync(resolve(from, f), resolve(to, f));
  },
});

// Built into ../static/app and served by ergostat's own server at / and each page's path (web/server.py). `npm run dev`
// serves the same app at http://localhost:5173 and proxies the API to a running ergostat (ERGOSTAT_URL, default
// http://127.0.0.1:8781). UI_OUT builds somewhere else (a check build that must not touch the served copy).
const target = process.env.ERGOSTAT_URL || "http://127.0.0.1:8781";
export default defineConfig(({ command }) => ({
  base: command === "build" ? "/static/app/" : "/",
  plugins: [react(), z3Beside()],
  build: { outDir: process.env.UI_OUT || "../static/app", emptyOutDir: true, chunkSizeWarningLimit: 4000, target: "es2022" },
  server: { proxy: { "/api": target } },
  // (workers as ES modules: the page solver's worker loads clingo-wasm, which has its own module worker)
  worker: { format: "es" },
}));
