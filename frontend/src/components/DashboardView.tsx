import React, { useEffect, useState } from 'react';
import { getBackendService, type SessionSummary } from '../services/backend';
import type { User } from '../types/domain';

interface DashboardViewProps {
  user: User;
  onOpenSession: (sessionId: string) => void;
  onSignOut?: () => void;
}

export const DashboardView: React.FC<DashboardViewProps> = ({ user, onOpenSession, onSignOut }) => {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [title, setTitle] = useState('');
  const [prompt, setPrompt] = useState('');
  const [template, setTemplate] = useState<'blank' | 'video-streaming'>('blank');

  const refresh = async () => {
    setSessions(await getBackendService().listSessions(user.id));
  };

  useEffect(() => {
    void refresh();
  }, [user.id]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const created = await getBackendService().createSession(user.id, {
      title: title || 'New System Design Interview',
      prompt,
      template,
    });
    await getBackendService().startSession(user.id, created.id);
    setTitle('');
    setPrompt('');
    onOpenSession(created.id);
  };

  return (
    <div style={{ maxWidth: 960, margin: '32px auto', padding: '0 16px', fontFamily: 'Inter, sans-serif' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <h1 style={{ marginBottom: 4 }}>SysDesignLive — Interviewer Dashboard</h1>
          <p style={{ color: '#475569', marginTop: 0 }}>Signed in as {user.display_name} ({user.email})</p>
        </div>
        {onSignOut && <button onClick={onSignOut}>Sign Out</button>}
      </div>

      <form
        onSubmit={handleCreate}
        style={{ border: '1px solid #e2e8f0', borderRadius: 10, padding: 16, marginBottom: 24, background: '#fff' }}
      >
        <h2 style={{ marginTop: 0, fontSize: 16 }}>New Interview</h2>
        <input
          placeholder="Interview title (e.g., Design a Rate Limiter)"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          style={{ width: '100%', padding: 8, marginBottom: 8, boxSizing: 'border-box' }}
        />
        <textarea
          placeholder="Problem statement / prompt (optional)"
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          rows={3}
          style={{ width: '100%', padding: 8, marginBottom: 8, boxSizing: 'border-box' }}
        />
        <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
          <select value={template} onChange={(e) => setTemplate(e.target.value as 'blank' | 'video-streaming')}>
            <option value="blank">Blank Canvas</option>
            <option value="video-streaming">Template: Video Streaming Platform</option>
          </select>
          <button type="submit">Create & Start Interview</button>
        </div>
      </form>

      <table style={{ width: '100%', borderCollapse: 'collapse', background: '#fff' }}>
        <thead>
          <tr style={{ textAlign: 'left', borderBottom: '2px solid #e2e8f0' }}>
            <th style={{ padding: 8 }}>Title</th>
            <th style={{ padding: 8 }}>State</th>
            <th style={{ padding: 8 }}>Participants</th>
            <th style={{ padding: 8 }}>Updated</th>
            <th style={{ padding: 8 }}>Actions</th>
          </tr>
        </thead>
        <tbody>
          {sessions.map((s) => (
            <tr key={s.id} style={{ borderBottom: '1px solid #e2e8f0' }}>
              <td style={{ padding: '10px 8px' }}>{s.title}</td>
              <td style={{ padding: '10px 8px' }}>{s.state}</td>
              <td style={{ padding: '10px 8px' }}>{s.participant_names.join(', ')}</td>
              <td style={{ padding: '10px 8px' }}>{new Date(s.updated_at).toLocaleString()}</td>
              <td style={{ display: 'flex', gap: 6, padding: '10px 8px' }}>
                <button onClick={() => onOpenSession(s.id)}>Open</button>
                <button
                  onClick={async () => {
                    await getBackendService().duplicateSession(user.id, s.id);
                    await refresh();
                  }}
                >
                  Duplicate
                </button>
                <button
                  onClick={async () => {
                    await getBackendService().archiveSession(user.id, s.id);
                    await refresh();
                  }}
                >
                  Archive
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};
