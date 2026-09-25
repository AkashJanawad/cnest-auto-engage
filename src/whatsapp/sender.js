/**
 * CNEST AutoEngage — Reliable WhatsApp Sender
 *
 * Modes:
 *
 *   node src/whatsapp/sender.js
 *       Production/default mode.
 *       Respects DRY_RUN.
 *
 *   node src/whatsapp/sender.js --test
 *       Sends poster ONLY to WA_TEST_CHAT_ID.
 *
 *   node src/whatsapp/sender.js --test --probe
 *       Sends a tiny TEXT message to WA_TEST_CHAT_ID.
 *       Used to verify WhatsApp transmission + ACK before testing media.
 *
 * IMPORTANT:
 * sendMessage() returning a Message object is NOT considered success.
 *
 * Success requires:
 *      WhatsApp ACK >= 1
 *
 * ACK meanings:
 *   -1 = error
 *    0 = pending
 *    1 = received by WhatsApp server
 *    2 = delivered to device
 *    3 = read
 *    4 = played
 */

'use strict';

require('dotenv').config();

const fs = require('fs');
const path = require('path');

const {
  MessageMedia,
} = require('whatsapp-web.js');

const {
  createClient,
  connectClient,
  initFirebase,
} = require('./client');


// ============================================================
// CONFIG
// ============================================================

const ACK_TIMEOUT_MS =
  60_000;

const SEND_TIMEOUT_MS =
  90_000;

const POST_SEND_GRACE_MS =
  5_000;


// ============================================================
// HELPERS
// ============================================================

function sleep(ms) {

  return new Promise(
    resolve =>
      setTimeout(resolve, ms)
  );
}


function getToday() {

  return new Date()
    .toLocaleDateString(
      'en-CA',
      {
        timeZone:
          'Asia/Kolkata',
      }
    );
}


function isTestMode() {

  return process.argv.includes(
    '--test'
  );
}


function isProbeMode() {

  return process.argv.includes(
    '--probe'
  );
}


function getMessageId(message) {

  return (
    message?.id?._serialized ||
    message?.id?.id ||
    ''
  );
}


function withTimeout(
  promise,
  timeoutMs,
  message
) {

  return Promise.race([

    promise,

    new Promise(
      (_, reject) => {

        setTimeout(
          () => {
            reject(
              new Error(message)
            );
          },
          timeoutMs
        );
      }
    ),

  ]);
}


// ============================================================
// FIREBASE UPDATE
// ============================================================

async function updateFirebase(
  status,
  extra = {}
) {

  try {

    const db =
      initFirebase();

    const today =
      getToday();


    await db
      .ref(
        `cnest-auto-engage/posts/${today}`
      )
      .update({

        status,

        updated_at:
          new Date()
            .toISOString(),

        ...extra,

      });


  } catch (error) {

    console.error(
      '[Sender] Firebase update failed:',
      error.message
    );
  }
}


// ============================================================
// SEND + VERIFY ACK
// ============================================================

