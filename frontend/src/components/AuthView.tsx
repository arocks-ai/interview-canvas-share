import React, { useState } from 'react';
import { getBackendService } from '../services/backend';
import type { User } from '../types/domain';

interface AuthViewProps {
  onAuthenticated: (user: User) => void;
}

export const AuthView: React.FC<AuthViewProps> = ({ onAuthenticated }) => {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('sarah.miller@company.com');
  const [password, setPassword] = useState('demo1234!');
  const [displayName, setDisplayName] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const backend = getBackendService();
      let user: User;
      if (mode === 'register' && backend.register) {
        user = await backend.register(email.trim(), password, displayName.trim() || undefined);
      } else if (backend.login) {
        user = await backend.login(email.trim(), password);
      } else {
        user = await backend.signInWithMagicLink(email.trim(), displayName.trim() || undefined);
      }
      onAuthenticated(user);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      style={{
        maxWidth: 420,
        margin: '72px auto',
        padding: 28,
        border: '1px solid #e2e8f0',
        borderRadius: 12,
        background: '#ffffff',
        fontFamily: 'Inter, sans-serif',
      }}
    >
      <h1 style={{ marginTop: 0, fontSize: 22 }}>SysDesignLive</h1>
      <p style={{ color: '#475569', fontSize: 14, marginBottom: 20 }}>
        {mode === 'login'
          ? 'Sign in to your interviewer dashboard.'
          : 'Create an interviewer account.'}
      </p>

      <form onSubmit={handleSubmit}>
        {mode === 'register' && (
          <div style={{ marginBottom: 12 }}>
            <label style={{ display: 'block', fontSize: 13, marginBottom: 4 }}>Display Name</label>
            <input
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder="e.g., Jordan Lee"
              style={{ width: '100%', padding: 8, boxSizing: 'border-box' }}
            />
          </div>
        )}

        <div style={{ marginBottom: 12 }}>
          <label style={{ display: 'block', fontSize: 13, marginBottom: 4 }}>Email</label>
          <input
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@company.com"
            style={{ width: '100%', padding: 8, boxSizing: 'border-box' }}
          />
        </div>

        <div style={{ marginBottom: 16 }}>
          <label style={{ display: 'block', fontSize: 13, marginBottom: 4 }}>Password</label>
          <input
            type="password"
            required
            minLength={mode === 'register' ? 8 : 1}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder={mode === 'register' ? 'At least 8 characters' : 'Password'}
            style={{ width: '100%', padding: 8, boxSizing: 'border-box' }}
          />
        </div>

        {error && (
          <div
            style={{
              background: '#fee2e2',
              color: '#991b1b',
              padding: '8px 10px',
              borderRadius: 6,
              fontSize: 13,
              marginBottom: 12,
            }}
          >
            {error}
          </div>
        )}

        <button
          type="submit"
          disabled={submitting}
          style={{
            width: '100%',
            padding: '9px 12px',
            background: '#2563eb',
            color: '#fff',
            border: 'none',
            borderRadius: 6,
            fontWeight: 600,
            cursor: submitting ? 'wait' : 'pointer',
          }}
        >
          {submitting
            ? 'Please wait…'
            : mode === 'login'
              ? 'Sign In'
              : 'Create Account'}
        </button>
      </form>

      <div style={{ marginTop: 14, fontSize: 13, color: '#475569', textAlign: 'center' }}>
        {mode === 'login' ? (
          <>
            Need an account?{' '}
            <button
              type="button"
              onClick={() => {
                setMode('register');
                setEmail('');
                setPassword('');
                setError(null);
              }}
              style={{ background: 'none', border: 'none', color: '#2563eb', cursor: 'pointer', padding: 0 }}
            >
              Register
            </button>
          </>
        ) : (
          <>
            Already have an account?{' '}
            <button
              type="button"
              onClick={() => {
                setMode('login');
                setEmail('sarah.miller@company.com');
                setPassword('demo1234!');
                setError(null);
              }}
              style={{ background: 'none', border: 'none', color: '#2563eb', cursor: 'pointer', padding: 0 }}
            >
              Sign in
            </button>
          </>
        )}
      </div>

      {mode === 'login' && (
        <p style={{ marginTop: 16, marginBottom: 0, fontSize: 12, color: '#64748b' }}>
          Seeded demo account: <code>sarah.miller@company.com</code> / <code>demo1234!</code>
        </p>
      )}
    </div>
  );
};
