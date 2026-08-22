import { Route, Routes } from 'react-router-dom';
import { RoleGuard } from './RoleGuard';
import { Home } from './Home';

import Login from '../pages/Login';
import Register from '../pages/Register';
import ForgotPassword from '../pages/ForgotPassword';
import ResetPassword from '../pages/ResetPassword';
import Scan from '../pages/Scan';
import ScanConfirm from '../pages/ScanConfirm';
import ScanResult from '../pages/ScanResult';
import History from '../pages/History';
import Alerts from '../pages/Alerts';
import BatchDetail from '../pages/BatchDetail';
import RegistrySearch from '../pages/RegistrySearch';
import Settings from '../pages/Settings';
import About from '../pages/About';
import Report from '../pages/Report';
import NotFound from '../pages/NotFound';
import ServerError from '../pages/ServerError';
import Offline from '../pages/Offline';
import Maintenance from '../pages/Maintenance';
import CameraUnsupported from '../pages/CameraUnsupported';

import PharmacyDashboard from '../pages/pharmacy/Dashboard';
import PharmacyInventory from '../pages/pharmacy/Inventory';
import PharmacyBulkCheck from '../pages/pharmacy/BulkCheck';
import PharmacyFlagged from '../pages/pharmacy/Flagged';

import AdminDashboard from '../pages/admin/Dashboard';
import AdminReviewQueue from '../pages/admin/ReviewQueue';
import AdminIngestRuns from '../pages/admin/IngestRuns';
import AdminRegistry from '../pages/admin/Registry';

/**
 * Route table. 27 routes across P1–P22 (§8).
 *
 * The scan flow is deliberately NOT guarded — guest scanning is allowed and the
 * conversion prompt comes after the result (P1). Gating the core flow behind
 * signup would defeat the point of the product.
 */
export function AppRoutes() {
  return (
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
  );
}