async function sendAndVerify(
  client,
  targetChatId,
  content,
  options = {}
) {

  /*
   * whatsapp-web.js can return a Message ID before
   * WhatsApp actually accepts the message.
   *
   * Therefore:
   *
   * sendMessage()
   *      ↓
   * returned ID
   *      ↓
   * wait for message_ack
   *      ↓
   * ACK >= 1
   *      ↓
   * VERIFIED SUCCESS
   */

  const ackCache =
    new Map();


  let targetMessageId =
    null;


  let resolveAck;
  let rejectAck;


  const ackPromise =
    new Promise(
      (resolve, reject) => {

        resolveAck =
          resolve;

        rejectAck =
          reject;
      }
    );


  const onAck =
    (message, ack) => {

      const id =
        getMessageId(
          message
        );


      if (!id) {
        return;
      }


      const numericAck =
        Number(ack);


      const previous =
        ackCache.get(id);


      if (
        previous === undefined ||
        numericAck > previous
      ) {

        ackCache.set(
          id,
          numericAck
        );
      }


      /*
       * We may receive ACK before sendMessage()
       * finishes returning its Message object.
       *
       * So all ACKs are cached above.
       */
      if (
        !targetMessageId ||
        id !== targetMessageId
      ) {

        return;
      }


      console.log(
        `[Sender] WhatsApp ACK ${numericAck} for ${id}`
      );


      if (
        numericAck === -1
      ) {

        rejectAck(
          new Error(
            `WhatsApp returned ACK_ERROR for ${id}`
          )
        );

        return;
      }


      if (
        numericAck >= 1
      ) {

        resolveAck(
          numericAck
        );
      }
    };


  client.on(
    'message_ack',
    onAck
  );


  try {

    // --------------------------------------------------------
    // SEND
    // --------------------------------------------------------

    console.log(
      '[Sender] Calling WhatsApp sendMessage()...'
    );


    const sentMessage =
      await withTimeout(

        client.sendMessage(
          targetChatId,
          content,
          {
            ...options,

            /*
             * Avoid an unnecessary sendSeen() call.
             */
            sendSeen:
              false,

            /*
             * Tell whatsapp-web.js to wait for its own
             * send operation where supported.
             */
            waitUntilMsgSent:
              true,
          }
        ),

        SEND_TIMEOUT_MS,

        `sendMessage() did not complete within ${
          SEND_TIMEOUT_MS / 1000
        } seconds.`
      );


    if (
      !sentMessage
    ) {

      throw new Error(
        'sendMessage() returned no Message object.'
      );
    }


    targetMessageId =
      getMessageId(
        sentMessage
      );


    if (
      !targetMessageId
    ) {

      throw new Error(
        'WhatsApp returned a message without a usable ID.'
      );
    }


    console.log(
      '[Sender] SEND-RETURNED:',
      targetMessageId
    );


    console.log(
      '[Sender] Initial ACK:',
      sentMessage.ack
    );


    // --------------------------------------------------------
    // Maybe sendMessage returned an already-acknowledged msg
    // --------------------------------------------------------

    const directAck =
      Number(
        sentMessage.ack
      );


    if (
      Number.isFinite(
        directAck
      ) &&
      directAck >= 1
    ) {

      console.log(
        `[Sender] ✅ Already acknowledged by WhatsApp. ACK=${directAck}`
      );


      return {
        message:
          sentMessage,

        messageId:
          targetMessageId,

        ack:
          directAck,
      };
    }


    // --------------------------------------------------------
    // Maybe ACK happened before sendMessage() returned
    // --------------------------------------------------------

    const cachedAck =
      ackCache.get(
        targetMessageId
      );


    if (
      cachedAck === -1
    ) {

      throw new Error(
        'WhatsApp returned ACK_ERROR.'
      );
    }


    if (
      cachedAck !== undefined &&
      cachedAck >= 1
    ) {

      console.log(
        `[Sender] ✅ Cached WhatsApp ACK received: ${cachedAck}`
      );


      return {
        message:
          sentMessage,

        messageId:
          targetMessageId,

        ack:
          cachedAck,
      };
    }


    // --------------------------------------------------------
    // WAIT FOR REAL ACK
    // --------------------------------------------------------

    console.log(
      `[Sender] Waiting up to ${
        ACK_TIMEOUT_MS / 1000
      } seconds for WhatsApp ACK >= 1...`
    );


    const ack =
      await withTimeout(

        ackPromise,

        ACK_TIMEOUT_MS,

        'SEND_UNVERIFIED: sendMessage() returned an ID, but WhatsApp never acknowledged it.'
      );


    console.log(
      `[Sender] ✅ WhatsApp accepted the message. ACK=${ack}`
    );


    return {
      message:
        sentMessage,

      messageId:
        targetMessageId,

      ack,
    };


  } finally {

    client.off(
      'message_ack',
      onAck
    );
  }
}


// ============================================================
// MAIN
// ============================================================

