import type {
  AuditEvent,
  CanvasNode,
  CanvasOpPayload,
  CanvasOperation,
  CanvasSnapshot,
  CanvasState,
  CollabCredentials,
  GuestLink,
  GuestLinkCreated,
  InterviewSession,
  Participant,
  ParticipantRole,
  PresenceState,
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

const STORAGE_KEY = 'sysdesign_live_mock_db_v1';
const PARTICIPANT_COLORS = ['#2563eb', '#9333ea', '#d97706', '#059669', '#dc2626', '#0891b2'];

interface StoredDatabase {
  users: Record<string, User>;
  sessions: Record<string, InterviewSession>;
  links: Record<string, GuestLink>;
  participants: Record<string, Participant>;
  snapshots: Record<string, CanvasSnapshot[]>; // keyed by session_id
  operations: Record<string, CanvasOperation[]>; // keyed by session_id
  audit: AuditEvent[];
}

export class BackendError extends Error {
  constructor(
    public readonly code: string,
    message: string
  ) {
    super(message);
    this.name = 'BackendError';
  }
}

function uid(prefix: string): string {
  const rand = Math.random().toString(36).slice(2, 10);
  return `${prefix}_${Date.now().toString(36)}_${rand}`;
}

function generateHighEntropyToken(): string {
  const bytes = new Uint8Array(16); // 128 bits
  if (typeof globalThis.crypto?.getRandomValues === 'function') {
    globalThis.crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256);
  }
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

async function hashToken(raw: string): Promise<string> {
  if (typeof globalThis.crypto?.subtle?.digest === 'function') {
    const encoded = new TextEncoder().encode(raw);
    const buf = await globalThis.crypto.subtle.digest('SHA-256', encoded);
    return Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, '0')).join('');
  }
  let h = 2166136261;
  for (let i = 0; i < raw.length; i++) {
    h ^= raw.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return `fnv1a_${(h >>> 0).toString(16)}`;
}

export function sanitizeText(input: string, maxLen = 2000): string {
  return input
    .replace(/[<>]/g, (c) => (c === '<' ? '&lt;' : '&gt;'))
    .trim()
    .slice(0, maxLen);
}

function createEmptyCanvas(): CanvasState {
  return { schema_version: 1, nodes: {}, connectors: {}, strokes: {} };
}

