import React, { useState } from 'react';
import { PALETTE_CATEGORIES, PALETTE_ITEMS, type PaletteItem } from '../data/palette';
import { getBackendService } from '../services/backend';
import { useCollabSession } from '../state/useCollabSession';
import type { CanvasState, CollabCredentials, InterviewSession, ToolType } from '../types/domain';
import { CanvasBoard } from './CanvasBoard';

interface WorkspaceViewProps {
  session: InterviewSession;
  credentials: CollabCredentials;
  actorId: string;
  initialCanvas?: CanvasState;
  onBackToDashboard: () => void;
  onOpenGuestLink: (token: string) => void;
}

export const WorkspaceView: React.FC<WorkspaceViewProps> = ({
  session: initialSession,
  credentials,
  actorId,
  initialCanvas,
  onBackToDashboard,
  onOpenGuestLink,
}) => {
  const [session, setSession] = useState(initialSession);
  const [tool, setTool] = useState<ToolType>('select');
  const [zoom, setZoom] = useState(0.85);
  const [pan, setPan] = useState({ x: 40, y: 40 });
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [snapToGrid, setSnapToGrid] = useState(true);
  const [showCursors, setShowCursors] = useState(true);
  const [shareToken, setShareToken] = useState<string | null>(null);
  const [shareLinkId, setShareLinkId] = useState<string | null>(null);

  const collab = useCollabSession(credentials, initialCanvas);
  const isOwner = credentials.role === 'owner';
  const canEdit =
    !collab.sessionEnded &&
    session.state !== 'ended' &&
    credentials.role !== 'observer' &&
    (credentials.role !== 'candidate' || collab.editingEnabled);

  const addPaletteItem = (item: PaletteItem) => {
    if (!canEdit) return;
    const id = `n_${Date.now()}`;
    collab.commitOperation({
      type: 'upsert_node',
      node: {
        id,
        kind: item.kind ?? 'component',
        componentType: item.componentType,
        category: item.category,
        label: item.label,
        x: Math.round((240 - pan.x) / zoom),
        y: Math.round((160 - pan.y) / zoom),
        width: item.defaultWidth,
        height: item.defaultHeight,
        fill: item.kind === 'sticky' ? '#fef3c7' : '#ffffff',
        zIndex: 1,
        updatedAt: Date.now(),
        updatedBy: credentials.participant_id,
      },
    });
    setSelectedIds([id]);
  };

  const handleGenerateLink = async () => {
    const created = await getBackendService().createGuestLink(actorId, session.id);
    setShareToken(created.raw_token);
    setShareLinkId(created.link.id);
  };

  const handleRevokeLink = async () => {
    if (!shareLinkId) return;
    await getBackendService().revokeGuestLink(actorId, session.id, shareLinkId);
    setShareToken(null);
    setShareLinkId(null);
  };

  const handleToggleLock = async () => {
    const updated = await getBackendService().updateSession(actorId, session.id, {
      candidate_editing_enabled: !session.candidate_editing_enabled,
    });
    setSession(updated);
  };

  const handleEndInterview = async () => {
    if (!window.confirm('End this interview? The canvas will become read-only for candidates.')) {
      return;
    }
    const { session: ended } = await getBackendService().endSession(actorId, session.id);
    setSession(ended);
  };

  const handleExportJson = async () => {
    const json = await getBackendService().exportCanvasJson(actorId, session.id);
    const blob = new Blob([json], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${session.id}-canvas.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const selectedNode = selectedIds.length === 1 ? collab.canvas.nodes[selectedIds[0]] : null;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100vh', fontFamily: 'Inter, sans-serif' }}>
      <header
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '10px 16px',
          borderBottom: '1px solid #e2e8f0',
          background: '#ffffff',
          gap: 12,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <button onClick={onBackToDashboard}>← Dashboard</button>
          <strong>{session.title}</strong>
          <span
            style={{
              fontSize: 12,
              padding: '2px 8px',
              borderRadius: 999,
              background: session.state === 'live' ? '#dcfce7' : '#e2e8f0',
              color: session.state === 'live' ? '#166534' : '#334155',
            }}
          >
            {session.state.toUpperCase()}
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          {isOwner && (
            <>
              {shareToken ? (
                <>
                  <button
                    onClick={() => {
                      const joinUrl = `${window.location.origin}/join/${shareToken}`;
                      void navigator.clipboard?.writeText(joinUrl);
                    }}
                    title="Copy shareable candidate invite URL"
                  >
                    Copy Invite Link
                  </button>
                  <button onClick={() => onOpenGuestLink(shareToken)}>Preview Candidate Lobby</button>
                  <button onClick={handleRevokeLink}>Revoke Link</button>
                </>
              ) : (
                <button onClick={handleGenerateLink}>Create Candidate Link</button>
              )}
              <button onClick={handleToggleLock}>
                Candidate Editing: {session.candidate_editing_enabled ? 'UNLOCKED' : 'LOCKED'}
              </button>
              {session.state !== 'ended' && (
                <button
                  onClick={handleEndInterview}
                  style={{ background: '#dc2626', color: '#fff', border: 'none', padding: '6px 12px', borderRadius: 6 }}
                >
                  End Interview
                </button>
              )}
            </>
          )}
          <button onClick={handleExportJson}>Export JSON</button>
        </div>
      </header>

      {collab.errorBanner && (
        <div style={{ background: '#fee2e2', color: '#991b1b', padding: '6px 16px', fontSize: 13 }}>
          {collab.errorBanner}{' '}
          <button onClick={collab.clearError} style={{ marginLeft: 8 }}>
            Dismiss
          </button>
        </div>
      )}

      <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
        <aside style={{ width: 250, borderRight: '1px solid #e2e8f0', overflowY: 'auto', padding: 12, background: '#fff' }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 14 }}>
            {(['select', 'pan', 'connector', 'pen', 'highlighter', 'eraser', 'text', 'sticky'] as ToolType[]).map(
              (t) => (
                <button
                  key={t}
                  aria-label={`Tool ${t}`}
                  onClick={() => setTool(t)}
                  style={{
                    padding: '6px 8px',
                    fontSize: 12,
                    borderRadius: 6,
                    border: tool === t ? '2px solid #2563eb' : '1px solid #cbd5e1',
                    background: tool === t ? '#eff6ff' : '#fff',
                  }}
                >
                  {t}
                </button>
              )
            )}
          </div>

          {PALETTE_CATEGORIES.map((category) => (
            <div key={category} style={{ marginBottom: 12 }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: '#64748b', marginBottom: 6 }}>
                {category.toUpperCase()}
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
                {PALETTE_ITEMS.filter((i) => i.category === category).map((item) => (
                  <button
                    key={item.componentType}
                    disabled={!canEdit}
                    onClick={() => addPaletteItem(item)}
                    style={{
                      fontSize: 11,
                      padding: '6px 4px',
                      border: '1px solid #e2e8f0',
                      borderRadius: 6,
                      background: '#f8fafc',
                      cursor: canEdit ? 'pointer' : 'not-allowed',
                    }}
                  >
                    <div>{item.glyph}</div>
                    <div>{item.label}</div>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </aside>

        <CanvasBoard
          canvas={collab.canvas}
          presence={collab.presence}
          selfParticipantId={credentials.participant_id}
          tool={tool}
          canEdit={canEdit}
          snapToGrid={snapToGrid}
          showCursors={showCursors}
          zoom={zoom}
          pan={pan}
          selectedIds={selectedIds}
          onZoomChange={setZoom}
          onPanChange={setPan}
          onSelect={setSelectedIds}
          onCommit={(op) => void collab.commitOperation(op)}
          onPresence={collab.updatePresence}
        />

        <aside style={{ width: 290, borderLeft: '1px solid #e2e8f0', padding: 14, overflowY: 'auto', background: '#fff' }}>
          <h3 style={{ marginTop: 0, fontSize: 14 }}>Interview Prompt</h3>
          <p style={{ fontSize: 13, color: '#334155', whiteSpace: 'pre-wrap' }}>
            {session.prompt || 'No prompt configured.'}
          </p>

          <hr style={{ margin: '14px 0', borderColor: '#e2e8f0' }} />

          <h3 style={{ fontSize: 14 }}>Participants ({collab.presence.length})</h3>
          <ul style={{ listStyle: 'none', padding: 0, margin: 0, fontSize: 13 }}>
            {collab.presence.map((p) => (
              <li key={p.participant_id} style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                <span style={{ width: 10, height: 10, borderRadius: '50%', background: p.color }} />
                <span>
                  {p.display_name} ({p.role})
                </span>
              </li>
            ))}
          </ul>

          {selectedNode && (
            <>
              <hr style={{ margin: '14px 0', borderColor: '#e2e8f0' }} />
              <h3 style={{ fontSize: 14 }}>Selected Element</h3>
              <label style={{ display: 'block', fontSize: 12, marginBottom: 4 }}>Label</label>
              <input
                disabled={!canEdit}
                value={selectedNode.label}
                onChange={(e) =>
                  void collab.commitOperation({
                    type: 'upsert_node',
                    node: {
                      ...selectedNode,
                      label: e.target.value,
                      updatedAt: Date.now(),
                      updatedBy: credentials.participant_id,
                    },
                  })
                }
                style={{ width: '100%', padding: 6, marginBottom: 8 }}
              />
              {canEdit && (
                <button
                  onClick={() => {
                    void collab.commitOperation({ type: 'delete_node', nodeId: selectedNode.id });
                    setSelectedIds([]);
                  }}
                >
                  Delete Element
                </button>
              )}
            </>
          )}
        </aside>
      </div>

      <footer
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          padding: '6px 16px',
          borderTop: '1px solid #e2e8f0',
          background: '#ffffff',
          fontSize: 12,
        }}
      >
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <button onClick={() => setZoom((z) => Math.max(0.25, Number((z - 0.1).toFixed(2))))}>-</button>
          <span>{Math.round(zoom * 100)}%</span>
          <button onClick={() => setZoom((z) => Math.min(2.5, Number((z + 0.1).toFixed(2))))}>+</button>
          <button onClick={() => { setZoom(0.85); setPan({ x: 40, y: 40 }); }}>Reset View</button>
          <button onClick={() => void collab.undo()} disabled={!collab.canUndo}>Undo</button>
          <button onClick={() => void collab.redo()} disabled={!collab.canRedo}>Redo</button>
          <label>
            <input type="checkbox" checked={snapToGrid} onChange={(e) => setSnapToGrid(e.target.checked)} /> Snap
          </label>
          <label>
            <input type="checkbox" checked={showCursors} onChange={(e) => setShowCursors(e.target.checked)} /> Cursors
          </label>
        </div>

        <button onClick={() => void collab.toggleSimulatedOffline()}>
          Status: {collab.connectionStatus.toUpperCase()} (Click to simulate offline/reconnect)
        </button>
      </footer>
    </div>
  );
};
