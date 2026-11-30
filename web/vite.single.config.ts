import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Eine einzige HTML-Datei ohne externe Dateien (Schriften und Bild als data-URI), etwa zum Teilen als Vorschau.
export default defineConfig({
  base: "./",
  plugins: [react()],
  build: { outDir: "dist-single", assetsInlineLimit: 1e9, cssCodeSplit: false, modulePreload: false },
});
