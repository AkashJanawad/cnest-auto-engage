const { test } = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { sendAndVerify, claimPost, validatePost, sentWordUpdates } = require('../src/whatsapp/sender');
const DurableAuth = require('../src/whatsapp/durable-auth');
const { RemoteAuth } = require('whatsapp-web.js');
const { protectSession, releaseSessionLease } = require('../src/whatsapp/session-lease');

test('release retries a cold-cache null against the real server owner', async () => {
  let serverValue = { owner: 'mine', expires_at: 9999999999999 };
  const ref = { transaction: async callback => {
    assert.equal(callback(null), null, 'cold cache must not abort');
    const retry = callback(serverValue);
    if (retry === undefined) return { committed: false };
    serverValue = retry;
    return { committed: true };
  } };
  await releaseSessionLease(ref, 'mine');
  assert.equal(serverValue, null);
});

test('cold-cache release never deletes a different server owner', async () => {
  const ref = { transaction: async callback => {
    assert.equal(callback(null), null);
    assert.equal(callback({ owner: 'someone-else' }), undefined);
    return { committed: false };
  } };
  await assert.rejects(releaseSessionLease(ref, 'mine'), /SESSION_LOCK_CHANGED/);
});
const FirebaseStore = require('../src/whatsapp/firebase-session-store');
const fs = require('fs');
const os = require('os');
const path = require('path');

for (const fail of [false, true]) {
  test(`chunk upload ${fail ? 'failure drains writes before cleanup' : 'commits only after every chunk'}`, async () => {
    const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'cnest-store-test-'));
    const zip = path.join(directory, 'fixture.zip');
    fs.writeFileSync(zip, Buffer.alloc(2 * 1024 * 1024, 1));
    let active = 0, peak = 0, completed = 0, committed = false, cleaned = false;
    const store = new FirebaseStore({}, '11'.repeat(32));
    store._findSessionZip = () => zip;
    store._log = store._error = () => {};
    store._deleteGeneration = async () => { assert.equal(active, 0); cleaned = true; };
    store._ref = location => ({
      get: async () => ({ exists: () => false, val: () => null }),
      set: async () => {
        if (location.includes('/chunks/')) {
          peak = Math.max(peak, ++active);
          await new Promise(resolve => setTimeout(resolve, 5));
          active--;
          if (fail && location.endsWith('/0001')) throw new Error('upload failed');
          completed++;
        } else if (location === 'metadata') {
          assert.equal(active, 0);
          assert.equal(completed, 6);
          committed = true;
        }
      },
    });
    try {
      if (fail) await assert.rejects(store.save('test'), /upload failed/);
      else await store.save('test');
      assert.equal(peak, 4);
      assert.equal(committed, !fail);
      assert.equal(cleaned, fail);
    } finally {
      fs.unlinkSync(zip);
      fs.rmdirSync(directory);
    }
  });
}

test('completed generation cleanup does not download its encrypted chunks', async () => {
  const store = new FirebaseStore({}, '11'.repeat(32));
  const removed = [];
  store._ref = location => ({
    get: async () => {
      assert.ok(location.endsWith('/metadata'), 'must not download chunk payload');
      return { val: () => ({ chunk_count: 3 }) };
    },
    child: key => ({ remove: async () => removed.push(key) }),
    remove: async () => {},
  });
  await store._deleteGeneration('old');
  assert.deepEqual(removed.sort(), ['0001', '0002', '0003']);
});

test('a second client cannot restore the same session while its owner is active', async () => {
  let current = null, initialized = 0;
  const db = { ref: () => ({ transaction: async fn => {
    const next = fn(current);
    if (next === undefined) return { committed: false };
    current = next;
    return { committed: true };
  } }) };
  const makeClient = () => protectSession({ initialize: async () => initialized++, destroy: async () => {} }, db);
  const first = makeClient(), second = makeClient();
  await first.initialize();
  await assert.rejects(second.initialize(), /SESSION_BUSY/);
  assert.equal(initialized, 1);
  await first.destroy();
  await second.initialize();
  assert.equal(initialized, 2);
  await second.destroy();
  assert.equal(current, null);
});

test('server ACK arriving before send returns is retained', async () => {
  const client = new EventEmitter();
  client.sendMessage = async () => {
    const message = { id: { _serialized: 'one' }, ack: 0 };
    client.emit('message_ack', message, 1);
    return message;
  };
  assert.equal((await sendAndVerify(client, 'target', 'text')).ack, 1);
  assert.equal(client.listenerCount('message_ack'), 0);
});

test('missing ACK does not claim a successful send', async () => {
  const client = new EventEmitter();
  client.sendMessage = async () => ({ id: { _serialized: 'two' }, ack: 0 });
  await assert.rejects(sendAndVerify(client, 'target', 'text', {}, { ack: 10 }), /SEND_UNVERIFIED/);
  assert.equal(client.listenerCount('message_ack'), 0);
});

test('sent, sending and uncertain submissions cannot be reclaimed', () => {
  for (const status of ['sent', 'sending', 'send_unverified']) {
    assert.equal(claimPost({ status }, 'owner', 'now'), undefined);
  }
  assert.equal(claimPost({ status: 'failed' }, 'owner', 'now').status, 'sending');
});

test('yesterday handoff is rejected', () => {
  assert.throws(() => validatePost({ date: '2026-10-02' }, '2026-10-03'), /STALE_POST/);
});

test('auth shutdown awaits the final checkpoint, including a restored session', async () => {
  const auth = new DurableAuth({ store: {}, clientId: 'test', backupSyncIntervalMs: 60000 });
  auth.readyForBackup = true;
  auth.isValidPath = async () => true;
  let saved = false;
  auth.storeRemoteSession = async () => { await new Promise(r => setTimeout(r, 5)); saved = true; };
  await auth.destroy();
  assert.equal(saved, true);
});

test('backup failures propagate instead of reporting a clean shutdown', async () => {
  const auth = new DurableAuth({ store: {}, clientId: 'test', backupSyncIntervalMs: 60000 });
  auth.readyForBackup = true;
  auth.isValidPath = async () => true;
  auth.storeRemoteSession = async () => { throw new Error('offline'); };
  await assert.rejects(auth.destroy(), /offline/);
});

test('simultaneous backup requests are serialized', async () => {
  const original = RemoteAuth.prototype.storeRemoteSession;
  let active = 0, peak = 0;
  RemoteAuth.prototype.storeRemoteSession = async () => {
    peak = Math.max(peak, ++active);
    await new Promise(r => setTimeout(r, 5));
    active--;
  };
  try {
    const auth = new DurableAuth({ store: {}, clientId: 'test', backupSyncIntervalMs: 60000 });
    await Promise.all([auth.storeRemoteSession(), auth.storeRemoteSession()]);
    assert.equal(peak, 1);
  } finally { RemoteAuth.prototype.storeRemoteSession = original; }
});


test('production receipt and next workbook row share one atomic update', () => {
  const receipt = { server_accepted_at: '2026-10-05T04:30:00Z', whatsapp_ack: 1 };
  const quiz = { date: '2026-10-04', answer: 'B' };
  const updates = sentWordUpdates({ word_index: 364, quiz }, '2026-10-05', receipt);
  assert.equal(updates['system/next_word_index'], 365);
  assert.equal(updates['posts/2026-10-05/status'], 'sent');
  assert.equal(updates['posts/2026-10-05/whatsapp_ack'], 1);
  assert.deepEqual(updates['system/weekly_quiz'], quiz);
  assert.throws(() => sentWordUpdates({}, '2026-10-05', receipt), /Invalid word index/);
});
