/**
 * WhatsApp client factory for CNEST AutoEngage.
 * Uses whatsapp-web.js RemoteAuth backed by the encrypted Firebase store.
 */
'use strict';

const { Client, RemoteAuth } = require('whatsapp-web.js');
const admin = require('firebase-admin');
const FirebaseRemoteStore = require('./firebase-session-store');

const SESSION_NAME = 'cnest-autoengage';
const REMOTE_SESSION_NAME = `RemoteAuth-${SESSION_NAME}`;

function initFirebase() {
  if (!admin.apps.length) {
    const raw = process.env.FIREBASE_SERVICE_ACCOUNT_JSON;
    const databaseURL = process.env.FIREBASE_DATABASE_URL;

    if (!raw) {
      throw new Error(
        'FIREBASE_SERVICE_ACCOUNT_JSON env var is not set.'
      );
    }

    if (!databaseURL) {
      throw new Error(
        'FIREBASE_DATABASE_URL env var is not set.'
      );
    }

    let serviceAccount;

    try {
      serviceAccount = JSON.parse(raw);
    } catch (err) {
      throw new Error(
        `FIREBASE_SERVICE_ACCOUNT_JSON is not valid JSON: ${err.message}`
      );
    }

    admin.initializeApp({
      credential: admin.credential.cert(serviceAccount),
      databaseURL,
    });

    console.log('[WA Client] Firebase Admin SDK initialized.');
  }

  return admin.database();
}

function createClient() {
  const db = initFirebase();

  const encKey =
    process.env.WHATSAPP_SESSION_ENCRYPTION_KEY;

  if (!encKey) {
    throw new Error(
      'WHATSAPP_SESSION_ENCRYPTION_KEY is not set.'
    );
  }

  const store = new FirebaseRemoteStore(
    db,
    encKey
  );

  const auth = new RemoteAuth({
    store,
    clientId: SESSION_NAME,

    // Backup session every 5 minutes after initial save.
    backupSyncIntervalMs: 5 * 60 * 1000,

    rmMaxRetries: 5,
  });

  const client = new Client({
    authStrategy: auth,

    puppeteer: {
      headless: true,

      args: [
        '--no-sandbox',
        '--disable-setuid-sandbox',
        '--disable-dev-shm-usage',
        '--disable-accelerated-2d-canvas',
        '--disable-gpu',
        '--no-first-run',
        '--no-zygote',
      ],
    },
  });

  return client;
}

function connectClient(
  client,
  timeoutMs = 120000
) {
  return new Promise((resolve, reject) => {
    let settled = false;

    const finish = (fn, value) => {
      if (settled) return;

      settled = true;
      clearTimeout(timer);
      fn(value);
    };

    const timer = setTimeout(() => {
      finish(
        reject,
        new Error(
          `WhatsApp connection timed out after ${timeoutMs}ms`
        )
      );
    }, timeoutMs);

    client.once('ready', () => {
      console.log(
        '[WA Client] Ready. Logged in as:',
        client.info?.wid?.user
      );

      finish(resolve);
    });

    client.once('auth_failure', msg => {
      finish(
        reject,
        new Error(
          `AUTH_FAILURE: ${msg}`
        )
      );
    });

    client.on('disconnected', reason => {
      console.warn(
        '[WA Client] Disconnected:',
        reason
      );
    });

    client.on(
      'loading_screen',
      (percent, msg) => {
        console.log(
          `[WA Client] Loading: ${percent}% — ${msg}`
        );
      }
    );

    client
      .initialize()
      .catch(err => {
        finish(reject, err);
      });
  });
}

module.exports = {
  createClient,
  connectClient,
  SESSION_NAME,
  REMOTE_SESSION_NAME,
  initFirebase,
};