function createVideoStreamingTemplate(actorId: string): CanvasState {
  const now = Date.now();
  const makeNode = (
    id: string,
    componentType: string,
    category: string,
    label: string,
    x: number,
    y: number,
    width = 148,
    height = 74,
    kind: CanvasNode['kind'] = 'component',
    fill?: string
  ): CanvasNode => ({
    id,
    kind,
    componentType,
    category,
    label,
    x,
    y,
    width,
    height,
    fill,
    zIndex: 1,
    updatedAt: now,
    updatedBy: actorId,
  });

  const nodes: Record<string, CanvasNode> = {
    n_client: makeNode('n_client', 'browser_mobile', 'Network', 'Mobile & Web Clients', 60, 220),
    n_cdn: makeNode('n_cdn', 'cdn', 'Network', 'CDN (Edge Delivery)', 260, 100),
    n_lb: makeNode('n_lb', 'load_balancer', 'Network', 'Global Load Balancer', 260, 260),
    n_gw: makeNode('n_gw', 'api_gateway', 'Network', 'API Gateway', 460, 260),
    n_upload: makeNode('n_upload', 'service', 'General', 'Video Upload Service', 670, 120),
    n_queue: makeNode('n_queue', 'queue', 'Messaging', 'Ingestion Queue (Kafka)', 880, 120),
    n_worker: makeNode('n_worker', 'worker', 'Compute', 'Transcoding Workers', 1090, 120),
    n_s3_raw: makeNode('n_s3_raw', 'object_storage', 'Data', 'Raw Video S3', 1300, 120),
    n_play: makeNode('n_play', 'service', 'General', 'Playback Service', 670, 320),
    n_cache: makeNode('n_cache', 'cache', 'Data', 'Redis Cache', 900, 380),
    n_db: makeNode('n_db', 'relational_db', 'Data', 'Metadata DB (Postgres)', 670, 470),
    n_note: makeNode(
      'n_note',
      'sticky_note',
      'General',
      'Requirements:\n• 50M DAU\n• <200ms playback\n• Adaptive bitrate',
      60,
      400,
      210,
      120,
      'sticky',
      '#fef3c7'
    ),
  };

  return {
    schema_version: 1,
    nodes,
    connectors: {
      c1: {
        id: 'c1',
        fromNodeId: 'n_client',
        toNodeId: 'n_cdn',
        label: 'HLS/DASH',
        style: 'straight',
        lineStyle: 'solid',
        strokeWidth: 2,
        color: '#475569',
        arrowStart: false,
        arrowEnd: true,
        updatedAt: now,
        updatedBy: actorId,
      },
      c2: {
        id: 'c2',
        fromNodeId: 'n_client',
        toNodeId: 'n_lb',
        label: 'HTTPS',
        style: 'straight',
        lineStyle: 'solid',
        strokeWidth: 2,
        color: '#475569',
        arrowStart: false,
        arrowEnd: true,
        updatedAt: now,
        updatedBy: actorId,
      },
      c3: {
        id: 'c3',
        fromNodeId: 'n_lb',
        toNodeId: 'n_gw',
        label: '',
        style: 'straight',
        lineStyle: 'solid',
        strokeWidth: 2,
        color: '#475569',
        arrowStart: false,
        arrowEnd: true,
        updatedAt: now,
        updatedBy: actorId,
      },
      c4: {
        id: 'c4',
        fromNodeId: 'n_gw',
        toNodeId: 'n_upload',
        label: 'Upload',
        style: 'elbow',
        lineStyle: 'solid',
        strokeWidth: 2,
        color: '#475569',
        arrowStart: false,
        arrowEnd: true,
        updatedAt: now,
        updatedBy: actorId,
      },
      c5: {
        id: 'c5',
        fromNodeId: 'n_upload',
        toNodeId: 'n_queue',
        label: 'Events',
        style: 'straight',
        lineStyle: 'solid',
        strokeWidth: 2,
        color: '#475569',
        arrowStart: false,
        arrowEnd: true,
        updatedAt: now,
        updatedBy: actorId,
      },
      c6: {
        id: 'c6',
        fromNodeId: 'n_queue',
        toNodeId: 'n_worker',
        label: 'Jobs',
        style: 'straight',
        lineStyle: 'solid',
        strokeWidth: 2,
        color: '#475569',
        arrowStart: false,
        arrowEnd: true,
        updatedAt: now,
        updatedBy: actorId,
      },
      c7: {
        id: 'c7',
        fromNodeId: 'n_worker',
        toNodeId: 'n_s3_raw',
        label: 'Chunks',
        style: 'straight',
        lineStyle: 'solid',
        strokeWidth: 2,
        color: '#475569',
        arrowStart: false,
        arrowEnd: true,
        updatedAt: now,
        updatedBy: actorId,
      },
      c8: {
        id: 'c8',
        fromNodeId: 'n_gw',
        toNodeId: 'n_play',
        label: 'Playback',
        style: 'elbow',
        lineStyle: 'solid',
        strokeWidth: 2,
        color: '#475569',
        arrowStart: false,
        arrowEnd: true,
        updatedAt: now,
        updatedBy: actorId,
      },
      c9: {
        id: 'c9',
        fromNodeId: 'n_play',
        toNodeId: 'n_cache',
        label: 'Cache Read',
        style: 'curved',
        lineStyle: 'dashed',
        strokeWidth: 2,
        color: '#475569',
        arrowStart: false,
        arrowEnd: true,
        updatedAt: now,
        updatedBy: actorId,
      },
      c10: {
        id: 'c10',
        fromNodeId: 'n_play',
        toNodeId: 'n_db',
        label: 'Metadata',
        style: 'straight',
        lineStyle: 'solid',
        strokeWidth: 2,
        color: '#475569',
        arrowStart: false,
        arrowEnd: true,
        updatedAt: now,
        updatedBy: actorId,
      },
    },
    strokes: {},
  };
}

