'use strict';

const { RemoteAuth } = require('whatsapp-web.js');

/** Serialize backups and checkpoint the flushed browser profile on shutdown. */
class DurableRemoteAuth extends RemoteAuth {
  constructor(options) {
    super(options);
    this.saveQueue = Promise.resolve();
    this.readyForBackup = false;
  }

  async afterAuthReady() {
    this.readyForBackup = true;
    // Restored sessions also need a fresh checkpoint at the end of every run.
    // No periodic timer: the bounded daily job persists once after browser.close().
    const exists = await this.store.sessionExists({ session: this.sessionName });
    if (!exists) {
      await this.delay(60000);
      await this.storeRemoteSession({ emit: true });
    }
  }

  storeRemoteSession(options) {
    const next = this.saveQueue.then(() => super.storeRemoteSession(options));
    this.saveQueue = next.catch(() => {});
    return next;
  }

  async destroy() {
    await super.destroy();
    if (this.readyForBackup) {
      // Client.destroy closes Chromium before invoking this method, flushing IDB.
      if (!(await this.isValidPath(this.userDataDir))) {
        throw new Error('Session profile missing; checkpoint not saved.');
      }
      await this.storeRemoteSession();
      console.log('[WA Auth] Final session checkpoint saved.');
    }
  }
}

module.exports = DurableRemoteAuth;
