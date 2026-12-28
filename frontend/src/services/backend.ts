import type {
  AuditEvent,
  CanvasOpPayload,
  CanvasOperation,
  CanvasSnapshot,
  CollabCredentials,
  GuestLink,
  GuestLinkCreated,
  InterviewSession,
  Participant,
  ServerSocketEvent,
  User,
} from '../types/domain';
import { HttpBackendService } from './httpBackend';

export interface CreateSessionInput {
  title: string;
  prompt: string;
  duration_minutes?: number;
  max_participants?: number;
  template?: 'blank' | 'video-streaming';
}

export interface UpdateSessionInput {
  title?: string;
  prompt?: string;
  candidate_editing_enabled?: boolean;
  state?: InterviewSession['state'];
}

export interface CreateGuestLinkInput {
  role_granted?: 'candidate' | 'observer';
  expires_in_minutes?: number | null;
  max_uses?: number | null;
  rotate_existing?: boolean;
}

export interface SessionSummary extends InterviewSession {
  participant_names: string[];
  active_link: GuestLink | null;
}

export interface RealtimeConnection {
  sendOperation(clientOperationId: string, payload: CanvasOpPayload): Promise<CanvasOperation>;
  sendPresence(cursor: { x: number; y: number } | null, selectedIds: string[]): void;
  setSimulatedOffline(offline: boolean): void;
  disconnect(): void;
}

export interface IBackendService {
  // Authentication
  getCurrentUser(): Promise<User>;
  login?(email: string, password: string): Promise<User>;
  register?(email: string, password: string, displayName?: string): Promise<User>;
  signInWithMagicLink(email: string, displayName?: string): Promise<User>;
  signOut?(): void;

  // Sessions (Section 12 REST API)
  createSession(actorId: string, input: CreateSessionInput): Promise<InterviewSession>;
  listSessions(actorId: string): Promise<SessionSummary[]>;
  getSession(actorId: string, sessionId: string): Promise<InterviewSession>;
  updateSession(
    actorId: string,
    sessionId: string,
    patch: UpdateSessionInput
  ): Promise<InterviewSession>;
  startSession(actorId: string, sessionId: string): Promise<InterviewSession>;
  endSession(
    actorId: string,
    sessionId: string
  ): Promise<{ session: InterviewSession; finalSnapshot: CanvasSnapshot }>;
  duplicateSession(actorId: string, sessionId: string): Promise<InterviewSession>;
  archiveSession(actorId: string, sessionId: string): Promise<InterviewSession>;

  // Guest Links & Lobby
  createGuestLink(
    actorId: string,
    sessionId: string,
    options?: CreateGuestLinkInput
  ): Promise<GuestLinkCreated>;
  revokeGuestLink(actorId: string, sessionId: string, linkId: string): Promise<void>;
  inspectGuestToken(token: string): Promise<{
    session_id: string;
    title: string;
    state: InterviewSession['state'];
    joinable: boolean;
    reason?: string;
  }>;
  joinWithGuestToken(
    token: string,
    displayName: string
  ): Promise<{
    session: InterviewSession;
    participant: Participant;
    credentials: CollabCredentials;
  }>;
  removeParticipant(actorId: string, sessionId: string, participantId: string): Promise<void>;
  listParticipants(actorId: string, sessionId: string): Promise<Participant[]>;

  // Canvas & Snapshots
  getCanvasAccess(
    actorId: string,
    sessionId: string
  ): Promise<{
    snapshot: CanvasSnapshot;
    operations: CanvasOperation[];
    credentials: CollabCredentials;
  }>;
  exportCanvasJson(actorId: string, sessionId: string): Promise<string>;
  getAuditEvents(actorId: string, sessionId: string): Promise<AuditEvent[]>;

  // Real-time Collaboration Gateway (WebSocket abstraction)
  connectRealtime(
    credentials: CollabCredentials,
    onEvent: (event: ServerSocketEvent) => void
  ): RealtimeConnection;
}

let singleton: IBackendService | null = null;

export function getBackendService(): IBackendService {
  if (!singleton) {
    singleton = new HttpBackendService();
  }
  return singleton;
}

export function setBackendService(service: IBackendService): void {
  singleton = service;
}
