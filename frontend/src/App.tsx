import React, { useEffect, useState } from 'react';
import { AuthView } from './components/AuthView';
import { CandidateLobby } from './components/CandidateLobby';
import { DashboardView } from './components/DashboardView';
import { WorkspaceView } from './components/WorkspaceView';
import { getBackendService } from './services/backend';
import { applyOperationToState } from './services/mockBackend';
import type { CanvasState, CollabCredentials, InterviewSession, User } from './types/domain';

type RouteState =
  | { view: 'dashboard' }
  | {
      view: 'workspace';
      session: InterviewSession;
      credentials: CollabCredentials;
      actorId: string;
      initialCanvas?: CanvasState;
    }
  | { view: 'lobby'; token: string };

function getInitialRoute(): RouteState {
  if (typeof window !== 'undefined') {
    const match = window.location.pathname.match(/^\/join\/([^/]+)\/?$/);
    if (match?.[1]) {
      return { view: 'lobby', token: decodeURIComponent(match[1]) };
    }
    const queryToken = new URLSearchParams(window.location.search).get('join');
    if (queryToken) {
      return { view: 'lobby', token: queryToken };
    }
  }
  return { view: 'dashboard' };
}

export const App: React.FC = () => {
  const [user, setUser] = useState<User | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [route, setRoute] = useState<RouteState>(getInitialRoute);

  useEffect(() => {
    void getBackendService()
      .getCurrentUser()
      .then((u) => setUser(u))
      .catch(() => setUser(null))
      .finally(() => setAuthChecked(true));
  }, []);

  const openOwnerSession = async (sessionId: string) => {
    if (!user) return;
    const backend = getBackendService();
    const session = await backend.getSession(user.id, sessionId);
    const { snapshot, operations, credentials } = await backend.getCanvasAccess(user.id, sessionId);
    let initialCanvas = snapshot.state;
    for (const op of operations) {
      initialCanvas = applyOperationToState(initialCanvas, op.payload);
    }
    setRoute({ view: 'workspace', session, credentials, actorId: user.id, initialCanvas });
  };

  const handleSignOut = () => {
    getBackendService().signOut?.();
    setUser(null);
    setRoute({ view: 'dashboard' });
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
        onCancel={() => {
          if (typeof window !== 'undefined' && window.location.pathname.startsWith('/join/')) {
            window.history.replaceState({}, '', '/');
          }
          setRoute({ view: 'dashboard' });
        }}
      />
    );
  }

  if (route.view === 'workspace') {
    return (
      <WorkspaceView
        session={route.session}
        credentials={route.credentials}
        actorId={route.actorId}
        initialCanvas={route.initialCanvas}
        onBackToDashboard={() => setRoute({ view: 'dashboard' })}
        onOpenGuestLink={(token) => setRoute({ view: 'lobby', token })}
      />
    );
  }

  if (!authChecked) {
    return <div style={{ padding: 32, fontFamily: 'Inter, sans-serif' }}>Loading SysDesignLive…</div>;
  }

  if (!user) {
    return <AuthView onAuthenticated={(u) => setUser(u)} />;
  }

  return (
    <DashboardView
      user={user}
      onOpenSession={openOwnerSession}
      onSignOut={handleSignOut}
    />
  );
};

export default App;