export function applyOperationToState(state: CanvasState, payload: CanvasOpPayload): CanvasState {
  const next: CanvasState = {
    schema_version: state.schema_version,
    nodes: { ...state.nodes },
    connectors: { ...state.connectors },
    strokes: { ...state.strokes },
  };

  switch (payload.type) {
    case 'upsert_node': {
      const existing = next.nodes[payload.node.id];
      if (!existing || payload.node.updatedAt >= existing.updatedAt) {
        next.nodes[payload.node.id] = {
          ...payload.node,
          label: sanitizeText(payload.node.label, 400),
          description: payload.node.description
            ? sanitizeText(payload.node.description, 1000)
            : undefined,
        };
      }
      break;
    }
    case 'delete_node': {
      delete next.nodes[payload.nodeId];
      for (const [cid, conn] of Object.entries(next.connectors)) {
        if (conn.fromNodeId === payload.nodeId || conn.toNodeId === payload.nodeId) {
          delete next.connectors[cid];
        }
      }
      break;
    }
    case 'upsert_connector': {
      const existing = next.connectors[payload.connector.id];
      if (!existing || payload.connector.updatedAt >= existing.updatedAt) {
        next.connectors[payload.connector.id] = {
          ...payload.connector,
          label: sanitizeText(payload.connector.label, 120),
        };
      }
      break;
    }
    case 'delete_connector': {
      delete next.connectors[payload.connectorId];
      break;
    }
    case 'add_stroke': {
      next.strokes[payload.stroke.id] = payload.stroke;
      break;
    }
    case 'delete_stroke': {
      delete next.strokes[payload.strokeId];
      break;
    }
    case 'clear_canvas': {
      next.nodes = {};
      next.connectors = {};
      next.strokes = {};
      break;
    }
  }
  return next;
}

interface RoomSubscriber {
  participantId: string;
  role: ParticipantRole;
  offline: boolean;
  onEvent: (event: ServerSocketEvent) => void;
}

export class MockBackendService implements IBackendService {
  private db: StoredDatabase;
  private subscribers = new Map<string, Map<string, RoomSubscriber>>();
  private presenceByRoom = new Map<string, Map<string, PresenceState>>();
  private collabTokens = new Map<string, CollabCredentials>();
  private useStorage: boolean;

  constructor(options?: { persist?: boolean }) {
    this.useStorage = options?.persist ?? typeof globalThis.localStorage !== 'undefined';
    this.db = this.loadDb();
    this.seedIfEmpty();
  }

  private loadDb(): StoredDatabase {
    if (this.useStorage) {
      const raw = globalThis.localStorage.getItem(STORAGE_KEY);
      if (raw) {
        try {
          return JSON.parse(raw) as StoredDatabase;
        } catch {
          // fall through to clean db
        }
      }
    }
    return {
      users: {},
      sessions: {},
      links: {},
      participants: {},
      snapshots: {},
      operations: {},
      audit: [],
    };
  }

  private saveDb(): void {
    if (this.useStorage) {
      globalThis.localStorage.setItem(STORAGE_KEY, JSON.stringify(this.db));
    }
  }

  private seedIfEmpty(): void {
    if (Object.keys(this.db.users).length > 0) return;
    const now = new Date().toISOString();
    const owner: User = {
      id: 'usr_owner_1',
      email: 'sarah.miller@company.com',
      display_name: 'Sarah Miller',
      organization_id: 'org_1',
      created_at: now,
    };
    this.db.users[owner.id] = owner;

    const sessionId = 'ses_demo_video';
    this.db.sessions[sessionId] = {
      id: sessionId,
      owner_user_id: owner.id,
      title: 'Live Interview: Alex Chen — Design a Scalable Video Streaming Platform',
      prompt:
        'Design a scalable video streaming platform (e.g., YouTube / Netflix).\n\nFunctional: Video upload, global playback, transcoding.\nNon-Functional: Low latency (<200ms), high availability, 50M DAU, 100TB/day storage.',
      state: 'live',
      candidate_editing_enabled: true,
      max_participants: 10,
      duration_minutes: 45,
      scheduled_at: now,
      started_at: now,
      ended_at: null,
      created_at: now,
      updated_at: now,
    };

    const ownerParticipant: Participant = {
      id: 'part_owner_demo',
      session_id: sessionId,
      user_id: owner.id,
      display_name: owner.display_name,
      role: 'owner',
      color: PARTICIPANT_COLORS[1],
      joined_at: now,
      left_at: null,
    };
    this.db.participants[ownerParticipant.id] = ownerParticipant;

    const initialState = createVideoStreamingTemplate(ownerParticipant.id);
    this.db.snapshots[sessionId] = [
      {
        id: 'snap_demo_0',
        canvas_document_id: `doc_${sessionId}`,
        operation_cursor: 0,
        state: initialState,
        checksum: 'seed_v1',
        created_at: now,
      },
    ];
    this.db.operations[sessionId] = [];
    this.saveDb();
  }

