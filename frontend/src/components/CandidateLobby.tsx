import React, { useEffect, useState } from 'react';
import { getBackendService } from '../services/backend';
import type { CollabCredentials, InterviewSession } from '../types/domain';

interface CandidateLobbyProps {
  token: string;
  onJoined: (session: InterviewSession, credentials: CollabCredentials) => void;
  onCancel: () => void;
}

export const CandidateLobby: React.FC<CandidateLobbyProps> = ({ token, onJoined, onCancel }) => {
  const [info, setInfo] = useState<{ title: string; joinable: boolean; reason?: string } | null>(null);
  const [displayName, setDisplayName] = useState('');
  const [accepted, setAccepted] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void getBackendService().inspectGuestToken(token).then(setInfo);
  }, [token]);

  const handleJoin = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setError(null);
      const res = await getBackendService().joinWithGuestToken(token, displayName);
      onJoined(res.session, res.credentials);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to join interview.');
    }
  };

  if (!info) return <div style={{ padding: 32 }}>Validating invite link…</div>;

  return (
    <div style={{ maxWidth: 460, margin: '64px auto', padding: 24, border: '1px solid #e2e8f0', borderRadius: 12, background: '#fff' }}>
      <h2>SysDesignLive — Candidate Lobby</h2>
      <p><strong>{info.title}</strong></p>

      {!info.joinable ? (
        <div style={{ color: '#b91c1c', marginBottom: 16 }}>{info.reason}</div>
      ) : (
        <form onSubmit={handleJoin}>
          <label style={{ display: 'block', marginBottom: 6 }}>Your Display Name</label>
          <input
            required
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            placeholder="e.g., Alex Chen"
            style={{ width: '100%', padding: 8, marginBottom: 12, boxSizing: 'border-box' }}
          />
          <label style={{ display: 'flex', gap: 8, fontSize: 13, marginBottom: 16 }}>
            <input type="checkbox" required checked={accepted} onChange={(e) => setAccepted(e.target.checked)} />
            I understand that canvas activity during this interview is saved for interviewer review.
          </label>
          {error && <div style={{ color: '#b91c1c', marginBottom: 12 }}>{error}</div>}
          <button type="submit" disabled={!accepted || !displayName.trim()}>
            Join Interview Canvas
          </button>
        </form>
      )}
      <button onClick={onCancel} style={{ marginTop: 12 }}>Back</button>
    </div>
  );
};
