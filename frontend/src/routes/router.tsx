import { Suspense, lazy } from 'react';
import { Route, Routes } from 'react-router-dom';
import { RoleGuard } from './RoleGuard';
import { Home } from './Home';

/**
 * Every page is lazy except the landing/home resolver, which is the first paint.
 *
 * This matters most for the role-gated sets: a patient checking a strip should
 * never download the pharmacist and admin bundles, and they are the largest
 * screens in the app.
 */
const Login = lazy(() => import('../pages/Login'));
const Register = lazy(() => import('../pages/Register'));
const ForgotPassword = lazy(() => import('../pages/ForgotPassword'));
const ResetPassword = lazy(() => import('../pages/ResetPassword'));
const Scan = lazy(() => import('../pages/Scan'));
const ScanConfirm = lazy(() => import('../pages/ScanConfirm'));
const ScanResult = lazy(() => import('../pages/ScanResult'));
const History = lazy(() => import('../pages/History'));
const Alerts = lazy(() => import('../pages/Alerts'));
const BatchDetail = lazy(() => import('../pages/BatchDetail'));
const RegistrySearch = lazy(() => import('../pages/RegistrySearch'));
const Settings = lazy(() => import('../pages/Settings'));
const About = lazy(() => import('../pages/About'));
const Report = lazy(() => import('../pages/Report'));
const NotFound = lazy(() => import('../pages/NotFound'));
const ServerError = lazy(() => import('../pages/ServerError'));
const Offline = lazy(() => import('../pages/Offline'));
const Maintenance = lazy(() => import('../pages/Maintenance'));
const CameraUnsupported = lazy(() => import('../pages/CameraUnsupported'));

const PharmacyDashboard = lazy(() => import('../pages/pharmacy/Dashboard'));
const PharmacyInventory = lazy(() => import('../pages/pharmacy/Inventory'));
const PharmacyBulkCheck = lazy(() => import('../pages/pharmacy/BulkCheck'));
const PharmacyFlagged = lazy(() => import('../pages/pharmacy/Flagged'));
const PharmacyBillCheck = lazy(() => import('../pages/pharmacy/BillCheck'));

const AdminDashboard = lazy(() => import('../pages/admin/Dashboard'));
const AdminReviewQueue = lazy(() => import('../pages/admin/ReviewQueue'));
const AdminIngestRuns = lazy(() => import('../pages/admin/IngestRuns'));
const AdminRegistry = lazy(() => import('../pages/admin/Registry'));

/** Shown only while a route chunk is in flight — usually a few milliseconds. */
function RouteFallback() {
  return (
    <div className="mx-auto max-w-3xl space-y-4 px-4 py-10 sm:px-6" role="status" aria-busy="true">
      <div className="h-7 w-1/2 animate-pulse rounded bg-slate-200" />
      <div className="h-40 animate-pulse rounded-xl bg-slate-100" />
    </div>
  );
}

/**
 * Route table. 27 routes across P1–P22 (§8).
 *
 * The scan flow is deliberately NOT guarded — guest scanning is allowed and the
 * conversion prompt comes after the result (P1). Gating the core flow behind
 * signup would defeat the point of the product.
 */
export function AppRoutes() {
  return (
    <Suspense fallback={<RouteFallback />}>
      <Routes>
        {/* Public */}
        {/* Role-aware: guests get the landing page, patients the dashboard,
            pharmacists and admins are sent to their own dashboards. */}
        <Route path="/" element={<Home />} />
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/reset-password/:token" element={<ResetPassword />} />
        <Route path="/about" element={<About />} />
        {/* Open to guests — anyone spotting a bad record should be able to say so. */}
        <Route path="/report" element={<Report />} />

        {/* Scan flow — guest access is intentional */}
        <Route path="/scan" element={<Scan />} />
        <Route path="/scan/confirm" element={<ScanConfirm />} />
        <Route path="/scan/result/:id" element={<ScanResult />} />

        {/* Public registry — reinforces "publication is not delivery" by being
            the queryable interface CDSCO does not provide (P11) */}
        <Route path="/registry" element={<RegistrySearch />} />
        <Route path="/batch/:id" element={<BatchDetail />} />

        {/* Any signed-in user */}
        <Route element={<RoleGuard allow={['patient', 'pharmacist', 'admin']} />}>
          <Route path="/history" element={<History />} />
          <Route path="/alerts" element={<Alerts />} />
          <Route path="/settings" element={<Settings />} />
        </Route>

        {/* Pharmacist — desktop-first layouts (P12–P15) */}
        <Route element={<RoleGuard allow={['pharmacist', 'admin']} />}>
          <Route path="/pharmacy" element={<PharmacyDashboard />} />
          <Route path="/pharmacy/inventory" element={<PharmacyInventory />} />
          <Route path="/pharmacy/bulk-check" element={<PharmacyBulkCheck />} />
          <Route path="/pharmacy/flagged" element={<PharmacyFlagged />} />
          <Route path="/pharmacy/bill" element={<PharmacyBillCheck />} />
        </Route>

        {/* Admin — no implicit privilege inheritance (CLAUDE.md §3.2) */}
        <Route element={<RoleGuard allow={['admin']} />}>
          <Route path="/admin" element={<AdminDashboard />} />
          <Route path="/admin/review" element={<AdminReviewQueue />} />
          <Route path="/admin/ingest-runs" element={<AdminIngestRuns />} />
          <Route path="/admin/registry" element={<AdminRegistry />} />
        </Route>

        {/* Utility (P22) */}
        <Route path="/error" element={<ServerError />} />
        <Route path="/offline" element={<Offline />} />
        <Route path="/maintenance" element={<Maintenance />} />
        <Route path="/camera-unsupported" element={<CameraUnsupported />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </Suspense>
  );
}
