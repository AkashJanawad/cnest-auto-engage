/**
 * CNEST AutoEngage — Raw WhatsApp Group Discovery
 *
 * Purpose:
 * whatsapp-web.js getChats() may silently skip chats that fail
 * getChatModel() serialization.
 *
 * This utility reads WhatsApp Web's raw Chat collection directly,
 * so we can still discover newly-created/problematic groups.
 */

'use strict';

require('dotenv').config();

const {
  createClient,
  connectClient,
} = require('./client');


// ============================================================
// TARGET
// ============================================================

const TARGET_GROUP_NAME =
  process.env.WA_DISCOVER_GROUP_NAME ||
  'Updates_Automation_Testing';


// ============================================================
// HELPERS
// ============================================================

function sleep(ms) {
  return new Promise(
    resolve => setTimeout(resolve, ms)
  );
}


function normalize(value) {
  return String(value || '')
    .trim()
    .toLowerCase()
    .replace(/[_\-\s]+/g, ' ')
    .replace(/\s+/g, ' ');
}


function printGroup(group) {
  console.log('─'.repeat(70));

  console.log(
    'Name:          ',
    group.name || '(name not loaded)'
  );

  console.log(
    'Raw Title:     ',
    group.rawTitle || '(none)'
  );

  console.log(
    'Chat ID:       ',
    group.id || '(ID not loaded)'
  );

  console.log(
    'Serialization: ',
    group.status
  );

  if (group.error) {
    console.log(
      'Error:         ',
      group.error
    );
  }

  console.log('─'.repeat(70));
}


// ============================================================
// MAIN
// ============================================================

