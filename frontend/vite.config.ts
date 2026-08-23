import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// Tailwind v4 is CSS-first: design tokens live in src/styles/index.css (@theme),
// not in tailwind.config.js. See that file.
export default defineConfig({
  // The project keeps ONE .env at the repo root, shared by all services. Vite
  // otherwise looks only in frontend/, so every VITE_* var would silently fall
  // back to its default — including VITE_API_BASE_URL.
  envDir: '..',
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // Fail loudly if 5173 is taken instead of sliding to 5174. The backend's
    // CORS allowlist is pinned to this exact origin (CLAUDE.md §3.7), so a
    // silent port change means every API call is blocked by the browser and
    // surfaces as "could not reach the server" — which points at the backend
    // rather than at the port. Better to refuse to start and say so.
    strictPort: true,
    // Camera capture (getUserMedia) needs a secure context. localhost counts as
    // secure; testing on a phone over LAN does not — use HTTPS there. CLAUDE.md §3.7.
    host: true,
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
  },
});
