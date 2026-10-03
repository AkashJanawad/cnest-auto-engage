/**
 * One-time WhatsApp pairing for CNEST AutoEngage.
 *
 * IMPORTANT:
 * Pair directly using RemoteAuth.
 *
 * This script stays alive until the first encrypted
 * Firebase session backup is confirmed.
 */
'use strict';

require('dotenv').config();

const qrcode =
  require('qrcode-terminal');

const {
  createClient,
  initFirebase,
} = require('./client');


console.log(
  '='.repeat(60)
);

console.log(
  'CNEST AutoEngage — WhatsApp Device Pairing'
);

console.log(
  '='.repeat(60)
);

console.log('');

console.log('INSTRUCTIONS:');

console.log(
  '  1. Open WhatsApp on your phone'
);

console.log(
  '  2. Go to: Settings → Linked Devices → Link a Device'
);

console.log(
  '  3. Scan the QR code below'
);

console.log(
  '  4. Keep this terminal open until Firebase session save is confirmed'
);

console.log('');


const client =
  createClient();

let ready = false;
let finished = false;
let qrCount = 0;


// --------------------------------------------------
// Check Firebase remote session
// --------------------------------------------------

async function remoteSessionExists() {
  try {
    const db =
      initFirebase();

    const snap =
      await db
        .ref(
          'cnest-auto-engage/whatsapp_session/metadata'
        )
        .get();


    return (
      snap.exists() &&
      Boolean(
        snap.val()?.hash
      ) &&
      Boolean(
        snap.val()?.chunk_count
      )
    );

  } catch {
    return false;
  }
}


// --------------------------------------------------
// Clean success exit
// --------------------------------------------------

async function finishSuccess(reason) {
  if (finished) {
    return;
  }

  finished = true;

  console.log('');

  console.log(
    `[Pairing] ✅ ${reason}`
  );

  console.log(
    '[Pairing] Firebase RemoteAuth session is available.'
  );

  console.log('');

  console.log('NEXT STEP:');

  console.log(
    '  node src/whatsapp/discover-groups.js'
  );

  console.log('');


  try {
    await client.destroy();
    await initFirebase().ref('cnest-auto-engage/system').update({
      session_checkpoint_failed: false,
      needs_reauthentication: false,
      last_session_checkpoint: new Date().toISOString(),
    });
  } catch (error) {
    console.error('[Pairing] Final checkpoint failed:', error.message);
    process.exit(1);
  }


  process.exit(0);
}


// --------------------------------------------------
// Clean failure exit
// --------------------------------------------------

async function finishFailure(message) {
  if (finished) {
    return;
  }

  finished = true;

  console.error(
    `[Pairing] ❌ ${message}`
  );


  try {
    await client.destroy();
  } catch {
    // Ignore shutdown errors.
  }


  process.exit(1);
}


// --------------------------------------------------
// QR
// --------------------------------------------------

client.on(
  'qr',
  qr => {
    qrCount += 1;

    console.log(
      `\n──── SCAN QR CODE (refresh ${qrCount}) ────\n`
    );

    qrcode.generate(
      qr,
      {
        small: true,
      }
    );

    console.log(
      '\n──────────────────────────────────────\n'
    );
  }
);


// --------------------------------------------------
// Authentication
// --------------------------------------------------

client.on(
  'authenticated',
  () => {
    console.log(
      '[Pairing] ✅ Authenticated successfully.'
    );
  }
);


// --------------------------------------------------
// Loading status
// --------------------------------------------------

client.on(
  'loading_screen',
  (percent, msg) => {
    console.log(
      `[Pairing] Loading: ${percent}% — ${msg}`
    );
  }
);


// --------------------------------------------------
// WhatsApp ready
// --------------------------------------------------

client.on(
  'ready',
  async () => {
    ready = true;

    console.log('');

    console.log(
      '[Pairing] ✅ WhatsApp connected.'
    );

    console.log(
      '[Pairing] Phone number:',
      client.info?.wid?.user
    );

    console.log(
      '[Pairing] Device name:',
      client.info?.pushname
    );


    // Maybe a remote Firebase session already existed.
    if (
      await remoteSessionExists()
    ) {
      await finishSuccess(
        'Existing Firebase session restored successfully.'
      );

      return;
    }


    console.log(
      '[Pairing] Waiting for first encrypted Firebase session backup...'
    );

    console.log(
      '[Pairing] This normally takes about 60–90 seconds after WhatsApp becomes ready.'
    );
  }
);


// --------------------------------------------------
// RemoteAuth confirms session save
// --------------------------------------------------

client.on(
  'remote_session_saved',
  async () => {
    if (
      await remoteSessionExists()
    ) {
      await finishSuccess(
        'Remote session saved and verified in Firebase.'
      );

    } else {
      await finishFailure(
        'RemoteAuth reported a save, but Firebase metadata is missing.'
      );
    }
  }
);


// --------------------------------------------------
// Authentication failure
// --------------------------------------------------

client.on(
  'auth_failure',
  msg => {
    finishFailure(
      `Authentication failed: ${msg}`
    );
  }
);


// --------------------------------------------------
// Disconnect logging
// --------------------------------------------------

client.on(
  'disconnected',
  reason => {
    if (!finished) {
      console.warn(
        '[Pairing] Disconnected:',
        reason
      );
    }
  }
);


// --------------------------------------------------
// Timeout
// --------------------------------------------------

setTimeout(
  async () => {
    if (finished) {
      return;
    }


    const extra =
      ready

        ? 'WhatsApp became ready, but the Firebase session backup was not confirmed.'

        : 'WhatsApp did not finish pairing.';


    await finishFailure(
      `Timed out after 10 minutes. ${extra}`
    );
  },

  10 * 60 * 1000
);


// --------------------------------------------------
// Start
// --------------------------------------------------

client
  .initialize()
  .catch(
    err => {
      finishFailure(
        `Initialization error: ${err.message}`
      );
    }
  );