  private recordAudit(
    sessionId: string,
    actorId: string,
    action: AuditEvent['action'],
    metadata?: Record<string, unknown>
  ): void {
    this.db.audit.push({
      id: uid('aud'),
      session_id: sessionId,
      actor_id: actorId,
      action,
      timestamp: new Date().toISOString(),
      metadata,
    });
  }

  private getParticipantForActor(sessionId: string, actorId: string): Participant | null {
    return (
      Object.values(this.db.participants).find(
        (p) => p.session_id === sessionId && (p.id === actorId || p.user_id === actorId) && !p.left_at
      ) ?? null
    );
  }

  private assertOwner(sessionId: string, actorId: string): InterviewSession {
    const session = this.db.sessions[sessionId];
    if (!session) throw new BackendError('SESSION_NOT_FOUND', 'Session does not exist.');
    if (session.owner_user_id !== actorId) {
      throw new BackendError('FORBIDDEN', 'Only the session owner can perform this action.');
    }
    return session;
  }

  private computeCurrentState(sessionId: string): {
    snapshot: CanvasSnapshot;
    operations: CanvasOperation[];
    state: CanvasState;
  } {
    const snaps = this.db.snapshots[sessionId] ?? [];
    const latestSnapshot = snaps[snaps.length - 1];
    const ops = (this.db.operations[sessionId] ?? []).filter(
      (op) => op.cursor > latestSnapshot.operation_cursor
    );
    let state = latestSnapshot.state;
    for (const op of ops) {
      state = applyOperationToState(state, op.payload);
    }
    return { snapshot: latestSnapshot, operations: ops, state };
  }

  private createSnapshot(sessionId: string): CanvasSnapshot {
    const { state } = this.computeCurrentState(sessionId);
    const allOps = this.db.operations[sessionId] ?? [];
    const cursor = allOps.length > 0 ? allOps[allOps.length - 1].cursor : 0;
    const snap: CanvasSnapshot = {
      id: uid('snap'),
      canvas_document_id: `doc_${sessionId}`,
      operation_cursor: cursor,
      state,
      checksum: `chk_${cursor}_${Object.keys(state.nodes).length}`,
      created_at: new Date().toISOString(),
    };
    this.db.snapshots[sessionId] = [...(this.db.snapshots[sessionId] ?? []), snap];
    return snap;
  }

  private broadcast(sessionId: string, event: ServerSocketEvent): void {
    const room = this.subscribers.get(sessionId);
    if (!room) return;
    for (const sub of room.values()) {
      if (!sub.offline) {
        sub.onEvent(event);
      }
    }
  }

  async getCurrentUser(): Promise<User> {
    return Object.values(this.db.users)[0];
  }

  async signInWithMagicLink(email: string, displayName?: string): Promise<User> {
    const existing = Object.values(this.db.users).find((u) => u.email === email);
    if (existing) return existing;
    const user: User = {
      id: uid('usr'),
      email: sanitizeText(email, 160),
      display_name: sanitizeText(displayName || email.split('@')[0], 80),
      organization_id: 'org_1',
      created_at: new Date().toISOString(),
    };
    this.db.users[user.id] = user;
    this.saveDb();
    return user;
  }

