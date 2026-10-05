/** Daily sender: one atomic claim, server ACK, and a durable session checkpoint. */
'use strict';
require('dotenv').config();
const fs = require('fs');
const path = require('path');
const { randomUUID } = require('crypto');
const { MessageMedia } = require('whatsapp-web.js');
const { createClient, connectClient, initFirebase } = require('./client');

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const getToday = () => new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });
const getMessageId = message => message?.id?._serialized || message?.id?.id || '';
const BLOCKED = new Set(['sent', 'sending', 'send_unverified']);

async function withTimeout(promise, ms, message) {
  let timer;
  try {
    return await Promise.race([promise, new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error(message)), ms);
    })]);
  } finally { clearTimeout(timer); }
}

async function sendAndVerify(client, target, content, options = {}, timeouts = {}) {
  const cache = new Map();
  let id, accept, fail;
  const ackPromise = new Promise((resolve, reject) => { accept = resolve; fail = reject; });
  // An ACK_ERROR may precede the await below.
  ackPromise.catch(() => {});
  const onAck = (message, value) => {
    const key = getMessageId(message);
    const ack = Number(value);
    if (!key) return;
    cache.set(key, ack);
    if (key !== id) return;
    if (ack === -1) fail(new Error('WhatsApp ACK_ERROR'));
    else if (ack >= 1) accept(ack);
  };
  client.on('message_ack', onAck);
  try {
    const message = await withTimeout(client.sendMessage(target, content, {
      ...options, sendSeen: false, waitUntilMsgSent: true,
    }), timeouts.send || 90000, 'SEND_UNVERIFIED: send timed out; do not automatically retry.');
    id = getMessageId(message);
    if (!id) throw new Error('SEND_UNVERIFIED: no message ID returned.');
    const initial = Number(message.ack);
    const cached = cache.get(id);
    if (initial === -1 || cached === -1) throw new Error('WhatsApp ACK_ERROR');
    const ack = cached >= 1 ? cached : initial >= 1 ? initial : await withTimeout(
      ackPromise, timeouts.ack || 60000, 'SEND_UNVERIFIED: no server acknowledgment; check the group before retrying.');
    // ACK >= 1 proves server acceptance, NOT recipient decryption or readability.
    return { messageId: id, ack };
  } finally { client.off('message_ack', onAck); }
}

function validatePost(post, today) {
  if (post.date !== today) throw new Error('STALE_POST: handoff date is not today in IST.');
  if (!post.poster_path || !post.caption) throw new Error('Invalid handoff: poster and caption required.');
  const root = path.resolve('output') + path.sep;
  const poster = path.resolve(post.poster_path);
  if (!poster.startsWith(root) || !fs.existsSync(poster)) throw new Error('Poster must exist inside output/.');
}

function claimPost(current, owner, now) {
  if (BLOCKED.has(current?.status)) return;
  return { ...(current || {}), status: 'sending', send_owner: owner, send_started_at: now };
}

function sentWordUpdates(post, today, receipt) {
  if (!Number.isSafeInteger(post.word_index) || post.word_index < 0) {
    throw new Error('Invalid word index; regenerate the daily post.');
  }
  const updates = {
    [`posts/${today}/status`]: 'sent',
    [`posts/${today}/sent_at`]: receipt.server_accepted_at,
    'system/next_word_index': post.word_index + 1,
  };
  for (const [key, value] of Object.entries(receipt)) updates[`posts/${today}/${key}`] = value;
  if (post.quiz) updates['system/weekly_quiz'] = post.quiz;
  return updates;
}

