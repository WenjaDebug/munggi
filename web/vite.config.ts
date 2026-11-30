import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// base "./": Die gebaute Seite läuft unter jedem Pfad (z. B. GitHub Pages).
export default defineConfig({ base: "./", plugins: [react()] });
