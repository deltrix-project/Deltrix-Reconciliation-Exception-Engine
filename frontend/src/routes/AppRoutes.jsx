import { Navigate, Route, Routes } from "react-router-dom";

import LoginPage from "../pages/LoginPage";
import DashboardPage from "../pages/DashboardPage";
import AdminUsersPage from "../pages/AdminUsersPage";

import WorklistPage from "../pages/WorklistPage";
import CaseDetailPage from "../pages/CaseDetailPage";
import ReviewQueuePage from "../pages/ReviewQueuePage";
import VendorsPage from "../pages/VendorsPage";
import ImportErrorsPage from "../pages/ImportErrorsPage";

import Layout from "../layouts/Layout";
import ProtectedRoute from "./ProtectedRoute";

export default function AppRoutes() {
  return (
    <Routes>
      {/* BLOCK 1: Public route */}

      <Route path="/login" element={<LoginPage />} />

      {/* BLOCK 2: Authenticated routes */}

      <Route element={<ProtectedRoute />}>
        <Route element={<Layout />}>
          <Route index element={<DashboardPage />} />

          {/* BLOCK 3: Exception Worklist */}

          <Route path="/worklist" element={<WorklistPage />} />

          {/* BLOCK 4: Case Detail */}

          <Route path="/cases/:id" element={<CaseDetailPage />} />

          {/* BLOCK 5: Role-protected Review Queue */}

          <Route
            element={
              <ProtectedRoute allowedRoles={["ADMIN", "MANAGER", "REVIEWER"]} />
            }
          >
            <Route path="/review" element={<ReviewQueuePage />} />
          </Route>

          {/* BLOCK 6: Vendor Intelligence */}

          <Route path="/vendors" element={<VendorsPage />} />

          {/* BLOCK 7: Import Errors */}

          <Route path="/import-errors" element={<ImportErrorsPage />} />

          {/* BLOCK 8: Existing ADMIN-only routes */}

          <Route element={<ProtectedRoute allowedRoles={["ADMIN"]} />}>
            <Route path="/admin/users" element={<AdminUsersPage />} />
          </Route>
        </Route>
      </Route>

      {/* BLOCK 9: Unknown routes */}

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
