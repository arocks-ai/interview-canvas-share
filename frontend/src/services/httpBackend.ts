import type {
  AuditEvent,
  CanvasOpPayload,
  CanvasOperation,
  CanvasSnapshot,
  CollabCredentials,
  GuestLinkCreated,
  InterviewSession,
  Participant,
  ServerSocketEvent,
  User,
} from '../types/domain';
import type {
  CreateGuestLinkInput,
  CreateSessionInput,
  IBackendService,
  RealtimeConnection,
  SessionSummary,
  UpdateSessionInput,
} from './backend';
import { BackendError } from './mockBackend';

const AUTH_TOKEN_STORAGE_KEY = 'sysdesign_live_access_token';

interface AuthResponsePayload {
  user: User;
  access_token: string;
}

interface ErrorResponsePayload {
  code?: string;
  message?: string;
}

export interface HttpBackendOptions {
  baseUrl?: string;
  fetchImpl?: typeof fetch;
  webSocketFactory?: (url: string) => WebSocket;
  persistToken?: boolean;
}

export class HttpBackendService implements IBackendService {
  private readonly baseUrl: string;
  private readonly fetchFn: typeof fetch;
  private readonly wsFactory: (url: string) => WebSocket;
  private readonly persistToken: boolean;
  private accessToken: string | null = null;
  private currentUserId: string | null = null;
  private collabTokensByActor = new Map<string, string>();

  constructor(options?: HttpBackendOptions) {
    const envBase =
      typeof import.meta !== 'undefined'
        ? (import.meta as { env?: Record<string, string | undefined> }).env?.VITE_API_BASE_URL
        : undefined;
    this.baseUrl = (options?.baseUrl ?? envBase ?? '').replace(/\/+$/, '');
    this.fetchFn = options?.fetchImpl ?? ((input, init) => globalThis.fetch(input, init));
    this.wsFactory = options?.webSocketFactory ?? ((url) => new WebSocket(url));
    this.persistToken = options?.persistToken ?? typeof globalThis.localStorage !== 'undefined';

    if (this.persistToken) {
      this.accessToken = globalThis.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
    }
  }

  getAccessToken(): string | null {
    return this.accessToken;
  }