async function main() {
  const test = process.argv.includes('--test');
  const probe = process.argv.includes('--probe');
  if (probe && !test) throw new Error('--probe requires --test.');
  const target = test ? process.env.WA_TEST_CHAT_ID : process.env.WA_TARGET_CHAT_ID;
  if (!target) throw new Error('Target chat ID is missing.');
  if (test && target === process.env.WA_TARGET_CHAT_ID) throw new Error('Test and production targets must differ.');
  const today = getToday();
  const post = probe ? null : JSON.parse(fs.readFileSync('output/today_post.json', 'utf8'));
  if (post) validatePost(post, today);
  if (!test && (post.dry_run === true || process.env.DRY_RUN !== 'false')) {
    console.log('[Sender] Dry run: handoff validated. No connection or database writes.');
    return;
  }

  const db = initFirebase();
  const root = db.ref('cnest-auto-engage');
  const settings = (await root.child('settings').get()).val() || {};
  if (settings.enabled === false || (!test && (settings.auto_send === false || settings.dry_run === true))) {
    console.log('[Sender] Send disabled by Firebase settings.');
    return;
  }
  // A failed checkpoint requires investigation before any further sends.
  if ((await root.child('system/session_checkpoint_failed').get()).val() === true) {
    throw new Error('SESSION_CHECKPOINT_FAILED: repair session before another send.');
  }
  const owner = randomUUID();
  const postRef = root.child(`posts/${today}`);
  if (!test) {
    const claim = await postRef.transaction(current => claimPost(current, owner, new Date().toISOString()));
    if (!claim.committed) {
      console.log('[Sender] Date already sent, in progress, or unverified. Skipping.');
      return;
    }
  }

  let client, attempted = false, result;
  try {
    client = createClient();
    await connectClient(client, 150000);
    // Check under the exclusive session lease, before any WhatsApp send.
    if (!test) {
      const cursor = (await root.child('system/next_word_index').get()).val() ?? 0;
      if (!Number.isSafeInteger(post.word_index) || post.word_index !== cursor) {
        throw new Error('STALE_WORD: regenerate the daily post before sending.');
      }
    }
    const chat = await client.getChatById(target);
    if (!chat) throw new Error('Cannot verify target chat.');
    if (chat.isReadOnly) throw new Error('Target chat is read-only.');
    // Checkpoint before the irreversible send as well as after closing Chromium.
    // If this fails, never submit the message using an unpersistable session.
    await client.authStrategy.storeRemoteSession();
    attempted = true;
    result = await sendAndVerify(client, target,
      probe ? `CNEST connectivity check — ${today}. Please confirm this is readable.` : MessageMedia.fromFilePath(post.poster_path),
      probe ? {} : { caption: post.caption });
    const receipt = { whatsapp_message_id: result.messageId, whatsapp_ack: result.ack,
      server_accepted_at: new Date().toISOString(), recipient_readability: 'not_verified' };
    if (test) {
      await root.child('system/last_test_send').set({ ...receipt, type: probe ? 'text_probe' : 'poster' });
    } else {
      // Record immediately: subsequent metadata/save failures must never trigger a resend.
      // Receipt and vocabulary progress commit atomically; metadata failures cannot consume twice.
      await root.update(sentWordUpdates(post, today, receipt));
      const updates = { 'system/last_success': receipt.server_accepted_at,
        'system/last_template': post.template || null };
      for (const article of post.articles || []) {
        updates[`history/${article.fingerprint}`] = { ...article, date: today, recorded_at: receipt.server_accepted_at };
      }
      await root.update(updates);
      await root.child('analytics/total_sent').transaction(value => (value || 0) + 1);
      // Bound stored history and daily records; retain 60 days for troubleshooting.
      const cutoff = new Date(Date.now() - 60 * 86400000).toISOString().slice(0, 10);
      const history = (await root.child('history').get()).val() || {};
      const oldPosts = (await root.child('posts').orderByKey().endAt(cutoff).get()).val() || {};
      const removals = {};
      for (const [key, value] of Object.entries(history)) {
        if (String(value.date || value.recorded_at || '').slice(0, 10) < cutoff) removals[`history/${key}`] = null;
      }
      for (const key of Object.keys(oldPosts)) removals[`posts/${key}`] = null;
      if (Object.keys(removals).length) await root.update(removals);
    }
    console.log('[Sender] Server accepted message. Recipient readability is not yet verified.');
  } catch (error) {
    if (!test) {
      await postRef.transaction(current => {
        if (current?.send_owner !== owner || current.status === 'sent') return;
        return { ...current, status: attempted ? 'send_unverified' : 'failed', error: String(error.message).slice(0, 500) };
      });
    }
    throw error;
  } finally {
    if (client) {
      // Allow key exchange/retry traffic before flushing and backing up the browser profile.
      if (attempted) await sleep(60000);
      try {
        const checkpointSaved = await withTimeout(client.destroy(), 600000, 'Final session checkpoint timed out.');
        if (checkpointSaved) {
          await root.child('system').update({ session_checkpoint_failed: false,
            last_session_checkpoint: new Date().toISOString() });
        }
      } catch (error) {
        await root.child('system').update({ session_checkpoint_failed: true,
          last_session_checkpoint_error: String(error.message).slice(0, 500) });
        throw error;
      }
    }
  }
}

module.exports = { sendAndVerify, withTimeout, validatePost, claimPost, sentWordUpdates };
if (require.main === module) {
  main().then(() => process.exit(0)).catch(error => {
    console.error('[Sender]', error.message);
    process.exit(1);
  });
}
