import { Link, Outlet, useNavigate } from "react-router-dom";
import { useAuthContext } from "../hooks/AuthContext";

export default function Layout() {
  // BLOCK 1: Authentication and permissions

  const { role, logout } = useAuthContext();
  const navigate = useNavigate();

  const canReview = ["ADMIN", "MANAGER", "REVIEWER"].includes(role);

  // BLOCK 2: Logout handler

  const handleLogout = () => {
    logout();
    navigate("/login");
  };

  // BLOCK 3: Shared application layout

  return (
    <div className="app-layout">
      <header className="app-header">
        <Link to="/" className="app-brand">
          DELTRIX
        </Link>

        <nav className="app-nav">
          <Link to="/">Dashboard</Link>

          {/* BLOCK 4: Slice 3 navigation */}

          <Link to="/worklist">Worklist</Link>

          {canReview && <Link to="/review">Review Queue</Link>}

          <Link to="/vendors">Vendors</Link>

          <Link to="/import-errors">Import Errors</Link>

          {/* BLOCK 5: ADMIN-only navigation */}

          {role === "ADMIN" && <Link to="/admin/users">User Management</Link>}
        </nav>

        {/* BLOCK 6: User information */}

        <div className="app-user">
          <span>{role}</span>

          <button type="button" onClick={handleLogout}>
            Logout
          </button>
        </div>
      </header>

      {/* BLOCK 7: Active page content */}

      <main className="app-content">
        <Outlet />
      </main>
    </div>
  );
}
