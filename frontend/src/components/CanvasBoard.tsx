import React, { useRef, useState } from 'react';
import type {
  CanvasConnector,
  CanvasNode,
  CanvasOpPayload,
  CanvasState,
  FreehandStroke,
  PresenceState,
  ToolType,
} from '../types/domain';

interface CanvasBoardProps {
  canvas: CanvasState;
  presence: PresenceState[];
  selfParticipantId: string;
  tool: ToolType;
  canEdit: boolean;
  snapToGrid: boolean;
  showCursors: boolean;
  zoom: number;
  pan: { x: number; y: number };
  selectedIds: string[];
  onZoomChange: (zoom: number) => void;
  onPanChange: (pan: { x: number; y: number }) => void;
  onSelect: (ids: string[]) => void;
  onCommit: (payload: CanvasOpPayload) => void;
  onPresence: (cursor: { x: number; y: number } | null, selectedIds: string[]) => void;
}

const GRID = 20;
const snap = (v: number, enabled: boolean) => (enabled ? Math.round(v / GRID) * GRID : v);

function connectorPath(from: CanvasNode, to: CanvasNode, style: CanvasConnector['style']): string {
  const x1 = from.x + from.width / 2;
  const y1 = from.y + from.height / 2;
  const x2 = to.x + to.width / 2;
  const y2 = to.y + to.height / 2;
  if (style === 'elbow') {
    const mx = (x1 + x2) / 2;
    return `M ${x1} ${y1} L ${mx} ${y1} L ${mx} ${y2} L ${x2} ${y2}`;
  }
  if (style === 'curved') {
    const cx = (x1 + x2) / 2;
    const cy = Math.min(y1, y2) - 45;
    return `M ${x1} ${y1} Q ${cx} ${cy} ${x2} ${y2}`;
  }
  return `M ${x1} ${y1} L ${x2} ${y2}`;
}