  async createSession(actorId: string, input: CreateSessionInput): Promise<InterviewSession> {
    const user = this.db.users[actorId];
    if (!user) throw new BackendError('UNAUTHORIZED', 'Authenticated interviewer required.');
    const now = new Date().toISOString();
    const session: InterviewSession = {
      id: uid('ses'),
      owner_user_id: actorId,
      title: sanitizeText(input.title || 'Untitled System Design Interview', 160),
      prompt: sanitizeText(input.prompt || '', 4000),
      state: 'draft',
      candidate_editing_enabled: true,
      max_participants: input.max_participants ?? 10,
      duration_minutes: input.duration_minutes ?? 45,
      scheduled_at: null,
      started_at: null,
      ended_at: null,
      created_at: now,
      updated_at: now,
    };
    this.db.sessions[session.id] = session;

    const ownerPart: Participant = {
      id: uid('part'),
      session_id: session.id,
      user_id: actorId,
      display_name: user.display_name,
      role: 'owner',
      color: PARTICIPANT_COLORS[1],
      joined_at: now,
      left_at: null,
    };
    this.db.participants[ownerPart.id] = ownerPart;

    const initialState =
      input.template === 'video-streaming'
        ? createVideoStreamingTemplate(ownerPart.id)
        : createEmptyCanvas();

    this.db.snapshots[session.id] = [
      {
        id: uid('snap'),
        canvas_document_id: `doc_${session.id}`,
        operation_cursor: 0,
        state: initialState,
        checksum: 'init',
        created_at: now,
      },
    ];
    this.db.operations[session.id] = [];
    this.recordAudit(session.id, actorId, 'session_created');
    this.saveDb();
    return session;
  }

  async listSessions(actorId: string): Promise<SessionSummary[]> {
    return Object.values(this.db.sessions)
      .filter((s) => s.owner_user_id === actorId)
      .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
      .map((s) => {
        const participant_names = Object.values(this.db.participants)
          .filter((p) => p.session_id === s.id && !p.left_at)
          .map((p) => p.display_name);
        const active_link =
          Object.values(this.db.links).find((l) => l.session_id === s.id && !l.revoked_at) ?? null;
        return { ...s, participant_names, active_link };
      });
  }

  async getSession(actorId: string, sessionId: string): Promise<InterviewSession> {
    const session = this.db.sessions[sessionId];
    if (!session) throw new BackendError('SESSION_NOT_FOUND', 'Session not found.');
    const participant = this.getParticipantForActor(sessionId, actorId);
    if (!participant && session.owner_user_id !== actorId) {
      throw new BackendError('FORBIDDEN', 'You do not have access to this session.');
    }
    return session;
  }

  async updateSession(
    actorId: string,
    sessionId: string,
    patch: UpdateSessionInput
  ): Promise<InterviewSession> {
    const session = this.assertOwner(sessionId, actorId);
    const prevEditing = session.candidate_editing_enabled;
    const updated: InterviewSession = {
      ...session,
      title: patch.title !== undefined ? sanitizeText(patch.title, 160) : session.title,
      prompt: patch.prompt !== undefined ? sanitizeText(patch.prompt, 4000) : session.prompt,
      candidate_editing_enabled:
        patch.candidate_editing_enabled ?? session.candidate_editing_enabled,
      state: patch.state ?? session.state,
      updated_at: new Date().toISOString(),
    };
    this.db.sessions[sessionId] = updated;

    if (prevEditing !== updated.candidate_editing_enabled) {
      this.recordAudit(sessionId, actorId, 'permission_changed', {
        candidate_editing_enabled: updated.candidate_editing_enabled,
      });
      this.broadcast(sessionId, {
        protocol: 'v1',
        type: 'permission_changed',
        session_id: sessionId,
        candidate_editing_enabled: updated.candidate_editing_enabled,
      });
    }
    this.saveDb();
    return updated;
  }

  async startSession(actorId: string, sessionId: string): Promise<InterviewSession> {
    const session = this.assertOwner(sessionId, actorId);
    const now = new Date().toISOString();
    session.state = 'live';
    session.started_at = session.started_at ?? now;
    session.updated_at = now;
    this.recordAudit(sessionId, actorId, 'session_started');
    this.saveDb();
    return { ...session };
  }

  async endSession(
    actorId: string,
    sessionId: string
  ): Promise<{ session: InterviewSession; finalSnapshot: CanvasSnapshot }> {
    const session = this.assertOwner(sessionId, actorId);
    const now = new Date().toISOString();
    session.state = 'ended';
    session.candidate_editing_enabled = false;
    session.ended_at = now;
    session.updated_at = now;
    const finalSnapshot = this.createSnapshot(sessionId);
    this.recordAudit(sessionId, actorId, 'session_ended', { snapshot_id: finalSnapshot.id });
    this.broadcast(sessionId, {
      protocol: 'v1',
      type: 'session_ended',
      session_id: sessionId,
      final_snapshot: finalSnapshot,
    });
    this.saveDb();
    return { session: { ...session }, finalSnapshot };
  }

