// Minimal mount point so `dev`, `typecheck` and `build` work from day one.
// Replace with the real shell: providers (Auth, Language, Offline) + router.
// See docs/AushadhCheck_Work_Breakdown.md §7 and src/routes/router.tsx.
export default function App() {
  return (
    <main className="grid min-h-dvh place-items-center bg-slate-50 p-8">
      <div className="max-w-md text-center">
        <h1 className="text-2xl font-semibold text-brand-900">AushadhCheck</h1>
        <p className="mt-2 text-sm text-slate-600">Scaffold running. No pages implemented yet.</p>
      </div>
    </main>
  );
}