async function main() {

  console.log(
    '='.repeat(70)
  );

  console.log(
    'CNEST AutoEngage — RAW WhatsApp Group Discovery'
  );

  console.log(
    '='.repeat(70)
  );

  console.log('');

  console.log(
    `Looking specifically for: "${TARGET_GROUP_NAME}"`
  );

  console.log('');

  const client =
    createClient();


  try {

    // --------------------------------------------------------
    // CONNECT
    // --------------------------------------------------------

    await connectClient(
      client,
      120_000
    );


    console.log('');

    console.log(
      '[Discovery] WhatsApp connected.'
    );

    console.log(
      '[Discovery] Waiting 10 seconds for internal collections...'
    );


    await sleep(
      10_000
    );


    // --------------------------------------------------------
    // RAW WHATSAPP WEB STORE SCAN
    // --------------------------------------------------------

    console.log(
      '[Discovery] Reading raw WhatsApp Chat collection...'
    );


    const result =
      await client.pupPage.evaluate(
        async targetName => {

          function normalizeInside(value) {

            return String(value || '')
              .trim()
              .toLowerCase()
              .replace(
                /[_\-\s]+/g,
                ' '
              )
              .replace(
                /\s+/g,
                ' '
              );
          }


          const targetNormalized =
            normalizeInside(
              targetName
            );


          const WACollections =
            window.require(
              'WAWebCollections'
            );


          if (
            !WACollections ||
            !WACollections.Chat
          ) {
            throw new Error(
              'WAWebCollections.Chat is unavailable.'
            );
          }


          const rawChats =
            WACollections
              .Chat
              .getModelsArray();


          const groups =
            [];


          for (
            const chat
            of rawChats
          ) {

            // ------------------------------------------
            // Extract raw ID without calling
            // WWebJS.getChatModel()
            // ------------------------------------------

            let rawId =
              '';


            try {

              rawId =
                chat?.id?._serialized ??
                chat?.id?.$1 ??
                '';

            } catch {
              rawId = '';
            }


            // ------------------------------------------
            // Extract raw title
            // ------------------------------------------

            let rawTitle =
              '';


            try {

              rawTitle =
                chat?.formattedTitle ??
                chat?.name ??
                chat?.groupMetadata?.subject ??
                chat?.groupMetadata?.name ??
                '';

            } catch {
              rawTitle = '';
            }


            // ------------------------------------------
            // Determine whether this is a group
            // ------------------------------------------

            let isGroup =
              false;


            try {

              isGroup =
                Boolean(
                  chat?.groupMetadata
                ) ||

                String(
                  rawId
                ).endsWith(
                  '@g.us'
                ) ||

                chat?.id?.server ===
                  'g.us';

            } catch {
              // ignore
            }


            if (!isGroup) {
              continue;
            }


            // ------------------------------------------
            // Test normal whatsapp-web.js serialization
            // individually.
            //
            // If this fails, we still keep raw ID/title.
            // ------------------------------------------

            let status =
              'RAW_ONLY';


            let modelName =
              '';


            let modelId =
              '';


            let serializationError =
              '';


            try {

              const model =
                await window
                  .WWebJS
                  .getChatModel(
                    chat
                  );


              if (model) {

                status =
                  'OK';


                modelName =
                  model.name ??
                  model.formattedTitle ??
                  '';


                modelId =
                  model?.id?._serialized ??
                  model?.id?.$1 ??
                  '';

              }

            } catch (error) {

              status =
                'SERIALIZATION_FAILED';


              serializationError =
                String(
                  error?.message ||
                  error ||
                  'Unknown serialization error'
                )
                .slice(
                  0,
                  250
                );
            }


            const finalName =
              modelName ||
              rawTitle;


            const finalId =
              modelId ||
              rawId;


            const normalizedName =
              normalizeInside(
                finalName
              );


            const matchesTarget =

              normalizedName ===
                targetNormalized ||

              normalizedName.includes(
                targetNormalized
              ) ||

              (
                normalizedName &&
                targetNormalized.includes(
                  normalizedName
                )
              );


            groups.push({

              id:
                finalId,

              name:
                finalName,

              rawTitle,

              status,

              error:
                serializationError,

              matchesTarget,

            });

          }


          return {

            totalRawChats:
              rawChats.length,

            groups,

          };

        },

        TARGET_GROUP_NAME
      );


    // --------------------------------------------------------
    // RESULTS
    // --------------------------------------------------------

    console.log('');

    console.log(
      `[Discovery] Raw WhatsApp chats: ${result.totalRawChats}`
    );

    console.log(
      `[Discovery] Raw groups detected: ${result.groups.length}`
    );


    const matches =
      result.groups.filter(
        group =>
          group.matchesTarget
      );


    // ========================================================
    // EXACT TARGET FOUND
    // ========================================================

    if (
      matches.length >
      0
    ) {

      console.log('');

      console.log(
        '🎯 TARGET GROUP FOUND IN RAW WHATSAPP STORE!'
      );

      console.log(
        '='.repeat(70)
      );


      for (
        const group
        of matches
      ) {

        printGroup(
          group
        );
      }


      const usable =
        matches.find(
          group =>
            group.id &&
            group.id.endsWith(
              '@g.us'
            )
        );


      if (
        usable
      ) {

        console.log('');

        console.log(
          '✅ TEST GROUP CHAT ID:'
        );

        console.log('');

        console.log(
          usable.id
        );

        console.log('');

        console.log(
          'Copy this ID, but DO NOT send anything yet.'
        );

      } else {

        console.log('');

        console.log(
          '⚠ Group name was found, but its @g.us ID was not available.'
        );
      }


      return;
    }


    // ========================================================
    // TARGET NAME NOT FOUND
    //
    // Show chats that normal whatsapp-web.js is skipping.
    // ========================================================

    console.log('');

    console.log(
      `❌ "${TARGET_GROUP_NAME}" was not found by name in the raw store.`
    );


    const failedGroups =
      result.groups.filter(
        group =>
          group.status ===
          'SERIALIZATION_FAILED'
      );


    console.log('');

    console.log(
      `Groups skipped because serialization failed: ${failedGroups.length}`
    );


    if (
      failedGroups.length >
      0
    ) {

      console.log('');

      console.log(
        'These groups are especially important:'
      );


      for (
        const group
        of failedGroups
      ) {

        printGroup(
          group
        );
      }
    }


    // --------------------------------------------------------
    // Also search partial words
    // --------------------------------------------------------

    const targetWords =
      normalize(
        TARGET_GROUP_NAME
      )
      .split(' ')
      .filter(
        word =>
          word.length >= 4
      );


    const partialMatches =
      result.groups.filter(
        group => {

          const name =
            normalize(
              group.name ||
              group.rawTitle
            );


          return targetWords.some(
            word =>
              name.includes(
                word
              )
          );

        }
      );


    if (
      partialMatches.length >
      0
    ) {

      console.log('');

      console.log(
        '='.repeat(70)
      );

      console.log(
        'POSSIBLE PARTIAL-NAME MATCHES'
      );

      console.log(
        '='.repeat(70)
      );


      for (
        const group
        of partialMatches
      ) {

        printGroup(
          group
        );
      }
    }


  } catch (error) {

    console.error('');

    console.error(
      '[Discovery] FAILED:'
    );

    console.error(
      error?.stack ||
      error?.message ||
      error
    );


    process.exitCode =
      1;


  } finally {

    console.log('');

    console.log(
      '[Discovery] Closing WhatsApp client...'
    );


    try {

      await Promise.race([

        client.destroy(),

        new Promise((_, reject) => setTimeout(() => reject(new Error('Session checkpoint timed out')), 600_000)),

      ]);

    } catch (error) {
      console.error('[Discovery] Session checkpoint failed:', error.message);
      process.exitCode = 1;
    }


    console.log(
      '[Discovery] Finished.'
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
        process.exitCode ||
        0
      );
    }
  )
  .catch(
    error => {

      console.error(
        'Unhandled error:',
        error
      );

      process.exit(
        1
      );
    }
  );