  setAccessToken(token: string | null): void {
    this.accessToken = token;
    if (this.persistToken) {
      if (token) {
        globalThis.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token);
      } else {
        globalThis.localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
      }
    }
  }

  signOut(): void {
    this.setAccessToken(null);
    this.currentUserId = null;
    this.collabTokensByActor.clear();
  }

  private resolveTokenForActor(actorId?: string): string | null {
    if (actorId && actorId !== this.currentUserId) {
      const collabToken = this.collabTokensByActor.get(actorId);
      if (collabToken) return collabToken;
    }
    return this.accessToken;
  }

  private async request<T>(
    method: string,
    path: string,
    options?: {
      body?: unknown;
      auth?: 'none' | 'interviewer' | 'actor' | 'explicit';
      actorId?: string;
      explicitToken?: string;
    }
  ): Promise<T> {
    const headers: Record<string, string> = {
      Accept: 'application/json',
    };

    if (options?.body !== undefined) {
      headers['Content-Type'] = 'application/json';
    }

    const authMode = options?.auth ?? 'interviewer';
    let token: string | null = null;
    if (authMode === 'interviewer') {
      token = this.accessToken;
    } else if (authMode === 'actor') {
      token = this.resolveTokenForActor(options?.actorId);
    } else if (authMode === 'explicit') {
      token = options?.explicitToken ?? null;
    }

    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    const response = await this.fetchFn(`${this.baseUrl}${path}`, {
      method,
      headers,
      body: options?.body !== undefined ? JSON.stringify(options.body) : undefined,
    });

    if (response.status === 204) {
      return undefined as T;
    }

    const text = await response.text();
    let parsed: unknown = undefined;
    if (text) {
      try {
        parsed = JSON.parse(text);
      } catch {
        parsed = undefined;
      }
    }

    if (!response.ok) {
      const errBody = (parsed ?? {}) as ErrorResponsePayload;
      if (response.status === 401 && authMode === 'interviewer') {
        this.setAccessToken(null);
        this.currentUserId = null;
      }
      throw new BackendError(
        errBody.code ?? `HTTP_${response.status}`,
        errBody.message ?? `Request failed with status ${response.status}.`
      );
    }

    return parsed as T;
  }

  // ---------------------------------------------------------------------------
  // Authentication
  // ---------------------------------------------------------------------------
  async getCurrentUser(): Promise<User> {
    const user = await this.request<User>('GET', '/api/v1/auth/me', { auth: 'interviewer' });
    this.currentUserId = user.id;
    return user;
  }

  async login(email: string, password: string): Promise<User> {
    const res = await this.request<AuthResponsePayload>('POST', '/api/v1/auth/login', {
      auth: 'none',
      body: { email, password },
    });
    this.setAccessToken(res.access_token);
    this.currentUserId = res.user.id;
    return res.user;
  }

  async register(email: string, password: string, displayName?: string): Promise<User> {
    const res = await this.request<AuthResponsePayload>('POST', '/api/v1/auth/register', {
      auth: 'none',
      body: {
        email,
        password,
        ...(displayName ? { display_name: displayName } : {}),
      },
    });
    this.setAccessToken(res.access_token);
    this.currentUserId = res.user.id;
    return res.user;
  }

  async signInWithMagicLink(email: string, displayName?: string): Promise<User> {
    const res = await this.request<AuthResponsePayload>('POST', '/api/v1/auth/magic-link', {
      auth: 'none',
      body: {
        email,
        ...(displayName ? { display_name: displayName } : {}),
      },
    });
    this.setAccessToken(res.access_token);
    this.currentUserId = res.user.id;
    return res.user;
  }

  // ---------------------------------------------------------------------------
  // Sessions
  // ---------------------------------------------------------------------------
  async createSession(_actorId: string, input: CreateSessionInput): Promise<InterviewSession> {
    return this.request<InterviewSession>('POST', '/api/v1/sessions', {
      auth: 'interviewer',
      body: input,
    });
  }

  async listSessions(_actorId: string): Promise<SessionSummary[]> {
    return this.request<SessionSummary[]>('GET', '/api/v1/sessions', {
      auth: 'interviewer',
    });
  }

  async getSession(actorId: string, sessionId: string): Promise<InterviewSession> {
    return this.request<InterviewSession>('GET', `/api/v1/sessions/${encodeURIComponent(sessionId)}`, {
      auth: 'actor',
      actorId,
    });
  }

  async updateSession(
    _actorId: string,
    sessionId: string,
    patch: UpdateSessionInput
  ): Promise<InterviewSession> {
    return this.request<InterviewSession>(
      'PATCH',
      `/api/v1/sessions/${encodeURIComponent(sessionId)}`,
      { auth: 'interviewer', body: patch }
    );
  }

  async startSession(_actorId: string, sessionId: string): Promise<InterviewSession> {
    return this.request<InterviewSession>(
      'POST',
      `/api/v1/sessions/${encodeURIComponent(sessionId)}/start`,
      { auth: 'interviewer' }
    );
  }

  async endSession(
    _actorId: string,
    sessionId: string
  ): Promise<{ session: InterviewSession; finalSnapshot: CanvasSnapshot }> {
    return this.request<{ session: InterviewSession; finalSnapshot: CanvasSnapshot }>(
      'POST',
      `/api/v1/sessions/${encodeURIComponent(sessionId)}/end`,
      { auth: 'interviewer' }
    );
  }

  async duplicateSession(_actorId: string, sessionId: string): Promise<InterviewSession> {
    return this.request<InterviewSession>(
      'POST',
      `/api/v1/sessions/${encodeURIComponent(sessionId)}/duplicate`,
      { auth: 'interviewer' }
    );
  }

  async archiveSession(_actorId: string, sessionId: string): Promise<InterviewSession> {
    return this.request<InterviewSession>(
      'POST',
      `/api/v1/sessions/${encodeURIComponent(sessionId)}/archive`,
      { auth: 'interviewer' }
    );
  }

  // ---------------------------------------------------------------------------
  // Guest Links & Candidate Lobby
  // ---------------------------------------------------------------------------
  async createGuestLink(
    _actorId: string,
    sessionId: string,
    options?: CreateGuestLinkInput
  ): Promise<GuestLinkCreated> {
    return this.request<GuestLinkCreated>(
      'POST',
      `/api/v1/sessions/${encodeURIComponent(sessionId)}/guest-links`,
      {
        auth: 'interviewer',
        body: options,
      }
    );
  }

  async revokeGuestLink(_actorId: string, sessionId: string, linkId: string): Promise<void> {
    await this.request<void>(
      'DELETE',
      `/api/v1/sessions/${encodeURIComponent(sessionId)}/guest-links/${encodeURIComponent(linkId)}`,
      { auth: 'interviewer' }
    );
  }

  async inspectGuestToken(token: string): Promise<{
    session_id: string;
    title: string;
    state: InterviewSession['state'];
    joinable: boolean;
    reason?: string;
  }> {
    return this.request('GET', `/api/v1/guest-links/${encodeURIComponent(token)}`, {
      auth: 'none',
    });
  }

  async joinWithGuestToken(
    token: string,
    displayName: string
  ): Promise<{
    session: InterviewSession;
    participant: Participant;
    credentials: CollabCredentials;
  }> {
    const result = await this.request<{
      session: InterviewSession;
      participant: Participant;
      credentials: CollabCredentials;
    }>('POST', `/api/v1/guest-links/${encodeURIComponent(token)}/join`, {
      auth: 'none',
      body: { display_name: displayName },
    });
    this.collabTokensByActor.set(result.participant.id, result.credentials.short_lived_token);
    return result;
  }

  // ---------------------------------------------------------------------------
  // Participants
  // ---------------------------------------------------------------------------
  async removeParticipant(
    _actorId: string,
    sessionId: string,
    participantId: string
  ): Promise<void> {
    await this.request<void>(
      'DELETE',
      `/api/v1/sessions/${encodeURIComponent(sessionId)}/participants/${encodeURIComponent(participantId)}`,
      { auth: 'interviewer' }
    );
  }

  async listParticipants(actorId: string, sessionId: string): Promise<Participant[]> {
    return this.request<Participant[]>(
      'GET',
      `/api/v1/sessions/${encodeURIComponent(sessionId)}/participants`,
      { auth: 'actor', actorId }
    );
  }

  // ---------------------------------------------------------------------------
  // Canvas, Snapshots, Export & Audit
  // ---------------------------------------------------------------------------
  async getCanvasAccess(
    actorId: string,
    sessionId: string
  ): Promise<{
    snapshot: CanvasSnapshot;
    operations: CanvasOperation[];
    credentials: CollabCredentials;
  }> {
    const result = await this.request<{
      snapshot: CanvasSnapshot;
      operations: CanvasOperation[];
      credentials: CollabCredentials;
    }>('GET', `/api/v1/sessions/${encodeURIComponent(sessionId)}/canvas-access`, {
      auth: 'actor',
      actorId,
    });
    this.collabTokensByActor.set(
      result.credentials.participant_id,
      result.credentials.short_lived_token
    );
    return result;
  }

  async exportCanvasJson(actorId: string, sessionId: string): Promise<string> {
    const data = await this.request<unknown>(
      'GET',
      `/api/v1/sessions/${encodeURIComponent(sessionId)}/canvas/export`,
      { auth: 'actor', actorId }
    );
    return JSON.stringify(data, null, 2);
  }

  async getAuditEvents(_actorId: string, sessionId: string): Promise<AuditEvent[]> {
    return this.request<AuditEvent[]>(
      'GET',
      `/api/v1/sessions/${encodeURIComponent(sessionId)}/audit-events`,
      { auth: 'interviewer' }
    );
  }

  // ---------------------------------------------------------------------------
  // Real-time Collaboration Gateway (WebSocket v1 + HTTP operation ack)
  // ---------------------------------------------------------------------------
  private buildWebSocketUrl(sessionId: string, token: string): string {
    const encodedSession = encodeURIComponent(sessionId);
    const encodedToken = encodeURIComponent(token);
    const path = `/api/v1/sessions/${encodedSession}/realtime?token=${encodedToken}`;

    if (this.baseUrl) {
      const wsBase = this.baseUrl.replace(/^http:\/\//i, 'ws://').replace(/^https:\/\//i, 'wss://');
      return `${wsBase}${path}`;
    }

    if (typeof globalThis.location !== 'undefined') {
      const proto = globalThis.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const hostname =
        globalThis.location.hostname === '0.0.0.0' ? '127.0.0.1' : globalThis.location.hostname;
      const port = globalThis.location.port ? `:${globalThis.location.port}` : '';
      return `${proto}//${hostname}${port}${path}`;
    }

    return `ws://localhost:8000${path}`;
  }

  connectRealtime(
    credentials: CollabCredentials,
    onEvent: (event: ServerSocketEvent) => void
  ): RealtimeConnection {
    let simulatedOffline = false;
    let disposed = false;
    let socket: WebSocket | null = null;

    this.collabTokensByActor.set(credentials.participant_id, credentials.short_lived_token);

    const openSocket = () => {
      if (disposed || simulatedOffline) return;
      const url = this.buildWebSocketUrl(credentials.session_id, credentials.short_lived_token);
      const ws = this.wsFactory(url);
      socket = ws;

      ws.onmessage = (evt: MessageEvent) => {
        if (disposed || simulatedOffline) return;
        try {
          const parsed = JSON.parse(String(evt.data)) as ServerSocketEvent;
          onEvent(parsed);
        } catch {
          // ignore malformed frames
        }
      };

      ws.onerror = () => {
        if (disposed || simulatedOffline) return;
        onEvent({
          protocol: 'v1',
          type: 'error',
          code: 'SOCKET_ERROR',
          message: 'Real-time connection error.',
        });
      };
    };

    openSocket();

    return {
      sendOperation: async (
        clientOperationId: string,
        payload: CanvasOpPayload
      ): Promise<CanvasOperation> => {
        if (simulatedOffline) {
          throw new BackendError('OFFLINE', 'Client is currently offline.');
        }
        return this.request<CanvasOperation>(
          'POST',
          `/api/v1/sessions/${encodeURIComponent(credentials.session_id)}/canvas/operations`,
          {
            auth: 'explicit',
            explicitToken: credentials.short_lived_token,
            body: {
              client_operation_id: clientOperationId,
              payload,
            },
          }
        );
      },

      sendPresence: (cursor, selectedIds) => {
        const wsOpen = typeof WebSocket !== 'undefined' ? WebSocket.OPEN : 1;
        if (simulatedOffline || !socket || socket.readyState !== wsOpen) return;
        socket.send(
          JSON.stringify({
            protocol: 'v1',
            type: 'send_presence',
            cursor,
            selected_ids: selectedIds,
          })
        );
      },

      setSimulatedOffline: (offline: boolean) => {
        simulatedOffline = offline;
        if (offline) {
          socket?.close();
          socket = null;
        } else {
          openSocket();
        }
      },

      disconnect: () => {
        disposed = true;
        socket?.close();
        socket = null;
      },
    };
  }
}
