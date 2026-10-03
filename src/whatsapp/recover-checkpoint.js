/** Save the completed local archive left by an interrupted checkpoint. Sends nothing. */
'use strict';
require('dotenv').config();
const fs = require('fs');
const path = require('path');
const { randomUUID } = require('crypto');
const unzipper = require('unzipper');
const { initFirebase, REMOTE_SESSION_NAME } = require('./client');
const FirebaseRemoteStore = require('./firebase-session-store');
const { releaseSessionLease } = require('./session-lease');

async function main() {
  const zip = path.resolve('.wwebjs_auth', `${REMOTE_SESSION_NAME}.zip`);
  const stat = fs.statSync(zip);
  const archive = await unzipper.Open.file(zip);
  if (!archive.files.some(file => file.path.startsWith('Default/IndexedDB/'))) {
    throw new Error('Local archive has no WhatsApp IndexedDB profile. Stop and inspect.');
  }
  const db = initFirebase();
  const root = db.ref('cnest-auto-engage');
  if ((await root.child('system/session_checkpoint_failed').get()).val() !== true) {
    throw new Error('No failed checkpoint recorded. Recovery is not needed.');
  }
  const leaseRef = root.child('system/session_lease');
  const owner = randomUUID();
  const deadline = Date.now() + 31 * 60 * 1000;
  while (true) {
    const now = Date.now();
    const result = await leaseRef.transaction(current => {
      if (current && current.expires_at > now) return;
      return { owner, expires_at: now + 30 * 60 * 1000 };
    });
    if (result.committed) break;
    if (Date.now() >= deadline) throw new Error('Session is still busy; recovery stopped.');
    console.log('[Recovery] Waiting for previous session lock to expire. No message will be sent.');
    await new Promise(resolve => setTimeout(resolve, 15000));
  }
  const metadata = (await root.child('whatsapp_session/metadata').get()).val() || {};
  if (Date.parse(metadata.updated_at) >= stat.mtimeMs) {
    await releaseSessionLease(leaseRef, owner);
    throw new Error('Firebase session is newer than this archive. Refusing to replace it.');
  }
  const store = new FirebaseRemoteStore(db, process.env.WHATSAPP_SESSION_ENCRYPTION_KEY);
  await store.save({ session: REMOTE_SESSION_NAME });
  await root.child('system').update({ session_checkpoint_failed: false,
    last_session_checkpoint_error: null, last_session_checkpoint: new Date().toISOString() });
  await releaseSessionLease(leaseRef, owner);
  console.log('[Recovery] Session checkpoint recovered successfully. No WhatsApp message was sent.');
}

// Includes time for an old 30-minute lease plus a large upload.
const watchdog = setTimeout(() => {
  console.error('[Recovery] Recovery timed out; failure flag retained.');
  process.exit(1);
}, 42 * 60 * 1000);
main().then(() => { clearTimeout(watchdog); process.exit(0); }).catch(error => {
  console.error('[Recovery]', error.message);
  process.exit(1);
});
