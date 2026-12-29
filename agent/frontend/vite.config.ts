import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // "npm run dev" serves the page itself and passes the questions on to the Python service.
  server: { proxy: { "/api": "http://localhost:8000" } },
});
