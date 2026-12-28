import { useCallback, useEffect, useRef, useState } from 'react';
import { getBackendService, type RealtimeConnection } from '../services/backend';
import { applyOperationToState } from '../services/mockBackend';
import type {
  CanvasOpPayload,
  CanvasState,
  CollabCredentials,
  ConnectionStatus,
  PresenceState,
} from '../types/domain';

interface QueuedOp {
  clientOpId: string;
  payload: CanvasOpPayload;
}

interface HistoryEntry {
  forward: CanvasOpPayload;
  inverse: CanvasOpPayload;
}

export function useCollabSession(
  credentials: CollabCredentials | null,
  initialCanvas?: CanvasState
) {
  const [canvas, setCanvas] = useState<CanvasState>(
    initialCanvas ?? {
      schema_version: 1,
      nodes: {},
      connectors: {},
      strokes: {},
    }
  );
  const [presence, setPresence] = useState<PresenceState[]>([]);
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>('connected');
  const [editingEnabled, setEditingEnabled] = useState(true);
  const [sessionEnded, setSessionEnded] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const connRef = useRef<RealtimeConnection | null>(null);
  const offlineQueueRef = useRef<QueuedOp[]>([]);
  const undoStackRef = useRef<HistoryEntry[]>([]);
  const redoStackRef = useRef<HistoryEntry[]>([]);
  const canvasRef = useRef<CanvasState>(canvas);
  canvasRef.current = canvas;

  useEffect(() => {
    if (!credentials) return;
    const backend = getBackendService();

    const conn = backend.connectRealtime(credentials, (event) => {
      switch (event.type) {
        case 'room_joined': {
          let state = event.snapshot.state;
          for (const op of event.operations) {
            state = applyOperationToState(state, op.payload);
          }
          setCanvas(state);
          setPresence(event.presence);
          setConnectionStatus('connected');
          break;
        }
        case 'document_update': {
          setCanvas((prev) => applyOperationToState(prev, event.operation.payload));
          break;
        }
        case 'presence_update': {
          setPresence(event.presence);
          break;
        }
        case 'permission_changed': {
          setEditingEnabled(event.candidate_editing_enabled);
          break;
        }
        case 'session_ended': {
          setSessionEnded(true);
          setEditingEnabled(false);
          setCanvas(event.final_snapshot.state);
          break;
        }
        case 'error': {
          setErrorBanner(event.message);
          if (event.code === 'SOCKET_ERROR') {
            setConnectionStatus('offline');
            void backend
              .getCanvasAccess(credentials.participant_id, credentials.session_id)
              .then(({ snapshot, operations }) => {
                let authoritative = snapshot.state;
                for (const op of operations) {
                  authoritative = applyOperationToState(authoritative, op.payload);
                }
                setCanvas(authoritative);
              })
              .catch(() => {
                // Keep existing error banner if fallback also fails
              });
          }
          break;
        }
      }
    });

    connRef.current = conn;
    return () => {
      conn.disconnect();
      connRef.current = null;
    };
  }, [credentials]);

  const computeInverse = (state: CanvasState, payload: CanvasOpPayload): CanvasOpPayload | null => {
    if (payload.type === 'upsert_node') {
      const prev = state.nodes[payload.node.id];
      return prev ? { type: 'upsert_node', node: prev } : { type: 'delete_node', nodeId: payload.node.id };
    }
    if (payload.type === 'delete_node') {
      const prev = state.nodes[payload.nodeId];
      return prev ? { type: 'upsert_node', node: prev } : null;
    }
    if (payload.type === 'upsert_connector') {
      const prev = state.connectors[payload.connector.id];
      return prev
        ? { type: 'upsert_connector', connector: prev }
        : { type: 'delete_connector', connectorId: payload.connector.id };
    }
    if (payload.type === 'delete_connector') {
      const prev = state.connectors[payload.connectorId];
      return prev ? { type: 'upsert_connector', connector: prev } : null;
    }
    if (payload.type === 'add_stroke') {
      return { type: 'delete_stroke', strokeId: payload.stroke.id };
    }
    if (payload.type === 'delete_stroke') {
      const prev = state.strokes[payload.strokeId];
      return prev ? { type: 'add_stroke', stroke: prev } : null;
    }
    return null;
  };

  const commitOperation = useCallback(
    async (payload: CanvasOpPayload, recordHistory = true) => {
      if (!connRef.current) return;
      const clientOpId = `cop_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;

      if (recordHistory) {
        const inverse = computeInverse(canvasRef.current, payload);
        if (inverse) {
          undoStackRef.current.push({ forward: payload, inverse });
          redoStackRef.current = [];
        }
      }

      setCanvas((prev) => applyOperationToState(prev, payload));

      if (connectionStatus === 'offline') {
        offlineQueueRef.current.push({ clientOpId, payload });
        return;
      }

      try {
        setErrorBanner(null);
        await connRef.current.sendOperation(clientOpId, payload);
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Operation rejected.';
        setErrorBanner(message);
        if (credentials) {
          const { snapshot, operations } = await getBackendService().getCanvasAccess(
            credentials.participant_id,
            credentials.session_id
          );
          let authoritative = snapshot.state;
          for (const op of operations) authoritative = applyOperationToState(authoritative, op.payload);
          setCanvas(authoritative);
        }
      }
    },
    [connectionStatus, credentials]
  );

  const undo = useCallback(async () => {
    const entry = undoStackRef.current.pop();
    if (!entry) return;
    redoStackRef.current.push(entry);
    await commitOperation(entry.inverse, false);
  }, [commitOperation]);

  const redo = useCallback(async () => {
    const entry = redoStackRef.current.pop();
    if (!entry) return;
    undoStackRef.current.push(entry);
    await commitOperation(entry.forward, false);
  }, [commitOperation]);

  const toggleSimulatedOffline = useCallback(async () => {
    if (!connRef.current) return;
    if (connectionStatus === 'connected') {
      setConnectionStatus('offline');
      connRef.current.setSimulatedOffline(true);
    } else {
      setConnectionStatus('reconnecting');
      connRef.current.setSimulatedOffline(false);
      const queued = [...offlineQueueRef.current];
      offlineQueueRef.current = [];
      for (const item of queued) {
        try {
          await connRef.current.sendOperation(item.clientOpId, item.payload);
        } catch (err) {
          setErrorBanner(
            err instanceof Error
              ? `Could not merge offline change: ${err.message}`
              : 'Offline change rejected.'
          );
        }
      }
      setConnectionStatus('connected');
    }
  }, [connectionStatus]);

  const updatePresence = useCallback(
    (cursor: { x: number; y: number } | null, selectedIds: string[]) => {
      connRef.current?.sendPresence(cursor, selectedIds);
    },
    []
  );

  return {
    canvas,
    presence,
    connectionStatus,
    editingEnabled,
    sessionEnded,
    errorBanner,
    clearError: () => setErrorBanner(null),
    commitOperation,
    undo,
    redo,
    canUndo: undoStackRef.current.length > 0,
    canRedo: redoStackRef.current.length > 0,
    toggleSimulatedOffline,
    updatePresence,
  };
}
