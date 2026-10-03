/**
 * CNEST AutoEngage — Reliable WhatsApp client
 *
 * Reliability goal:
 *
 * whatsapp-web.js can emit "ready" while WhatsApp Web is still
 * synchronizing/loading/navigating.
 *
 * On GitHub Actions this was happening at only 1–3% loading, and sender.js
 * immediately tried to send the poster. That caused:
 *
 *   Protocol error (Runtime.callFunctionOn):
 *   Execution context was destroyed.
 *
 * So connectClient() now waits until:
 *
 *   1) READY event has fired
 *   2) loading reaches >= 95%, OR a guarded fallback delay passes
 *   3) the main WhatsApp page stays quiet for several seconds
 *   4) client.getState() confirms CONNECTED
 *
 * Only then does sender.js continue.
 */

'use strict';

const { Client } = require('whatsapp-web.js');
const RemoteAuth = require('./durable-auth');
const { protectSession } = require('./session-lease');
const admin = require('firebase-admin');
const FirebaseRemoteStore = require('./firebase-session-store');


const SESSION_NAME = 'cnest-autoengage';

const REMOTE_SESSION_NAME =
    `RemoteAuth-${SESSION_NAME}`;



// ============================================================================
// FIREBASE
// ============================================================================

function initFirebase() {

    if (!admin.apps.length) {

        const raw =
            process.env.FIREBASE_SERVICE_ACCOUNT_JSON;

        const databaseURL =
            process.env.FIREBASE_DATABASE_URL;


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

            serviceAccount =
                JSON.parse(raw);

        } catch (err) {

            throw new Error(
                `FIREBASE_SERVICE_ACCOUNT_JSON is not valid JSON: ${err.message}`
            );
        }


        admin.initializeApp({

            credential:
                admin.credential.cert(
                    serviceAccount
                ),

            databaseURL,
        });


        console.log(
            '[WA Client] Firebase Admin SDK initialized.'
        );
    }


    return admin.database();
}



// ============================================================================
// CLIENT FACTORY
// ============================================================================