  async duplicateSession(actorId: string, sessionId: string): Promise<InterviewSession> {
    const source = this.assertOwner(sessionId, actorId);
    const { state } = this.computeCurrentState(sessionId);
    const copy = await this.createSession(actorId, {
      title: `${source.title} (Copy)`,
      prompt: source.prompt,
      duration_minutes: source.duration_minutes,
      max_participants: source.max_participants,
    });
    this.db.snapshots[copy.id][0].state = JSON.parse(JSON.stringify(state)) as CanvasState;
    this.saveDb();
    return copy;
  }

  async archiveSession(actorId: string, sessionId: string): Promise<InterviewSession> {
    const session = this.assertOwner(sessionId, actorId);
    session.state = 'archived';
    session.updated_at = new Date().toISOString();
    this.saveDb();
    return { ...session };
  }

  async createGuestLink(
    actorId: string,
    sessionId: string,
    options?: CreateGuestLinkInput
  ): Promise<GuestLinkCreated> {
    this.assertOwner(sessionId, actorId);
    const now = new Date();

    if (options?.rotate_existing !== false) {
      for (const link of Object.values(this.db.links)) {
        if (link.session_id === sessionId && !link.revoked_at) {
          link.revoked_at = now.toISOString();
        }
      }
    }

    const raw_token = generateHighEntropyToken();
    const token_hash = await hashToken(raw_token);
    const link: GuestLink = {
      id: uid('lnk'),
      session_id: sessionId,
      token_hash,
      role_granted: options?.role_granted ?? 'candidate',
      expires_at: options?.expires_in_minutes
        ? new Date(now.getTime() + options.expires_in_minutes * 60_000).toISOString()
        : null,
      max_uses: options?.max_uses ?? null,
      use_count: 0,
      revoked_at: null,
      created_at: now.toISOString(),
    };
    this.db.links[link.id] = link;
    this.recordAudit(sessionId, actorId, 'link_created', { link_id: link.id });
    this.saveDb();

    return {
      link,
      raw_token,
      url: `https://sysdesign.live/join/${raw_token}`,
    };
  }

  async revokeGuestLink(actorId: string, sessionId: string, linkId: string): Promise<void> {
    this.assertOwner(sessionId, actorId);
    const link = this.db.links[linkId];
    if (!link || link.session_id !== sessionId) {
      throw new BackendError('LINK_NOT_FOUND', 'Guest link not found.');
    }
    link.revoked_at = new Date().toISOString();
    this.recordAudit(sessionId, actorId, 'link_revoked', { link_id: linkId });
    this.saveDb();
  }

  private async resolveLink(rawToken: string): Promise<{ link: GuestLink; session: InterviewSession }> {
    const hash = await hashToken(rawToken);
    const link = Object.values(this.db.links).find((l) => l.token_hash === hash);
    if (!link) throw new BackendError('INVALID_TOKEN', 'This invite link is invalid.');
    if (link.revoked_at) throw new BackendError('LINK_REVOKED', 'This invite link has been revoked.');
    if (link.expires_at && new Date(link.expires_at).getTime() < Date.now()) {
      throw new BackendError('LINK_EXPIRED', 'This invite link has expired.');
    }
    if (link.max_uses !== null && link.use_count >= link.max_uses) {
      throw new BackendError('LINK_MAX_USES', 'This invite link has reached its usage limit.');
    }
    const session = this.db.sessions[link.session_id];
    if (!session || session.state === 'archived') {
      throw new BackendError('SESSION_UNAVAILABLE', 'This interview session is no longer available.');
    }
    if (session.state === 'ended') {
      throw new BackendError('SESSION_ENDED', 'This interview session has already ended.');
    }
    const activeCount = Object.values(this.db.participants).filter(
      (p) => p.session_id === session.id && !p.left_at
    ).length;
    if (activeCount >= session.max_participants) {
      throw new BackendError('SESSION_FULL', 'This session has reached its maximum capacity.');
    }
    return { link, session };
  }

  async inspectGuestToken(token: string) {
    try {
      const { session } = await this.resolveLink(token);
      return {
        session_id: session.id,
        title: session.title,
        state: session.state,
        joinable: true,
      };
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Unable to validate link.';
      return {
        session_id: '',
        title: 'Interview Session',
        state: 'ended' as const,
        joinable: false,
        reason: message,
      };
    }
  }

