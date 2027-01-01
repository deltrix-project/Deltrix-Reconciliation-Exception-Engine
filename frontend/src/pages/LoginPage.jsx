import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuthContext } from '../hooks/AuthContext';

const demoAccounts = [
  { role: 'ADMIN', email: 'admin@deltrix.local' },
  { role: 'MANAGER', email: 'manager@deltrix.local' },
  { role: 'REVIEWER', email: 'reviewer@deltrix.local' },
  { role: 'PREPARER', email: 'preparer@deltrix.local' },
];

export default function LoginPage() {
  const { login } = useAuthContext();
  const navigate = useNavigate();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const handleLogin = async (loginEmail, loginPassword) => {
    setError('');
    setLoading(true);

    try {
      await login(loginEmail, loginPassword);
      navigate('/');
    } catch (err) {
      setError(err.message || 'Login failed. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    await handleLogin(email, password);
  };

  const handleDemoLogin = async (demoEmail) => {
    await handleLogin(demoEmail, 'deltrix-dev-2026');
  };

  return (
    <main className="login-page">
      <section className="login-card">
        <h1>DELTRIX</h1>
        <p>AI Reconciliation & Exception Intelligence</p>

        <h2>Welcome Back</h2>
        <p>Sign in to continue</p>

        {error && (
          <div className="login-error" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <label htmlFor="email">Email</label>

          <input
            id="email"
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="Enter your email"
            required
          />

          <label htmlFor="password">Password</label>

          <input
            id="password"
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            placeholder="Enter your password"
            required
          />

          <button type="submit" disabled={loading}>
            {loading ? 'Signing in...' : 'Sign In'}
          </button>
        </form>

        <div className="demo-section">
          <h3>Quick Demo Login</h3>

          {demoAccounts.map((account) => (
            <button
              key={account.role}
              type="button"
              disabled={loading}
              onClick={() => handleDemoLogin(account.email)}
            >
              Continue as {account.role}
            </button>
          ))}
        </div>
      </section>
    </main>
  );
}