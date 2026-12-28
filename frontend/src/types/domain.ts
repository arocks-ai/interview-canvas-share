export type SessionState = 'draft' | 'live' | 'ended' | 'archived';
export type ParticipantRole = 'owner' | 'interviewer' | 'candidate' | 'observer';
export type ConnectionStatus = 'connected' | 'reconnecting' | 'offline';
export type ConnectorStyle = 'straight' | 'elbow' | 'curved';
export type LineStyle = 'solid' | 'dashed';
export type ToolType =
  | 'select'
  | 'pan'
  | 'pen'
  | 'highlighter'
  | 'eraser'
  | 'text'
  | 'sticky'
  | 'connector';

export interface User {
  id: string;
  email: string;
  display_name: string;
  organization_id: string | null;
  created_at: string;
}

export interface InterviewSession {
  id: string;
  owner_user_id: string;
  title: string;
  prompt: string;
  state: SessionState;
  candidate_editing_enabled: boolean;
  max_participants: number;
  duration_minutes: number;
  scheduled_at: string | null;
  started_at: string | null;
  ended_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface GuestLink {
  id: string;
  session_id: string;
  token_hash: string;
  role_granted: Extract<ParticipantRole, 'candidate' | 'observer'>;
  expires_at: string | null;
  max_uses: number | null;
  use_count: number;
  revoked_at: string | null;
  created_at: string;
}

export interface GuestLinkCreated {
  link: GuestLink;
  raw_token: string; // Returned once on creation; never stored in plaintext
  url: string;
}

export interface Participant {
  id: string;
  session_id: string;
  user_id: string | null;
  display_name: string;
  role: ParticipantRole;
  color: string;
  joined_at: string;
  left_at: string | null;
}

export interface CanvasNode {
  id: string;
  kind: 'component' | 'sticky' | 'text' | 'shape';
  componentType: string;
  category: string;
  label: string;
  description?: string;
  x: number;
  y: number;
  width: number;
  height: number;
  fill?: string;
  stroke?: string;
  zIndex: number;
  updatedAt: number;
  updatedBy: string;
}

export interface CanvasConnector {
  id: string;
  fromNodeId: string;
  toNodeId: string;
  label: string;
  style: ConnectorStyle;
  lineStyle: LineStyle;
  strokeWidth: 1 | 2 | 3;
  color: string;
  arrowStart: boolean;
  arrowEnd: boolean;
  updatedAt: number;
  updatedBy: string;
}

export interface FreehandStroke {
  id: string;
  tool: 'pen' | 'highlighter';
  color: string;
  width: number;
  opacity: number;
  points: Array<{ x: number; y: number }>;
  updatedAt: number;
  updatedBy: string;
}

export interface CanvasState {
  schema_version: number;
  nodes: Record<string, CanvasNode>;
  connectors: Record<string, CanvasConnector>;
  strokes: Record<string, FreehandStroke>;
}

export interface CanvasSnapshot {
  id: string;
  canvas_document_id: string;
  operation_cursor: number;
  state: CanvasState;
  checksum: string;
  created_at: string;
}

export type CanvasOpPayload =
  | { type: 'upsert_node'; node: CanvasNode }
  | { type: 'delete_node'; nodeId: string }
  | { type: 'upsert_connector'; connector: CanvasConnector }
  | { type: 'delete_connector'; connectorId: string }
  | { type: 'add_stroke'; stroke: FreehandStroke }
  | { type: 'delete_stroke'; strokeId: string }
  | { type: 'clear_canvas' };

export interface CanvasOperation {
  id: string;
  canvas_document_id: string;
  actor_id: string;
  client_operation_id: string;
  payload: CanvasOpPayload;
  server_received_at: string;
  cursor: number;
}

export interface PresenceState {
  participant_id: string;
  display_name: string;
  role: ParticipantRole;
  color: string;
  connection_state: ConnectionStatus;
  cursor: { x: number; y: number } | null;
  selected_ids: string[];
}

export interface AuditEvent {
  id: string;
  session_id: string;
  actor_id: string;
  action:
    | 'session_created'
    | 'session_started'
    | 'session_ended'
    | 'link_created'
    | 'link_revoked'
    | 'permission_changed'
    | 'participant_removed'
    | 'canvas_cleared';
  timestamp: string;
  metadata?: Record<string, unknown>;
}

export interface CollabCredentials {
  session_id: string;
  participant_id: string;
  role: ParticipantRole;
  short_lived_token: string;
  expires_at: string;
}

export type ServerSocketEvent =
  | {
      protocol: 'v1';
      type: 'room_joined';
      session_id: string;
      snapshot: CanvasSnapshot;
      operations: CanvasOperation[];
      presence: PresenceState[];
    }
  | {
      protocol: 'v1';
      type: 'document_update';
      session_id: string;
      operation: CanvasOperation;
    }
  | {
      protocol: 'v1';
      type: 'presence_update';
      session_id: string;
      presence: PresenceState[];
    }
  | {
      protocol: 'v1';
      type: 'permission_changed';
      session_id: string;
      candidate_editing_enabled: boolean;
    }
  | {
      protocol: 'v1';
      type: 'session_ended';
      session_id: string;
      final_snapshot: CanvasSnapshot;
    }
  | {
      protocol: 'v1';
      type: 'error';
      code: string;
      message: string;
      correlation_id?: string;
    };
