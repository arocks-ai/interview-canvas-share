import React, { useEffect, useState } from 'react';
import { CandidateLobby } from './components/CandidateLobby';
import { DashboardView } from './components/DashboardView';
import { WorkspaceView } from './components/WorkspaceView';
import { getBackendService } from './services/backend';
import type { CollabCredentials, InterviewSession, User } from './types/domain';

type RouteState =
  | { view: 'dashboard' }
  | { view: 'workspace'; session: InterviewSession; credentials: CollabCredentials; actorId: string }
  | { view: 'lobby'; token: string };

export const App: React.FC = () => {
  const [user, setUser] = useState<User | null>(null);
  const [route, setRoute] = useState<RouteState>({ view: 'dashboard' });

  useEffect(() => {
    void getBackendService().getCurrentUser().then(setUser);
  }, []);

  if (!user) return <div style={{ padding: 32 }}>Loading SysDesignLive…</div>;

  const openOwnerSession = async (sessionId: string) => {
    const backend = getBackendService();
    const session = await backend.getSession(user.id, sessionId);
    const { credentials } = await backend.getCanvasAccess(user.id, sessionId);
    setRoute({ view: 'workspace', session, credentials, actorId: user.id });
  };

  if (route.view === 'lobby') {
    return (
      <CandidateLobby
        token={route.token}
        onJoined={(session, credentials) =>
          setRoute({
            view: 'workspace',
            session,
            credentials,
            actorId: credentials.participant_id,
          })
        }
        onCancel={() => setRoute({ view: 'dashboard' })}
      />
    );
  }

  if (route.view === 'workspace') {
    return (
      <WorkspaceView
        session={route.session}
        credentials={route.credentials}
        actorId={route.actorId}
        onBackToDashboard={() => setRoute({ view: 'dashboard' })}
        onOpenGuestLink={(token) => setRoute({ view: 'lobby', token })}
      />
    );
  }

  return <DashboardView user={user} onOpenSession={openOwnerSession} />;
};

export default App;