function createClient() {

    const db =
        initFirebase();


    const encKey =
        process.env.WHATSAPP_SESSION_ENCRYPTION_KEY;


    if (!encKey) {

        throw new Error(
            'WHATSAPP_SESSION_ENCRYPTION_KEY is not set.'
        );
    }


    const store =
        new FirebaseRemoteStore(
            db,
            encKey
        );


    const auth =
        new RemoteAuth({

            store,

            clientId:
                SESSION_NAME,

            backupSyncIntervalMs:
                5 * 60 * 1000,

            rmMaxRetries:
                5,
        });



    const client =
        new Client({

            authStrategy:
                auth,


            puppeteer: {

                headless:
                    true,


                /*
                 * Give Puppeteer/CDP more time on GitHub runners.
                 */
                protocolTimeout:
                    120000,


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


    return protectSession(client, db);
}



// ============================================================================
// STABLE CONNECTION WAIT
// ============================================================================

function connectClient(
    client,
    timeoutMs = 150000
) {

    return new Promise(
        (resolve, reject) => {


            const startedAt =
                Date.now();



            // ----------------------------------------------------------------
            // Stability settings
            // ----------------------------------------------------------------

            const SAFE_LOADING_PERCENT =
                95;


            /*
             * After the last loading/navigation event,
             * WhatsApp must remain quiet this long.
             */
            const QUIET_MS =
                8000;


            /*
             * Even if loading immediately reaches 95%,
             * do not accept READY instantly.
             */
            const MIN_READY_MS =
                8000;


            /*
             * Some WhatsApp sessions do not emit all loading percentages.
             *
             * Therefore, after READY has existed for 45 seconds,
             * we allow a fallback IF:
             *
             *   - the page is quiet
             *   - getState() says CONNECTED
             */
            const FALLBACK_READY_MS =
                45000;



            // ----------------------------------------------------------------
            // State
            // ----------------------------------------------------------------

            let finished =
                false;


            let readySeen =
                false;


            let readyAt =
                0;


            let latestLoadingPercent =
                -1;


            let lastActivityAt =
                Date.now();


            let checkTimer =
                null;


            let checking =
                false;


            let mainFrameHandler =
                null;


            let mainFrameHandlerAttached =
                false;



            // ----------------------------------------------------------------
            // Cleanup
            // ----------------------------------------------------------------

            function cleanup() {

                if (checkTimer) {

                    clearTimeout(
                        checkTimer
                    );

                    checkTimer =
                        null;
                }


                clearTimeout(
                    overallTimer
                );


                client.removeListener(
                    'ready',
                    onReady
                );


                client.removeListener(
                    'auth_failure',
                    onAuthFailure
                );


                client.removeListener(
                    'disconnected',
                    onDisconnected
                );


                client.removeListener(
                    'loading_screen',
                    onLoading
                );


                if (
                    mainFrameHandlerAttached &&
                    mainFrameHandler &&
                    client.pupPage &&
                    !client.pupPage.isClosed()
                ) {

                    try {

                        client.pupPage.removeListener(
                            'framenavigated',
                            mainFrameHandler
                        );

                    } catch {

                        // Best effort only.
                    }
                }
            }



            // ----------------------------------------------------------------
            // Resolve
            // ----------------------------------------------------------------

            function finishResolve() {

                if (finished) {
                    return;
                }


                finished =
                    true;


                cleanup();


                const elapsed =
                    Math.round(
                        (
                            Date.now() -
                            startedAt
                        ) / 1000
                    );


                console.log(
                    `[WA Client] ✅ Stable and connected after ${elapsed}s. Safe to send.`
                );


                console.log(
                    '[WA Client] Logged in as:',
                    client.info?.wid?.user
                );


                resolve();
            }



            // ----------------------------------------------------------------
            // Reject
            // ----------------------------------------------------------------

            function finishReject(
                error
            ) {

                if (finished) {
                    return;
                }


                finished =
                    true;


                cleanup();


                reject(
                    error
                );
            }



            // ----------------------------------------------------------------
            // Schedule stability check
            // ----------------------------------------------------------------

            function scheduleCheck(
                delayMs = 1000
            ) {

                if (finished) {
                    return;
                }


                if (checkTimer) {

                    clearTimeout(
                        checkTimer
                    );
                }


                checkTimer =
                    setTimeout(
                        checkStability,
                        delayMs
                    );
            }



            // ----------------------------------------------------------------
            // Stability test
            // ----------------------------------------------------------------

            async function checkStability() {

                if (
                    finished ||
                    !readySeen ||
                    checking
                ) {

                    return;
                }


                checking =
                    true;


                try {

                    const now =
                        Date.now();


                    const readyFor =
                        now -
                        readyAt;


                    const quietFor =
                        now -
                        lastActivityAt;



                    const loadingReachedSafePoint =

                        latestLoadingPercent >=
                        SAFE_LOADING_PERCENT;



                    const normalReadyWindow =

                        loadingReachedSafePoint &&

                        readyFor >=
                        MIN_READY_MS &&

                        quietFor >=
                        QUIET_MS;



                    const guardedFallbackWindow =

                        readyFor >=
                        FALLBACK_READY_MS &&

                        quietFor >=
                        QUIET_MS;



                    if (
                        !normalReadyWindow &&
                        !guardedFallbackWindow
                    ) {

                        scheduleCheck(
                            1000
                        );

                        return;
                    }



                    // --------------------------------------------------------
                    // Ask WhatsApp itself whether it is CONNECTED.
                    // --------------------------------------------------------

                    let state =
                        null;


                    try {

                        state =
                            await client.getState();

                    } catch (err) {

                        /*
                         * If getState itself is interrupted by a browser
                         * navigation/context replacement, then WhatsApp
                         * obviously is NOT stable enough to send yet.
                         */

                        lastActivityAt =
                            Date.now();


                        console.warn(
                            '[WA Client] Stability probe interrupted; waiting for page to settle:',
                            err?.message ||
                            err
                        );


                        scheduleCheck(
                            2000
                        );


                        return;
                    }



                    console.log(

                        `[WA Client] Stability check | ` +

                        `loading=${latestLoadingPercent}% | ` +

                        `state=${state} | ` +

                        `quiet=${Math.round(
                            quietFor / 1000
                        )}s`
                    );



                    if (
                        state ===
                        'CONNECTED'
                    ) {

                        finishResolve();

                        return;
                    }



                    /*
                     * READY event happened, but the internal WhatsApp
                     * state still is not CONNECTED.
                     */

                    lastActivityAt =
                        Date.now();


                    console.log(
                        `[WA Client] State is ${state || 'unknown'}; waiting before send.`
                    );


                    scheduleCheck(
                        2000
                    );


                } finally {

                    checking =
                        false;
                }
            }



            // ----------------------------------------------------------------
            // Track main-frame navigation
            // ----------------------------------------------------------------

            function attachMainFrameWatch() {

                if (
                    mainFrameHandlerAttached ||
                    !client.pupPage ||
                    client.pupPage.isClosed()
                ) {

                    return;
                }



                mainFrameHandler =
                    frame => {

                        try {

                            if (
                                frame ===
                                client.pupPage.mainFrame()
                            ) {

                                lastActivityAt =
                                    Date.now();


                                if (readySeen) {

                                    console.log(
                                        '[WA Client] Main-frame navigation detected; extending stability wait.'
                                    );
                                }
                            }

                        } catch {

                            // Observer only.
                        }
                    };



                client.pupPage.on(
                    'framenavigated',
                    mainFrameHandler
                );


                mainFrameHandlerAttached =
                    true;
            }



            // ----------------------------------------------------------------
            // Loading handler
            // ----------------------------------------------------------------

            function onLoading(
                percent,
                msg
            ) {

                const parsed =
                    Number(percent);


                if (
                    Number.isFinite(
                        parsed
                    )
                ) {

                    latestLoadingPercent =
                        parsed;
                }


                lastActivityAt =
                    Date.now();


                console.log(
                    `[WA Client] Loading: ${percent}% — ${msg}`
                );


                if (readySeen) {

                    scheduleCheck(
                        1000
                    );
                }
            }



            // ----------------------------------------------------------------
            // READY event
            // ----------------------------------------------------------------

            function onReady() {

                if (finished) {
                    return;
                }


                readySeen =
                    true;


                readyAt =
                    Date.now();


                lastActivityAt =
                    Date.now();


                attachMainFrameWatch();


                console.log(
                    '[WA Client] READY event received.'
                );


                console.log(
                    '[WA Client] Waiting for WhatsApp loading/navigation to settle before sending...'
                );


                scheduleCheck(
                    1000
                );
            }



            // ----------------------------------------------------------------
            // Auth failure
            // ----------------------------------------------------------------

            function onAuthFailure(
                msg
            ) {

                finishReject(

                    new Error(
                        `AUTH_FAILURE: ${msg}`
                    )
                );
            }



            // ----------------------------------------------------------------
            // Disconnect
            // ----------------------------------------------------------------

            function onDisconnected(
                reason
            ) {

                console.warn(
                    '[WA Client] Disconnected:',
                    reason
                );


                /*
                 * Before stable connection is confirmed,
                 * disconnection is fatal.
                 */
                if (!finished) {

                    finishReject(

                        new Error(
                            `WhatsApp disconnected before stable connection: ${reason}`
                        )
                    );
                }
            }



            // ----------------------------------------------------------------
            // Overall timeout
            // ----------------------------------------------------------------

            const overallTimer =
                setTimeout(
                    () => {

                        finishReject(

                            new Error(
                                `WhatsApp did not reach a stable CONNECTED state within ${timeoutMs}ms`
                            )
                        );

                    },

                    timeoutMs
                );



            // ----------------------------------------------------------------
            // Event listeners
            // ----------------------------------------------------------------

            client.on(
                'ready',
                onReady
            );


            client.on(
                'auth_failure',
                onAuthFailure
            );


            client.on(
                'disconnected',
                onDisconnected
            );


            client.on(
                'loading_screen',
                onLoading
            );



            // ----------------------------------------------------------------
            // Start WhatsApp
            // ----------------------------------------------------------------

            client
                .initialize()

                .then(
                    () => {

                        /*
                         * initialize() may resolve before READY.
                         * Event handlers above control the real connection gate.
                         */

                        attachMainFrameWatch();
                    }
                )

                .catch(
                    err => {

                        finishReject(
                            err
                        );
                    }
                );
        }
    );
}



// ============================================================================
// EXPORTS
// ============================================================================

module.exports = {

    createClient,

    connectClient,

    SESSION_NAME,

    REMOTE_SESSION_NAME,

    initFirebase,
};
