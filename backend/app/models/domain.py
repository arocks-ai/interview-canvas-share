from __future__ import annotations

from typing import Annotated, Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, EmailStr, Field

# -----------------------------------------------------------------------------
# Enums / Literals
# -----------------------------------------------------------------------------
SessionState = Literal["draft", "live", "ended", "archived"]
ParticipantRole = Literal["owner", "interviewer", "candidate", "observer"]
GuestLinkRole = Literal["candidate", "observer"]
ConnectionStatus = Literal["connected", "reconnecting", "offline"]
ConnectorStyle = Literal["straight", "elbow", "curved"]
LineStyle = Literal["solid", "dashed"]
SessionTemplate = Literal["blank", "video-streaming"]
NodeKind = Literal["component", "sticky", "text", "shape"]
StrokeTool = Literal["pen", "highlighter"]
AuditAction = Literal[
    "session_created",
    "session_started",
    "session_ended",
    "link_created",
    "link_revoked",
    "permission_changed",
    "participant_removed",
    "canvas_cleared",
]


# -----------------------------------------------------------------------------
# Primitives & Errors
# -----------------------------------------------------------------------------
class Point2D(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x: float
    y: float


class ErrorResponse(BaseModel):
    code: str
    message: str
    correlation_id: Optional[str] = None


# -----------------------------------------------------------------------------
# Core Domain Models
# -----------------------------------------------------------------------------
class User(BaseModel):
    id: str
    email: EmailStr
    display_name: str = Field(max_length=80)
    organization_id: Optional[str] = None
    created_at: str


class InterviewSession(BaseModel):
    id: str
    owner_user_id: str
    title: str = Field(max_length=160)
    prompt: str = Field(max_length=4000)
    state: SessionState
    candidate_editing_enabled: bool
    max_participants: int = Field(ge=1, default=10)
    duration_minutes: int = Field(ge=1, default=45)
    scheduled_at: Optional[str] = None
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    created_at: str
    updated_at: str


class GuestLink(BaseModel):
    id: str
    session_id: str
    token_hash: str
    role_granted: GuestLinkRole
    expires_at: Optional[str] = None
    max_uses: Optional[int] = Field(default=None, ge=1)
    use_count: int = Field(default=0, ge=0)
    revoked_at: Optional[str] = None
    created_at: str


class Participant(BaseModel):
    id: str
    session_id: str
    user_id: Optional[str] = None
    display_name: str = Field(max_length=80)
    role: ParticipantRole
    color: str
    joined_at: str
    left_at: Optional[str] = None


class CollabCredentials(BaseModel):
    session_id: str
    participant_id: str
    role: ParticipantRole
    short_lived_token: str
    expires_at: str


# -----------------------------------------------------------------------------
# Canvas Models
# -----------------------------------------------------------------------------
class CanvasNode(BaseModel):
    id: str
    kind: NodeKind
    componentType: str
    category: str
    label: str = Field(max_length=400)
    description: Optional[str] = Field(default=None, max_length=1000)
    x: float
    y: float
    width: float
    height: float
    fill: Optional[str] = None
    stroke: Optional[str] = None
    zIndex: int
    updatedAt: int
    updatedBy: str


class CanvasConnector(BaseModel):
    id: str
    fromNodeId: str
    toNodeId: str
    label: str = Field(max_length=120)
    style: ConnectorStyle
    lineStyle: LineStyle
    strokeWidth: Literal[1, 2, 3]
    color: str
    arrowStart: bool
    arrowEnd: bool
    updatedAt: int
    updatedBy: str


class FreehandStroke(BaseModel):
    id: str
    tool: StrokeTool
    color: str
    width: float
    opacity: float = Field(ge=0.0, le=1.0)
    points: List[Point2D]
    updatedAt: int
    updatedBy: str


class CanvasState(BaseModel):
    schema_version: int = 1
    nodes: Dict[str, CanvasNode] = Field(default_factory=dict)
    connectors: Dict[str, CanvasConnector] = Field(default_factory=dict)
    strokes: Dict[str, FreehandStroke] = Field(default_factory=dict)


class CanvasSnapshot(BaseModel):
    id: str
    canvas_document_id: str
    operation_cursor: int = Field(ge=0)
    state: CanvasState
    checksum: str
    created_at: str


# -----------------------------------------------------------------------------
# Canvas Operation Payloads (Discriminated Union)
# -----------------------------------------------------------------------------
class UpsertNodePayload(BaseModel):
    type: Literal["upsert_node"]
    node: CanvasNode


class DeleteNodePayload(BaseModel):
    type: Literal["delete_node"]
    nodeId: str


class UpsertConnectorPayload(BaseModel):
    type: Literal["upsert_connector"]
    connector: CanvasConnector


class DeleteConnectorPayload(BaseModel):
    type: Literal["delete_connector"]
    connectorId: str


class AddStrokePayload(BaseModel):
    type: Literal["add_stroke"]
    stroke: FreehandStroke


class DeleteStrokePayload(BaseModel):
    type: Literal["delete_stroke"]
    strokeId: str


class ClearCanvasPayload(BaseModel):
    type: Literal["clear_canvas"]


CanvasOpPayload = Annotated[
    Union[
        UpsertNodePayload,
        DeleteNodePayload,
        UpsertConnectorPayload,
        DeleteConnectorPayload,
        AddStrokePayload,
        DeleteStrokePayload,
        ClearCanvasPayload,
    ],
    Field(discriminator="type"),
]


class CanvasOperation(BaseModel):
    id: str
    canvas_document_id: str
    actor_id: str
    client_operation_id: str
    payload: CanvasOpPayload
    server_received_at: str
    cursor: int = Field(ge=1)


class AuditEvent(BaseModel):
    id: str
    session_id: str
    actor_id: str
    action: AuditAction
    timestamp: str
    metadata: Optional[Dict[str, Any]] = None


# -----------------------------------------------------------------------------
# Real-time WebSocket Protocol (v1)
# -----------------------------------------------------------------------------
class PresenceState(BaseModel):
    participant_id: str
    display_name: str
    role: ParticipantRole
    color: str
    connection_state: ConnectionStatus
    cursor: Optional[Point2D] = None
    selected_ids: List[str] = Field(default_factory=list)


class ClientSendOperationMessage(BaseModel):
    protocol: Literal["v1"] = "v1"
    type: Literal["send_operation"]
    client_operation_id: str = Field(min_length=1)
    payload: CanvasOpPayload


class ClientSendPresenceMessage(BaseModel):
    protocol: Literal["v1"] = "v1"
    type: Literal["send_presence"]
    cursor: Optional[Point2D] = None
    selected_ids: List[str] = Field(default_factory=list)


ClientSocketMessage = Annotated[
    Union[ClientSendOperationMessage, ClientSendPresenceMessage],
    Field(discriminator="type"),
]


class RoomJoinedEvent(BaseModel):
    protocol: Literal["v1"] = "v1"
    type: Literal["room_joined"] = "room_joined"
    session_id: str
    snapshot: CanvasSnapshot
    operations: List[CanvasOperation]
    presence: List[PresenceState]


class DocumentUpdateEvent(BaseModel):
    protocol: Literal["v1"] = "v1"
    type: Literal["document_update"] = "document_update"
    session_id: str
    operation: CanvasOperation


class PresenceUpdateEvent(BaseModel):
    protocol: Literal["v1"] = "v1"
    type: Literal["presence_update"] = "presence_update"
    session_id: str
    presence: List[PresenceState]


class PermissionChangedEvent(BaseModel):
    protocol: Literal["v1"] = "v1"
    type: Literal["permission_changed"] = "permission_changed"
    session_id: str
    candidate_editing_enabled: bool


class SessionEndedEvent(BaseModel):
    protocol: Literal["v1"] = "v1"
    type: Literal["session_ended"] = "session_ended"
    session_id: str
    final_snapshot: CanvasSnapshot


class SocketErrorEvent(BaseModel):
    protocol: Literal["v1"] = "v1"
    type: Literal["error"] = "error"
    code: str
    message: str
    correlation_id: Optional[str] = None


ServerSocketEvent = Annotated[
    Union[
        RoomJoinedEvent,
        DocumentUpdateEvent,
        PresenceUpdateEvent,
        PermissionChangedEvent,
        SessionEndedEvent,
        SocketErrorEvent,
    ],
    Field(discriminator="type"),
]