export const CanvasBoard: React.FC<CanvasBoardProps> = ({
  canvas,
  presence,
  selfParticipantId,
  tool,
  canEdit,
  snapToGrid,
  showCursors,
  zoom,
  pan,
  selectedIds,
  onZoomChange,
  onPanChange,
  onSelect,
  onCommit,
  onPresence,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [draggingNode, setDraggingNode] = useState<{ id: string; ox: number; oy: number } | null>(null);
  const [panning, setPanning] = useState<{ sx: number; sy: number; px: number; py: number } | null>(null);
  const [connectFrom, setConnectFrom] = useState<string | null>(null);
  const [draftStroke, setDraftStroke] = useState<FreehandStroke | null>(null);
  const [editingNodeId, setEditingNodeId] = useState<string | null>(null);

  const toWorld = (clientX: number, clientY: number) => {
    const rect = containerRef.current!.getBoundingClientRect();
    return {
      x: (clientX - rect.left - pan.x) / zoom,
      y: (clientY - rect.top - pan.y) / zoom,
    };
  };

  const handlePointerDown = (e: React.PointerEvent) => {
    const world = toWorld(e.clientX, e.clientY);

    if (tool === 'pan' || e.button === 1) {
      setPanning({ sx: e.clientX, sy: e.clientY, px: pan.x, py: pan.y });
      return;
    }

    if (!canEdit) {
      onSelect([]);
      return;
    }

    if (tool === 'pen' || tool === 'highlighter') {
      setDraftStroke({
        id: `stk_${Date.now()}`,
        tool,
        color: tool === 'pen' ? '#dc2626' : '#facc15',
        width: tool === 'pen' ? 3 : 14,
        opacity: tool === 'pen' ? 1 : 0.4,
        points: [world],
        updatedAt: Date.now(),
        updatedBy: selfParticipantId,
      });
      return;
    }

    if (tool === 'text' || tool === 'sticky') {
      const node: CanvasNode = {
        id: `n_${Date.now()}`,
        kind: tool === 'sticky' ? 'sticky' : 'text',
        componentType: tool === 'sticky' ? 'sticky_note' : 'text',
        category: 'General',
        label: tool === 'sticky' ? 'New sticky note' : 'Label',
        x: snap(world.x, snapToGrid),
        y: snap(world.y, snapToGrid),
        width: tool === 'sticky' ? 180 : 140,
        height: tool === 'sticky' ? 110 : 40,
        fill: tool === 'sticky' ? '#fef3c7' : 'transparent',
        zIndex: 2,
        updatedAt: Date.now(),
        updatedBy: selfParticipantId,
      };
      onCommit({ type: 'upsert_node', node });
      onSelect([node.id]);
      return;
    }

    onSelect([]);
  };

  const handlePointerMove = (e: React.PointerEvent) => {
    const world = toWorld(e.clientX, e.clientY);
    onPresence(world, selectedIds);

    if (panning) {
      onPanChange({
        x: panning.px + (e.clientX - panning.sx),
        y: panning.py + (e.clientY - panning.sy),
      });
      return;
    }

    if (draggingNode && canEdit) {
      const node = canvas.nodes[draggingNode.id];
      if (!node) return;
      onCommit({
        type: 'upsert_node',
        node: {
          ...node,
          x: snap(world.x - draggingNode.ox, snapToGrid),
          y: snap(world.y - draggingNode.oy, snapToGrid),
          updatedAt: Date.now(),
          updatedBy: selfParticipantId,
        },
      });
      return;
    }

    if (draftStroke) {
      setDraftStroke((prev) => (prev ? { ...prev, points: [...prev.points, world] } : null));
    }
  };

  const handlePointerUp = () => {
    setPanning(null);
    setDraggingNode(null);
    if (draftStroke) {
      if (draftStroke.points.length > 1) {
        onCommit({ type: 'add_stroke', stroke: draftStroke });
      }
      setDraftStroke(null);
    }
  };

  const handleWheel = (e: React.WheelEvent) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.08 : 0.92;
    onZoomChange(Math.min(2.5, Math.max(0.25, Number((zoom * factor).toFixed(2)))));
  };

  const handleNodePointerDown = (e: React.PointerEvent, node: CanvasNode) => {
    e.stopPropagation();
    if (tool === 'connector' && canEdit) {
      if (!connectFrom) {
        setConnectFrom(node.id);
      } else if (connectFrom !== node.id) {
        onCommit({
          type: 'upsert_connector',
          connector: {
            id: `c_${Date.now()}`,
            fromNodeId: connectFrom,
            toNodeId: node.id,
            label: 'HTTPS',
            style: 'straight',
            lineStyle: 'solid',
            strokeWidth: 2,
            color: '#475569',
            arrowStart: false,
            arrowEnd: true,
            updatedAt: Date.now(),
            updatedBy: selfParticipantId,
          },
        });
        setConnectFrom(null);
      }
      return;
    }

    const nextSel = e.shiftKey
      ? Array.from(new Set([...selectedIds, node.id]))
      : [node.id];
    onSelect(nextSel);

    if (tool === 'select' && canEdit) {
      const world = toWorld(e.clientX, e.clientY);
      setDraggingNode({ id: node.id, ox: world.x - node.x, oy: world.y - node.y });
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (!canEdit || editingNodeId) return;
    if (e.key === 'Delete' || e.key === 'Backspace') {
      for (const id of selectedIds) {
        if (canvas.nodes[id]) onCommit({ type: 'delete_node', nodeId: id });
        if (canvas.connectors[id]) onCommit({ type: 'delete_connector', connectorId: id });
      }
      onSelect([]);
    }
  };

  return (
    <div
      ref={containerRef}
      tabIndex={0}
      role="application"
      aria-label="System design collaborative canvas"
      onKeyDown={handleKeyDown}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onWheel={handleWheel}
      style={{
        position: 'relative',
        flex: 1,
        overflow: 'hidden',
        backgroundColor: '#f8fafc',
        backgroundImage: 'radial-gradient(#cbd5e1 1px, transparent 1px)',
        backgroundSize: `${GRID * zoom}px ${GRID * zoom}px`,
        backgroundPosition: `${pan.x}px ${pan.y}px`,
        cursor: tool === 'pan' ? 'grab' : tool === 'connector' ? 'crosshair' : 'default',
        outline: 'none',
      }}
    >
      <div
        style={{
          transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
          transformOrigin: '0 0',
          position: 'absolute',
          inset: 0,
        }}
      >
        <svg
          style={{
            position: 'absolute',
            overflow: 'visible',
            width: 1,
            height: 1,
            pointerEvents: 'none',
          }}
        >
          <defs>
            <marker id="arrow-end" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto">
              <path d="M0,0 L0,6 L9,3 z" fill="#475569" />
            </marker>
          </defs>

          {Object.values(canvas.connectors).map((conn) => {
            const from = canvas.nodes[conn.fromNodeId];
            const to = canvas.nodes[conn.toNodeId];
            if (!from || !to) return null;
            const d = connectorPath(from, to, conn.style);
            const mx = (from.x + from.width / 2 + to.x + to.width / 2) / 2;
            const my = (from.y + from.height / 2 + to.y + to.height / 2) / 2;
            const isSelected = selectedIds.includes(conn.id);
            return (
              <g
                key={conn.id}
                style={{ pointerEvents: 'stroke', cursor: 'pointer' }}
                onPointerDown={(e) => {
                  e.stopPropagation();
                  onSelect([conn.id]);
                }}
              >
                <path
                  d={d}
                  fill="none"
                  stroke={isSelected ? '#2563eb' : conn.color}
                  strokeWidth={conn.strokeWidth + (isSelected ? 1 : 0)}
                  strokeDasharray={conn.lineStyle === 'dashed' ? '6 4' : undefined}
                  markerEnd={conn.arrowEnd ? 'url(#arrow-end)' : undefined}
                />
                {conn.label && (
                  <text
                    x={mx}
                    y={my - 6}
                    textAnchor="middle"
                    fontSize={12}
                    fill="#334155"
                    style={{ userSelect: 'none' }}
                  >
                    {conn.label}
                  </text>
                )}
              </g>
            );
          })}

          {[...Object.values(canvas.strokes), ...(draftStroke ? [draftStroke] : [])].map((stk) => {
            const d = stk.points
              .map((pt, idx) => `${idx === 0 ? 'M' : 'L'} ${pt.x} ${pt.y}`)
              .join(' ');
            return (
              <path
                key={stk.id}
                d={d}
                fill="none"
                stroke={stk.color}
                strokeWidth={stk.width}
                strokeOpacity={stk.opacity}
                strokeLinecap="round"
                strokeLinejoin="round"
                style={{ pointerEvents: tool === 'eraser' ? 'stroke' : 'none', cursor: 'pointer' }}
                onPointerDown={(e) => {
                  if (tool === 'eraser' && canEdit) {
                    e.stopPropagation();
                    onCommit({ type: 'delete_stroke', strokeId: stk.id });
                  }
                }}
              />
            );
          })}
        </svg>

        {Object.values(canvas.nodes).map((node) => {
          const isSelected = selectedIds.includes(node.id);
          const remoteSelector = presence.find(
            (p) => p.participant_id !== selfParticipantId && p.selected_ids.includes(node.id)
          );
          return (
            <div
              key={node.id}
              onPointerDown={(e) => handleNodePointerDown(e, node)}
              onDoubleClick={() => canEdit && setEditingNodeId(node.id)}
              style={{
                position: 'absolute',
                left: node.x,
                top: node.y,
                width: node.width,
                minHeight: node.height,
                background: node.fill ?? '#ffffff',
                border: isSelected
                  ? '2px solid #2563eb'
                  : remoteSelector
                    ? `2px solid ${remoteSelector.color}`
                    : node.kind === 'text'
                      ? '1px dashed transparent'
                      : '1.5px solid #94a3b8',
                borderRadius: node.kind === 'sticky' ? 4 : 10,
                padding: '8px 10px',
                boxShadow: node.kind === 'text' ? 'none' : '0 2px 6px rgba(15,23,42,0.06)',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'center',
                userSelect: 'none',
                boxSizing: 'border-box',
              }}
            >
              {remoteSelector && (
                <span
                  style={{
                    position: 'absolute',
                    top: -20,
                    left: 0,
                    background: remoteSelector.color,
                    color: '#fff',
                    fontSize: 10,
                    padding: '1px 6px',
                    borderRadius: 4,
                  }}
                >
                  {remoteSelector.display_name}
                </span>
              )}
              {node.kind === 'component' && (
                <div style={{ fontSize: 10, color: '#64748b', textTransform: 'uppercase' }}>
                  {node.category}
                </div>
              )}
              {editingNodeId === node.id ? (
                <textarea
                  autoFocus
                  defaultValue={node.label}
                  onBlur={(e) => {
                    onCommit({
                      type: 'upsert_node',
                      node: {
                        ...node,
                        label: e.target.value,
                        updatedAt: Date.now(),
                        updatedBy: selfParticipantId,
                      },
                    });
                    setEditingNodeId(null);
                  }}
                  style={{ width: '100%', fontSize: 13, border: 'none', outline: 'none', resize: 'none' }}
                />
              ) : (
                <div style={{ fontSize: 13, fontWeight: 600, color: '#0f172a', whiteSpace: 'pre-wrap' }}>
                  {node.label}
                </div>
              )}
            </div>
          );
        })}

        {showCursors &&
          presence
            .filter((p) => p.participant_id !== selfParticipantId && p.cursor)
            .map((p) => (
              <div
                key={p.participant_id}
                style={{
                  position: 'absolute',
                  left: p.cursor!.x,
                  top: p.cursor!.y,
                  pointerEvents: 'none',
                  zIndex: 999,
                }}
              >
                <div
                  style={{
                    background: p.color,
                    color: '#fff',
                    fontSize: 11,
                    padding: '2px 6px',
                    borderRadius: 4,
                    whiteSpace: 'nowrap',
                  }}
                >
                  {p.display_name} ({p.role})
                </div>
              </div>
            ))}
      </div>
    </div>
  );
};
