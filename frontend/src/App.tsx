import { BrowserRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider } from './contexts/AuthContext';
import { LanguageProvider } from './contexts/LanguageContext';
import { OfflineProvider } from './contexts/OfflineContext';
import { ErrorBoundary } from './components/ui/ErrorBoundary';
import { Header } from './components/layout/Header';
import { Footer } from './components/layout/Footer';
import { AppRoutes } from './routes/router';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

export default function App() {
  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <LanguageProvider>
          <OfflineProvider>
            <AuthProvider>
              <BrowserRouter>
                <div className="flex min-h-dvh flex-col bg-slate-50">
                  {import.meta.env.DEV && import.meta.env.VITE_USE_MOCKS === 'true' && (
                    // Unmissable: none of this data is real. Never screenshot a
                    // mock result and present it as a measured one.
                    <p className="bg-brand-950 px-4 py-1.5 text-center text-xs font-medium text-white">
                      Mock API — all data on screen is fabricated for UI development.
                    </p>
                  )}
                  <Header />
                  <main className="flex-1">
                    <AppRoutes />
                  </main>
                  <Footer />
                </div>
              </BrowserRouter>
            </AuthProvider>
          </OfflineProvider>
        </LanguageProvider>
      </QueryClientProvider>
    </ErrorBoundary>
  );
}
