import { useEffect, useState } from 'react';
import { adminApi } from '../api/admin';
import { authStorage } from '../api/authStorage';

const ROLES = ['ADMIN', 'MANAGER', 'REVIEWER', 'PREPARER'];

function getCurrentUserEmail() {
  try {
    const token = authStorage.getToken();
    if (!token) return '';

    const payload = token.split('.')[1]
      .replace(/-/g, '+')
      .replace(/_/g, '/');

    return JSON.parse(atob(payload)).sub?.toLowerCase() || '';
  } catch {
    return '';
  }
}

export default function AdminUsersPage() {
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const currentUserEmail = getCurrentUserEmail();

  const [form, setForm] = useState({
    email: '',
    password: '',
    role: 'PREPARER',
  });

  const loadUsers = async () => {
    try {
      setLoading(true);
      const data = await adminApi.getAllUsers();
      setUsers(data);
      setError('');
    } catch (err) {
      setError(err.message || 'Unable to load users');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadUsers();
  }, []);

  const handleCreate = async (event) => {
    event.preventDefault();
    setError('');
    setMessage('');

    try {
      await adminApi.createUser(form);

      setForm({
        email: '',
        password: '',
        role: 'PREPARER',
      });

      setMessage('User created successfully.');
      await loadUsers();
    } catch (err) {
      setError(err.message || 'Unable to create user');
    }
  };

  const handleUpdate = async (user, changes) => {
    const isSelf =
      user.email.toLowerCase() === currentUserEmail;

    if (isSelf && changes.active === false) {
      setError('You cannot deactivate your own account.');
      return;
    }

    if (isSelf && changes.role && changes.role !== 'ADMIN') {
      setError('You cannot remove your own ADMIN role.');
      return;
    }

    setError('');
    setMessage('');

    try {
      await adminApi.updateUser(user.id, changes);
      setMessage('User updated successfully.');
      await loadUsers();
    } catch (err) {
      setError(err.message || 'Unable to update user');
    }
  };

  if (loading) {
    return <p>Loading users...</p>;
  }

  return (
    <section className="admin-users-page">
      <h1>User Management</h1>
      <p>Manage Deltrix user accounts and permissions.</p>

      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}

      <section>
        <h2>Create New User</h2>

        <form onSubmit={handleCreate}>
          <input
            type="email"
            placeholder="Email address"
            value={form.email}
            onChange={(e) =>
              setForm({ ...form, email: e.target.value })
            }
            required
          />

          <input
            type="password"
            placeholder="Password (minimum 8 characters)"
            value={form.password}
            onChange={(e) =>
              setForm({ ...form, password: e.target.value })
            }
            minLength={8}
            maxLength={100}
            required
          />

          <select
            value={form.role}
            onChange={(e) =>
              setForm({ ...form, role: e.target.value })
            }
          >
            {ROLES.map((role) => (
              <option key={role} value={role}>
                {role}
              </option>
            ))}
          </select>

          <button type="submit">Create User</button>
        </form>
      </section>

      <section>
        <h2>Existing Users</h2>

        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>Email</th>
              <th>Role</th>
              <th>Status</th>
              <th>Action</th>
            </tr>
          </thead>

          <tbody>
            {users.map((user) => {
              const isSelf =
                user.email.toLowerCase() === currentUserEmail;

              return (
                <tr key={user.id}>
                  <td>{user.id}</td>
                  <td>
                    {user.email}
                    {isSelf && ' (You)'}
                  </td>

                  <td>
                    <select
                      value={user.role}
                      onChange={(e) =>
                        handleUpdate(user, {
                          role: e.target.value,
                        })
                      }
                    >
                      {ROLES.map((role) => (
                        <option
                          key={role}
                          value={role}
                          disabled={isSelf && role !== 'ADMIN'}
                        >
                          {role}
                        </option>
                      ))}
                    </select>
                  </td>

                  <td>
                    {user.active ? 'Active' : 'Inactive'}
                  </td>

                  <td>
                    <button
                      type="button"
                      disabled={isSelf && user.active}
                      onClick={() =>
                        handleUpdate(user, {
                          active: !user.active,
                        })
                      }
                    >
                      {user.active ? 'Deactivate' : 'Activate'}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
    </section>
  );
}