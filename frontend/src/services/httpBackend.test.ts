import { describe, expect, it, vi } from 'vitest';
import { HttpBackendService } from './httpBackend';
import { getBackendService } from './backend';
import type { CollabCredentials, ServerSocketEvent } from '../types/domain';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('HttpBackendService', () => {
  it('is the default backend returned by getBackendService()', () => {
    expect(getBackendService()).toBeInstanceOf(HttpBackendService);
  });

  it('authenticates via login, stores bearer token, and sends Authorization header', async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ url, init });
      if (url.endsWith('/api/v1/auth/login')) {
        return jsonResponse({
          user: {
            id: 'usr_owner_1',
            email: 'sarah.miller@company.com',
            display_name: 'Sarah Miller',
            organization_id: 'org_1',
            created_at: '2026-01-01T00:00:00Z',
          },
          access_token: 'jwt_owner_token',
        });
      }
      if (url.endsWith('/api/v1/sessions')) {
        return jsonResponse([]);
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    const svc = new HttpBackendService({
      baseUrl: 'http://localhost:8000',
      fetchImpl: fetchMock as unknown as typeof fetch,
      persistToken: false,
    });

    const user = await svc.login('sarah.miller@company.com', 'demo1234!');
    expect(user.id).toBe('usr_owner_1');
    expect(svc.getAccessToken()).toBe('jwt_owner_token');

    await svc.listSessions(user.id);
    const listHeaders = calls[1].init?.headers as Record<string, string>;
    expect(listHeaders['Authorization']).toBe('Bearer jwt_owner_token');
  });

  it('uses guest collab token for guest-scoped calls even when an interviewer is signed in', async () => {
    const authHeaders: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const headers = (init?.headers ?? {}) as Record<string, string>;
      authHeaders.push(headers['Authorization'] ?? '');

      if (url.endsWith('/api/v1/auth/login')) {
        return jsonResponse({
          user: {
            id: 'usr_owner_1',
            email: 'sarah.miller@company.com',
            display_name: 'Sarah Miller',
            organization_id: 'org_1',
            created_at: '2026-01-01T00:00:00Z',
          },
          access_token: 'jwt_owner',
        });
      }
      if (url.includes('/api/v1/guest-links/') && url.endsWith('/join')) {
        return jsonResponse(
          {
            session: { id: 'ses_1', title: 'Interview' },
            participant: { id: 'guest_99', session_id: 'ses_1', role: 'candidate' },
            credentials: {
              session_id: 'ses_1',
              participant_id: 'guest_99',
              role: 'candidate',
              short_lived_token: 'ctok_guest_99',
              expires_at: '2026-01-01T01:00:00Z',
            },
          },
          201
        );
      }
      if (url.endsWith('/api/v1/sessions/ses_1/canvas/export')) {
        return jsonResponse({
          exported_at: '2026-01-01T00:00:00Z',
          session: { id: 'ses_1', title: 'Interview', state: 'live' },
          canvas: { schema_version: 1, nodes: {}, connectors: {}, strokes: {} },
        });
      }
      return jsonResponse({}, 200);
    });

    const svc = new HttpBackendService({
      baseUrl: 'http://localhost:8000',
      fetchImpl: fetchMock as unknown as typeof fetch,
      persistToken: false,
    });

    await svc.login('sarah.miller@company.com', 'demo1234!');
    const joined = await svc.joinWithGuestToken('a'.repeat(32), 'Alex');
    const exported = await svc.exportCanvasJson(joined.participant.id, 'ses_1');

    expect(JSON.parse(exported).session.id).toBe('ses_1');
    expect(authHeaders).toEqual(['', '', 'Bearer ctok_guest_99']);
  });

  it('maps API ErrorResponse payloads into BackendError instances', async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse({ code: 'EDITING_LOCKED', message: 'Candidate editing is currently locked.' }, 403)
    );

    const svc = new HttpBackendService({
      baseUrl: 'http://localhost:8000',
      fetchImpl: fetchMock as unknown as typeof fetch,
      persistToken: false,
    });

    await expect(svc.getSession('guest_1', 'ses_1')).rejects.toMatchObject({
      name: 'BackendError',
      code: 'EDITING_LOCKED',
      message: 'Candidate editing is currently locked.',
    });
  });

  it('connects WebSocket realtime, receives events, sends presence, and submits operations', async () => {
    const sentFrames: string[] = [];
    let capturedUrl = '';
    const fakeWs = {
      readyState: 1,
      onmessage: null as ((evt: MessageEvent) => void) | null,
      onerror: null as (() => void) | null,
      send: (data: string) => sentFrames.push(data),
      close: vi.fn(),
    };

    const fetchMock = vi.fn(async () =>
      jsonResponse({
        id: 'op_1',
        canvas_document_id: 'doc_ses_1',
        actor_id: 'guest_1',
        client_operation_id: 'cop_1',
        payload: { type: 'delete_node', nodeId: 'n_1' },
        server_received_at: '2026-01-01T00:00:00Z',
        cursor: 1,
      })
    );

    const svc = new HttpBackendService({
      baseUrl: 'http://localhost:8000',
      fetchImpl: fetchMock as unknown as typeof fetch,
      webSocketFactory: (url) => {
        capturedUrl = url;
        return fakeWs as unknown as WebSocket;
      },
      persistToken: false,
    });

    const creds: CollabCredentials = {
      session_id: 'ses_1',
      participant_id: 'guest_1',
      role: 'candidate',
      short_lived_token: 'ctok_live',
      expires_at: '2026-01-01T01:00:00Z',
    };

    const events: ServerSocketEvent[] = [];
    const conn = svc.connectRealtime(creds, (e) => events.push(e));

    expect(capturedUrl).toBe('ws://localhost:8000/api/v1/sessions/ses_1/realtime?token=ctok_live');

    fakeWs.onmessage?.({
      data: JSON.stringify({
        protocol: 'v1',
        type: 'permission_changed',
        session_id: 'ses_1',
        candidate_editing_enabled: false,
      }),
    } as MessageEvent);
    expect(events).toHaveLength(1);
    expect(events[0].type).toBe('permission_changed');

    conn.sendPresence({ x: 42, y: 84 }, ['n_1']);
    expect(JSON.parse(sentFrames[0])).toEqual({
      protocol: 'v1',
      type: 'send_presence',
      cursor: { x: 42, y: 84 },
      selected_ids: ['n_1'],
    });

    const op = await conn.sendOperation('cop_1', { type: 'delete_node', nodeId: 'n_1' });
    expect(op.cursor).toBe(1);

    conn.disconnect();
    expect(fakeWs.close).toHaveBeenCalled();
  });

  it('rewrites 0.0.0.0 browser location to 127.0.0.1 for WebSocket connections', () => {
    let capturedUrl = '';
    const originalLocation = globalThis.location;
    Object.defineProperty(globalThis, 'location', {
      configurable: true,
      value: { protocol: 'http:', hostname: '0.0.0.0', port: '8001', host: '0.0.0.0:8001' },
    });

    try {
      const svc = new HttpBackendService({
        baseUrl: '',
        webSocketFactory: (url) => {
          capturedUrl = url;
          return {
            readyState: 1,
            onmessage: null,
            onerror: null,
            send: vi.fn(),
            close: vi.fn(),
          } as unknown as WebSocket;
        },
        persistToken: false,
      });

      const conn = svc.connectRealtime(
        {
          session_id: 'ses_demo_video',
          participant_id: 'part_1',
          role: 'owner',
          short_lived_token: 'ctok_abc',
          expires_at: '2026-01-01T01:00:00Z',
        },
        () => {}
      );
      expect(capturedUrl).toBe(
        'ws://127.0.0.1:8001/api/v1/sessions/ses_demo_video/realtime?token=ctok_abc'
      );
      conn.disconnect();
    } finally {
      Object.defineProperty(globalThis, 'location', {
        configurable: true,
        value: originalLocation,
      });
    }
  });
});
