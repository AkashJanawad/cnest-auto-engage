'use strict';

const { randomUUID } = require('crypto');

async function releaseSessionLease(ref, owner) {
  // null may be a cold SDK cache, not the server value. Return null to let
  // Firebase compare with the server and retry with authoritative state.
  const result = await ref.transaction(current => {
    if (current === null || current?.owner === owner) return null;
    return undefined; // Never remove another client's lock.
  });
  if (!result.committed) throw new Error('SESSION_LOCK_CHANGED: cannot release another client\'s lock.');
}

// Covers the 20-minute workflow and pairing. Also excludes simultaneous local runs.
function protectSession(client, db) {
  const ref = db.ref('cnest-auto-engage/system/session_lease');
  const owner = randomUUID();
  let held = false;
  const initialize = client.initialize.bind(client);
  const destroy = client.destroy.bind(client);

  client.initialize = async () => {
    const now = Date.now();
    const result = await ref.transaction(current => {
      if (current && current.expires_at > now && current.owner !== owner) return;
      return { owner, expires_at: now + 30 * 60 * 1000 };
    });
    if (!result.committed) throw new Error('SESSION_BUSY: another WhatsApp client holds the session.');
    held = true;
    return initialize();
  };

  client.destroy = async () => {
    if (!held) return false;
    // Keep the lease if saving fails. Do not invite immediate restoration of stale state.
    await destroy();
    await releaseSessionLease(ref, owner);
    held = false;
    return true;
  };
  return client;
}

module.exports = { protectSession, releaseSessionLease };
