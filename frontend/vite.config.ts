import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// Tailwind v4 is CSS-first: design tokens live in src/styles/index.css (@theme),
// not in tailwind.config.js. See that file.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // Camera capture (getUserMedia) needs a secure context. localhost counts as
    // secure; testing on a phone over LAN does not — use HTTPS there. CLAUDE.md §3.7.
    host: true,
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
  },
});