  async joinWithGuestToken(token: string, displayName: string) {
    const cleanName = sanitizeText(displayName, 60);
    if (!cleanName) throw new BackendError('INVALID_NAME', 'Display name is required.');
    const { link, session } = await this.resolveLink(token);
    link.use_count += 1;

    const existingCount = Object.values(this.db.participants).filter(
      (p) => p.session_id === session.id
    ).length;
    const participant: Participant = {
      id: uid('guest'),
      session_id: session.id,
      user_id: null,
      display_name: cleanName,
      role: link.role_granted,
      color: PARTICIPANT_COLORS[existingCount % PARTICIPANT_COLORS.length],
      joined_at: new Date().toISOString(),
      left_at: null,
    };
    this.db.participants[participant.id] = participant;

    const credentials: CollabCredentials = {
      session_id: session.id,
      participant_id: participant.id,
      role: participant.role,
      short_lived_token: uid('ctok'),
      expires_at: new Date(Date.now() + 3600_000).toISOString(),
    };
    this.collabTokens.set(credentials.short_lived_token, credentials);
    this.saveDb();
    return { session, participant, credentials };
  }

  async removeParticipant(actorId: string, sessionId: string, participantId: string): Promise<void> {
    this.assertOwner(sessionId, actorId);
    const p = this.db.participants[participantId];
    if (!p || p.session_id !== sessionId) {
      throw new BackendError('PARTICIPANT_NOT_FOUND', 'Participant not found.');
    }
    p.left_at = new Date().toISOString();
    this.subscribers.get(sessionId)?.delete(participantId);
    this.presenceByRoom.get(sessionId)?.delete(participantId);
    this.recordAudit(sessionId, actorId, 'participant_removed', { participant_id: participantId });
    this.saveDb();
  }

  async listParticipants(actorId: string, sessionId: string): Promise<Participant[]> {
    await this.getSession(actorId, sessionId);
    return Object.values(this.db.participants).filter(
      (p) => p.session_id === sessionId && !p.left_at
    );
  }

  async getCanvasAccess(actorId: string, sessionId: string) {
    const session = await this.getSession(actorId, sessionId);
    const participant = this.getParticipantForActor(sessionId, actorId);
    if (!participant) {
      throw new BackendError('FORBIDDEN', 'Participant not authorized for this canvas.');
    }
    const { snapshot, operations } = this.computeCurrentState(sessionId);
    const credentials: CollabCredentials = {
      session_id: session.id,
      participant_id: participant.id,
      role: participant.role,
      short_lived_token: uid('ctok'),
      expires_at: new Date(Date.now() + 3600_000).toISOString(),
    };
    this.collabTokens.set(credentials.short_lived_token, credentials);
    return { snapshot, operations, credentials };
  }

  async exportCanvasJson(actorId: string, sessionId: string): Promise<string> {
    const session = await this.getSession(actorId, sessionId);
    const { state } = this.computeCurrentState(sessionId);
    return JSON.stringify(
      {
        exported_at: new Date().toISOString(),
        session: { id: session.id, title: session.title, state: session.state },
        canvas: state,
      },
      null,
      2
    );
  }

  async getAuditEvents(actorId: string, sessionId: string): Promise<AuditEvent[]> {
    this.assertOwner(sessionId, actorId);
    return this.db.audit.filter((e) => e.session_id === sessionId);
  }

