import { beforeEach, describe, expect, it } from 'vitest';
import { MockBackendService } from './mockBackend';
import type { CanvasNode, ServerSocketEvent } from '../types/domain';

function makeNode(id: string, label: string, updatedBy: string, updatedAt = Date.now()): CanvasNode {
  return {
    id,
    kind: 'component',
    componentType: 'service',
    category: 'General',
    label,
    x: 100,
    y: 100,
    width: 150,
    height: 72,
    zIndex: 1,
    updatedAt,
    updatedBy,
  };
}

describe('MockBackendService — MVP v1.0 Acceptance Criteria', () => {
  let backend: MockBackendService;
  let ownerId: string;

  beforeEach(async () => {
    backend = new MockBackendService({ persist: false });
    const owner = await backend.getCurrentUser();
    ownerId = owner.id;
  });

  it('creates a session, generates a hashed high-entropy link, and allows a guest candidate to join', async () => {
    const session = await backend.createSession(ownerId, {
      title: 'Design URL Shortener',
      prompt: 'Handle 10k RPS',
    });
    await backend.startSession(ownerId, session.id);

    const created = await backend.createGuestLink(ownerId, session.id);
    expect(created.raw_token.length).toBeGreaterThanOrEqual(32);
    expect(created.link.token_hash).not.toBe(created.raw_token);

    const inspection = await backend.inspectGuestToken(created.raw_token);
    expect(inspection.joinable).toBe(true);
    expect(inspection.title).toBe('Design URL Shortener');

    const joined = await backend.joinWithGuestToken(created.raw_token, 'Alex Chen');
    expect(joined.participant.role).toBe('candidate');
    expect(joined.credentials.session_id).toBe(session.id);
  });

  it('converges simultaneous edits from multiple participants without overwriting different objects', async () => {
    const session = await backend.createSession(ownerId, { title: 'Collab Test', prompt: '' });
    await backend.startSession(ownerId, session.id);
    const { raw_token } = await backend.createGuestLink(ownerId, session.id);

    const ownerAccess = await backend.getCanvasAccess(ownerId, session.id);
    const cand1 = await backend.joinWithGuestToken(raw_token, 'Candidate 1');
    const cand2 = await backend.joinWithGuestToken(raw_token, 'Candidate 2');

    const ownerEvents: ServerSocketEvent[] = [];
    const ownerConn = backend.connectRealtime(ownerAccess.credentials, (e) => ownerEvents.push(e));
    const c1Conn = backend.connectRealtime(cand1.credentials, () => {});
    const c2Conn = backend.connectRealtime(cand2.credentials, () => {});

    await Promise.all([
      c1Conn.sendOperation('op_c1', {
        type: 'upsert_node',
        node: makeNode('n_1', 'API Gateway', cand1.participant.id),
      }),
      c2Conn.sendOperation('op_c2', {
        type: 'upsert_node',
        node: makeNode('n_2', 'Redis Cache', cand2.participant.id),
      }),
    ]);

    const exported = JSON.parse(await backend.exportCanvasJson(ownerId, session.id));
    expect(Object.keys(exported.canvas.nodes)).toEqual(expect.arrayContaining(['n_1', 'n_2']));
    expect(ownerEvents.filter((e) => e.type === 'document_update')).toHaveLength(2);

    ownerConn.disconnect();
    c1Conn.disconnect();
    c2Conn.disconnect();
  });

  it('enforces candidate editing lock server-side while still allowing the owner to edit', async () => {
    const session = await backend.createSession(ownerId, { title: 'Lock Test', prompt: '' });
    await backend.startSession(ownerId, session.id);
    const { raw_token } = await backend.createGuestLink(ownerId, session.id);

    const cand = await backend.joinWithGuestToken(raw_token, 'Candidate');
    const candConn = backend.connectRealtime(cand.credentials, () => {});
    const ownerAccess = await backend.getCanvasAccess(ownerId, session.id);
    const ownerConn = backend.connectRealtime(ownerAccess.credentials, () => {});

    await backend.updateSession(ownerId, session.id, { candidate_editing_enabled: false });

    await expect(
      candConn.sendOperation('op_blocked', {
        type: 'upsert_node',
        node: makeNode('n_blocked', 'Should Fail', cand.participant.id),
      })
    ).rejects.toThrow(/locked/i);

    await expect(
      ownerConn.sendOperation('op_owner_ok', {
        type: 'upsert_node',
        node: makeNode('n_ok', 'Owner Allowed', ownerAccess.credentials.participant_id),
      })
    ).resolves.toBeDefined();

    candConn.disconnect();
    ownerConn.disconnect();
  });

  it('prevents new joins after revoking a guest link without disconnecting active participants', async () => {
    const session = await backend.createSession(ownerId, { title: 'Revoke Test', prompt: '' });
    await backend.startSession(ownerId, session.id);
    const { raw_token, link } = await backend.createGuestLink(ownerId, session.id);

    const cand = await backend.joinWithGuestToken(raw_token, 'Already In');
    const candConn = backend.connectRealtime(cand.credentials, () => {});

    await backend.revokeGuestLink(ownerId, session.id, link.id);

    await expect(backend.joinWithGuestToken(raw_token, 'Late Joiner')).rejects.toThrow(/revoked/i);

    await expect(
      candConn.sendOperation('op_still_in', {
        type: 'upsert_node',
        node: makeNode('n_still', 'Still Connected', cand.participant.id),
      })
    ).resolves.toBeDefined();

    candConn.disconnect();
  });

  it('isolates sessions so a candidate cannot access another session', async () => {
    const s1 = await backend.createSession(ownerId, { title: 'Session 1', prompt: 'Secret 1' });
    const s2 = await backend.createSession(ownerId, { title: 'Session 2', prompt: 'Secret 2' });
    const { raw_token } = await backend.createGuestLink(ownerId, s1.id);
    const cand = await backend.joinWithGuestToken(raw_token, 'Candidate');

    await expect(backend.getSession(cand.participant.id, s2.id)).rejects.toThrow(/access/i);
  });

  it('deduplicates repeated client_operation_id messages and makes ended sessions read-only', async () => {
    const session = await backend.createSession(ownerId, { title: 'End Test', prompt: '' });
    await backend.startSession(ownerId, session.id);
    const { raw_token } = await backend.createGuestLink(ownerId, session.id);
    const cand = await backend.joinWithGuestToken(raw_token, 'Candidate');
    const conn = backend.connectRealtime(cand.credentials, () => {});

    const op1 = await conn.sendOperation('dup_id_1', {
      type: 'upsert_node',
      node: makeNode('n_dup', 'Queue', cand.participant.id),
    });
    const op2 = await conn.sendOperation('dup_id_1', {
      type: 'upsert_node',
      node: makeNode('n_dup', 'Queue', cand.participant.id),
    });
    expect(op1.id).toBe(op2.id);

    const { finalSnapshot } = await backend.endSession(ownerId, session.id);
    expect(finalSnapshot.state.nodes['n_dup'].label).toBe('Queue');

    await expect(
      conn.sendOperation('after_end', {
        type: 'upsert_node',
        node: makeNode('n_after', 'Blocked', cand.participant.id),
      })
    ).rejects.toThrow(/ended/i);

    conn.disconnect();
  });
});