async function main() {

  console.log(
    '='.repeat(60)
  );

  console.log(
    'CNEST AutoEngage — Reliable WhatsApp Sender'
  );

  console.log(
    '='.repeat(60)
  );


  const testMode =
    isTestMode();

  const probeMode =
    isProbeMode();


  // ----------------------------------------------------------
  // Safety
  // ----------------------------------------------------------

  if (
    probeMode &&
    !testMode
  ) {

    console.error(
      '[Sender] --probe is allowed only together with --test.'
    );

    process.exit(1);
  }


  if (
    testMode
  ) {

    console.log(
      '[Sender] 🧪 TEST MODE ENABLED'
    );
  }


  if (
    probeMode
  ) {

    console.log(
      '[Sender] 🔬 TEXT PROBE MODE ENABLED'
    );
  }


  // ==========================================================
  // DESTINATION
  // ==========================================================

  let targetChatId;


  if (
    testMode
  ) {

    targetChatId =
      process.env.WA_TEST_CHAT_ID;


    if (
      !targetChatId
    ) {

      console.error(
        '[Sender] WA_TEST_CHAT_ID is not configured.'
      );

      process.exit(1);
    }


  } else {

    targetChatId =
      process.env.WA_TARGET_CHAT_ID;


    if (
      !targetChatId
    ) {

      console.error(
        '[Sender] WA_TARGET_CHAT_ID is not configured.'
      );

      process.exit(1);
    }
  }


  console.log(
    '[Sender] Target Chat ID:',
    targetChatId
  );


  // ----------------------------------------------------------
  // Safety: test != production
  // ----------------------------------------------------------

  if (
    testMode &&
    process.env.WA_TARGET_CHAT_ID &&
    process.env.WA_TARGET_CHAT_ID ===
      targetChatId
  ) {

    console.error(
      '[Sender] SAFETY BLOCK: Test and production IDs are identical.'
    );

    process.exit(1);
  }


  // ==========================================================
  // READ POST
  // ==========================================================

  let postData =
    null;


  if (
    !probeMode
  ) {

    const handoffPath =
      path.resolve(
        'output',
        'today_post.json'
      );


    if (
      !fs.existsSync(
        handoffPath
      )
    ) {

      console.error(
        '[Sender] today_post.json not found:',
        handoffPath
      );

      process.exit(1);
    }


    try {

      postData =
        JSON.parse(
          fs.readFileSync(
            handoffPath,
            'utf8'
          )
        );

    } catch (error) {

      console.error(
        '[Sender] Invalid today_post.json:',
        error.message
      );

      process.exit(1);
    }


    if (
      !postData.poster_path ||
      !postData.caption
    ) {

      console.error(
        '[Sender] today_post.json is missing poster_path or caption.'
      );

      process.exit(1);
    }


    if (
      !fs.existsSync(
        postData.poster_path
      )
    ) {

      console.error(
        '[Sender] Poster file does not exist:',
        postData.poster_path
      );

      process.exit(1);
    }
  }


  // ==========================================================
  // PRODUCTION DRY-RUN
  // ==========================================================

  const productionDryRun =
    !probeMode &&
    (
      postData?.dry_run === true ||
      process.env.DRY_RUN ===
        'true'
    );


  if (
    !testMode &&
    productionDryRun
  ) {

    console.log(
      '[Sender] ===== DRY RUN MODE ====='
    );

    console.log(
      '[Sender] Would send to:',
      targetChatId
    );

    console.log(
      '[Sender] Poster:',
      postData.poster_path
    );


    await updateFirebase(
      'generated',
      {
        dry_run_completed_at:
          new Date()
            .toISOString(),
      }
    );


    console.log(
      '[Sender] Dry run complete.'
    );

    return;
  }


  // ==========================================================
  // CONNECT
  // ==========================================================

  console.log('');

  console.log(
    '[Sender] Connecting to WhatsApp...'
  );


  const client =
    createClient();


  try {

    await connectClient(
      client,
      120_000
    );


    console.log(
      '[Sender] WhatsApp connected.'
    );


    // ========================================================
    // VERIFY TARGET
    // ========================================================

    let targetChat =
      null;


    try {

      targetChat =
        await client.getChatById(
          targetChatId
        );


    } catch (error) {

      console.warn(
        '[Sender] getChatById() failed:',
        error?.message ||
        error
      );
    }


    if (
      targetChat
    ) {

      console.log(
        `[Sender] Target confirmed: "${
          targetChat.name ||
          targetChatId
        }"`
      );


      if (
        targetChat.isReadOnly
      ) {

        throw new Error(
          'GROUP_READ_ONLY: This account cannot send to the target group.'
        );
      }

    } else {

      console.warn(
        '[Sender] Could not serialize target chat.'
      );

      console.warn(
        '[Sender] Continuing using exact Chat ID.'
      );
    }


    // ========================================================
    // TEXT PROBE
    // ========================================================

    let result;


    if (
      probeMode
    ) {

      const probeText =
        `CNEST AutoEngage connectivity test ✅\n` +
        `${new Date().toLocaleString(
          'en-IN',
          {
            timeZone:
              'Asia/Kolkata',
          }
        )}`;


      console.log('');

      console.log(
        '[Sender] 🔬 Sending TEXT probe...'
      );


      result =
        await sendAndVerify(
          client,
          targetChatId,
          probeText,
          {}
        );


    } else {

      // ======================================================
      // POSTER MEDIA
      // ======================================================

      console.log('');

      console.log(
        '[Sender] Creating poster media...'
      );


      const media =
        MessageMedia.fromFilePath(
          postData.poster_path
        );


      console.log(
        '[Sender] 🖼 Sending poster + caption...'
      );


      result =
        await sendAndVerify(
          client,
          targetChatId,
          media,
          {
            caption:
              postData.caption,
          }
        );
    }


    // ========================================================
    // VERIFIED SUCCESS
    // ========================================================

    console.log('');

    console.log(
      '[Sender] ✅ VERIFIED SEND SUCCESS'
    );

    console.log(
      '[Sender] Message ID:',
      result.messageId
    );

    console.log(
      '[Sender] Final ACK:',
      result.ack
    );


    /*
     * Give WhatsApp a few extra seconds before closing
     * Chromium/RemoteAuth.
     */
    console.log(
      `[Sender] Keeping connection alive for ${
        POST_SEND_GRACE_MS / 1000
      } seconds...`
    );


    await sleep(
      POST_SEND_GRACE_MS
    );


    // ========================================================
    // TEST RESULT
    // ========================================================

    if (
      testMode
    ) {

      const db =
        initFirebase();


      await db
        .ref(
          'cnest-auto-engage/system/last_test_send'
        )
        .set({

          type:
            probeMode
              ? 'text_probe'
              : 'poster',

          verified:
            true,

          ack:
            result.ack,

          sent_at:
            new Date()
              .toISOString(),

          chat_id:
            targetChatId,

          whatsapp_message_id:
            result.messageId,

        });


      console.log(
        '[Sender] Verified TEST result recorded in Firebase.'
      );


      return;
    }


    // ========================================================
    // PRODUCTION SUCCESS
    // ========================================================

    const db =
      initFirebase();

    const today =
      getToday();


    await db
      .ref(
        `cnest-auto-engage/posts/${today}`
      )
      .update({

        status:
          'sent',

        sent_at:
          new Date()
            .toISOString(),

        whatsapp_message_id:
          result.messageId,

        whatsapp_ack:
          result.ack,

      });


    await db
      .ref(
        'cnest-auto-engage/system'
      )
      .update({

        last_success:
          new Date()
            .toISOString(),

        last_auth_success:
          new Date()
            .toISOString(),

        needs_reauthentication:
          false,

      });


    const statRef =
      db.ref(
        'cnest-auto-engage/analytics/total_sent'
      );


    const snap =
      await statRef.get();


    await statRef.set(
      (snap.val() || 0) + 1
    );


    console.log(
      '[Sender] Production Firebase state updated.'
    );


  } catch (error) {

    const errorMessage =
      (
        error?.message ||
        String(error)
      ).slice(
        0,
        1000
      );


    console.error('');

    console.error(
      '[Sender] ❌ SEND FAILED / UNVERIFIED'
    );

    console.error(
      '[Sender]',
      errorMessage
    );


    /*
     * Important:
     * A returned message ID without ACK is NOT success.
     */
    if (
      !testMode
    ) {

      await updateFirebase(
        'failed',
        {
          error:
            errorMessage,
        }
      );
    }


    process.exitCode =
      1;


  } finally {

    console.log('');

    console.log(
      '[Sender] Closing WhatsApp client...'
    );


    try {

      await Promise.race([

        client.destroy(),

        sleep(
          10_000
        ),

      ]);

    } catch {
      // Ignore shutdown issues.
    }


    console.log(
      '[Sender] Finished.'
    );
  }
}


// ============================================================
// START
// ============================================================

main()
  .then(
    () => {

      process.exit(
        process.exitCode || 0
      );
    }
  )
  .catch(
    error => {

      console.error(
        '[Sender] Fatal error:',
        error
      );

      process.exit(1);
    }
  );