  connectRealtime(
    credentials: CollabCredentials,
    onEvent: (event: ServerSocketEvent) => void
  ): RealtimeConnection {
    const verified = this.collabTokens.get(credentials.short_lived_token);
    if (!verified || verified.session_id !== credentials.session_id) {
      throw new BackendError('UNAUTHORIZED_SOCKET', 'Invalid collaboration credentials.');
    }

    const { session_id, participant_id, role } = verified;
    const participant = this.db.participants[participant_id];
    if (!participant || participant.left_at) {
      throw new BackendError('FORBIDDEN', 'Participant is no longer active in this session.');
    }

    if (!this.subscribers.has(session_id)) this.subscribers.set(session_id, new Map());
    if (!this.presenceByRoom.has(session_id)) this.presenceByRoom.set(session_id, new Map());

    const subscriber: RoomSubscriber = {
      participantId: participant_id,
      role,
      offline: false,
      onEvent,
    };
    this.subscribers.get(session_id)!.set(participant_id, subscriber);

    const presenceMap = this.presenceByRoom.get(session_id)!;
    presenceMap.set(participant_id, {
      participant_id,
      display_name: participant.display_name,
      role,
      color: participant.color,
      connection_state: 'connected',
      cursor: null,
      selected_ids: [],
    });

    const { snapshot, operations } = this.computeCurrentState(session_id);
    onEvent({
      protocol: 'v1',
      type: 'room_joined',
      session_id,
      snapshot,
      operations,
      presence: Array.from(presenceMap.values()),
    });

    this.broadcast(session_id, {
      protocol: 'v1',
      type: 'presence_update',
      session_id,
      presence: Array.from(presenceMap.values()),
    });

    return {
      sendOperation: async (clientOperationId: string, payload: CanvasOpPayload) => {
        if (subscriber.offline) {
          throw new BackendError('OFFLINE', 'Client is currently offline.');
        }

        const session = this.db.sessions[session_id];
        const activeParticipant = this.db.participants[participant_id];
        if (!session || !activeParticipant || activeParticipant.left_at) {
          throw new BackendError('FORBIDDEN', 'Not authorized to edit this session.');
        }
        if (role === 'observer') {
          throw new BackendError('READ_ONLY', 'Observers cannot edit the canvas.');
        }
        if (session.state === 'ended' || session.state === 'archived') {
          throw new BackendError('SESSION_ENDED', 'Session has ended and is read-only.');
        }
        if (role === 'candidate' && !session.candidate_editing_enabled) {
          throw new BackendError('EDITING_LOCKED', 'Candidate editing is currently locked.');
        }
        if (payload.type === 'clear_canvas' && role !== 'owner') {
          throw new BackendError('FORBIDDEN', 'Only the owner can clear the canvas.');
        }

        const roomOps = this.db.operations[session_id] ?? [];
        const duplicate = roomOps.find((o) => o.client_operation_id === clientOperationId);
        if (duplicate) return duplicate;

        if (payload.type === 'clear_canvas') {
          this.createSnapshot(session_id);
          this.recordAudit(session_id, participant_id, 'canvas_cleared');
        }

        const nextCursor = roomOps.length > 0 ? roomOps[roomOps.length - 1].cursor + 1 : 1;
        const operation: CanvasOperation = {
          id: uid('op'),
          canvas_document_id: `doc_${session_id}`,
          actor_id: participant_id,
          client_operation_id: clientOperationId,
          payload,
          server_received_at: new Date().toISOString(),
          cursor: nextCursor,
        };

        roomOps.push(operation);
        this.db.operations[session_id] = roomOps;
        session.updated_at = operation.server_received_at;

        if (nextCursor % 25 === 0) {
          this.createSnapshot(session_id);
        }

        this.saveDb();
        this.broadcast(session_id, {
          protocol: 'v1',
          type: 'document_update',
          session_id,
          operation,
        });
        return operation;
      },

      sendPresence: (cursor, selectedIds) => {
        if (subscriber.offline) return;
        const current = presenceMap.get(participant_id);
        if (!current) return;
        presenceMap.set(participant_id, {
          ...current,
          cursor,
          selected_ids: selectedIds,
        });
        this.broadcast(session_id, {
          protocol: 'v1',
          type: 'presence_update',
          session_id,
          presence: Array.from(presenceMap.values()),
        });
      },

      setSimulatedOffline: (offline: boolean) => {
        subscriber.offline = offline;
        const current = presenceMap.get(participant_id);
        if (current) {
          presenceMap.set(participant_id, {
            ...current,
            connection_state: offline ? 'offline' : 'connected',
          });
        }
        if (!offline) {
          const latest = this.computeCurrentState(session_id);
          onEvent({
            protocol: 'v1',
            type: 'room_joined',
            session_id,
            snapshot: latest.snapshot,
            operations: latest.operations,
            presence: Array.from(presenceMap.values()),
          });
        }
      },

      disconnect: () => {
        this.subscribers.get(session_id)?.delete(participant_id);
        presenceMap.delete(participant_id);
        this.broadcast(session_id, {
          protocol: 'v1',
          type: 'presence_update',
          session_id,
          presence: Array.from(presenceMap.values()),
        });
      },
    };
  }
}
