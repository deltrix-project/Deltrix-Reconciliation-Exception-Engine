import { Navigate, Route, Routes } from "react-router-dom";

import LoginPage from "../pages/LoginPage";
import DashboardPage from "../pages/DashboardPage";
import AdminUsersPage from "../pages/AdminUsersPage";
import WorklistPage from "../pages/WorklistPage";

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

          {/* BLOCK 3: Slice 3 Worklist */}

          <Route path="/worklist" element={<WorklistPage />} />

          {/* BLOCK 4: ADMIN-only routes */}

          <Route element={<ProtectedRoute allowedRoles={["ADMIN"]} />}>
            <Route path="/admin/users" element={<AdminUsersPage />} />
          </Route>
        </Route>
      </Route>

      {/* BLOCK 5: Unknown routes */}

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
