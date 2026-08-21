import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import './styles/index.css';

/**
 * Start the mock API when there is no backend to talk to.
 *
 * Guarded on import.meta.env.DEV so the dynamic import is never reachable in a
 * production build, and the mocks/ directory is tree-shaken out entirely.
 * Toggle with VITE_USE_MOCKS in .env.
 */
async function startMocks(): Promise<void> {
  if (!import.meta.env.DEV || import.meta.env.VITE_USE_MOCKS !== 'true') return;
  try {
    const { installMockApi } = await import('./mocks/server');
    installMockApi();
  } catch (error) {
    // A mock failure must never blank the app — render anyway and let the real
    // network layer surface its own errors.
    console.warn('[mocks] failed to start, continuing without them', error);
  }
}

function render(): void {
  const rootEl = document.getElementById('root');
  if (!rootEl) throw new Error('Root element #root not found');

  createRoot(rootEl).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}

// Mocks must be installed before the first request goes out, or the session
// check races the interceptor and the app boots as a guest.
void startMocks().then(render);
