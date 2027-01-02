import { Link, Outlet, useNavigate } from "react-router-dom";
import { useAuthContext } from "../hooks/AuthContext";

export default function Layout() {
  const { role, logout } = useAuthContext();
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    navigate("/login");
  };

  return (
    <div className="app-layout">
      <header className="app-header">
        <Link to="/" className="app-brand">
          DELTRIX
        </Link>

        <nav className="app-nav">
          <Link to="/">Dashboard</Link>

          {/* Slice 3: Exception Worklist */}
          <Link to="/worklist">Worklist</Link>

          {role === "ADMIN" && <Link to="/admin/users">User Management</Link>}
        </nav>

        <div className="app-user">
          <span>{role}</span>

          <button type="button" onClick={handleLogout}>
            Logout
          </button>
        </div>
      </header>

      <main className="app-content">
        <Outlet />
      </main>
    </div>
  );
}
