import { Navigate, Outlet } from 'react-router-dom';
import { useAuthContext } from '../hooks/AuthContext';

export default function ProtectedRoute({ allowedRoles }) {
  const { isAuthenticated, role } = useAuthContext();

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  if (allowedRoles && !allowedRoles.includes(role)) {
    return (
      <div className="access-denied">
        <h1>403 - Access Denied</h1>
        <p>You do not have permission to access this page.</p>
        <p>Your current role: {role}</p>
      </div>
    );
  }

  return <Outlet />;
}