'use strict';

const fs = require('fs');
const path = require('path');

const clientPath = path.resolve(
    'node_modules',
    'whatsapp-web.js',
    'src',
    'Client.js'
);

const packagePath = path.resolve(
    'node_modules',
    'whatsapp-web.js',
    'package.json'
);

console.log('='.repeat(70));
console.log('CNEST AutoEngage — WhatsApp Navigation Patch V3');
console.log('='.repeat(70));
console.log('');


// ============================================================================
// CHECK
// ============================================================================

if (!fs.existsSync(clientPath)) {
    console.error('❌ Client.js not found.');
    process.exit(1);
}

if (!fs.existsSync(packagePath)) {
    console.error('❌ whatsapp-web.js package.json not found.');
    process.exit(1);
}


const pkg = JSON.parse(
    fs.readFileSync(
        packagePath,
        'utf8'
    )
);


console.log(
    `Detected whatsapp-web.js: ${pkg.version}`
);


if (pkg.version !== '1.34.7') {

    console.error(
        '❌ This patch supports whatsapp-web.js 1.34.7 only.'
    );

    process.exit(1);
}


// ============================================================================
// LOAD
// ============================================================================

const original =
    fs.readFileSync(
        clientPath,
        'utf8'
    );


const usesCRLF =
    original.includes('\r\n');


let source =
    original.replace(
        /\r\n/g,
        '\n'
    );


let changes = 0;


// ============================================================================
// PATCH 1
//
// Wrap inject() with automatic navigation retry.
//
// Original:
//     async inject() {
//
// Becomes:
//     async inject() { retry wrapper }
//     async _cnestInjectOnce() { original implementation }
// ============================================================================

if (
    !source.includes(
        'CNEST_NAV_RETRY_WRAPPER'
    )
) {

    const injectMarker =
        '    async inject() {';


    const injectPos =
        source.indexOf(
            injectMarker
        );


    if (injectPos === -1) {

        console.error(
            '❌ Could not locate Client.inject().'
        );

        process.exit(1);
    }


    const replacement =
`    // CNEST_NAV_RETRY_WRAPPER
    //
    // WhatsApp Web can internally navigate while RemoteAuth/IndexedDB is
    // restoring. That destroys Puppeteer's current execution context.
    //
    // Instead of crashing the whole process, retry injection after the
    // replacement browser context becomes stable.
    async inject() {

        const maxAttempts = 4;


        for (
            let attempt = 1;
            attempt <= maxAttempts;
            attempt++
        ) {

            try {

                return await this._cnestInjectOnce();


            } catch (err) {

                const message =
                    String(
                        err?.message ||
                        err ||
                        ''
                    );


                const recoverable =
                    /Execution context was destroyed|Cannot find context with specified id|most likely because of a navigation|Inspected target navigated or closed|auth timeout/i
                        .test(
                            message
                        );


                if (
                    !recoverable ||
                    attempt >= maxAttempts
                ) {

                    throw err;
                }


                const waitMs =
                    attempt * 1500;


                console.warn(
                    \`[WWebJS] Injection interrupted by navigation — retry \${attempt + 1}/\${maxAttempts} in \${waitMs}ms\`
                );


                await new Promise(
                    resolve =>
                        setTimeout(
                            resolve,
                            waitMs
                        )
                );


                if (
                    !this.pupPage ||
                    this.pupPage.isClosed()
                ) {

                    throw err;
                }


                /*
                 * Wait for the new document/execution context.
                 */
                await this.pupPage
                    .waitForFunction(
                        () =>
                            document.readyState === 'interactive' ||
                            document.readyState === 'complete',
                        {
                            timeout: 15000,
                        }
                    )
                    .catch(
                        () => {}
                    );
            }
        }
    }


    async _cnestInjectOnce() {`;


    source =
        source.replace(
            injectMarker,
            replacement
        );


    changes += 1;

    console.log(
        '✅ Added navigation retry wrapper around Client.inject()'
    );

} else {

    console.log(
        '✅ Navigation retry wrapper already installed'
    );
}


// ============================================================================
// PATCH 2
//
// Debug.VERSION wait
// ============================================================================

if (
    !source.includes(
        'CNEST_NAV_DEBUG_WAIT'
    )
) {

    const injectStart =
        source.indexOf(
            '    async _cnestInjectOnce() {'
        );


    const start =
        source.indexOf(
            '        let start = Date.now();',
            injectStart
        );


    const end =
        source.indexOf(
            '        await this.setDeviceName(',
            start
        );


    if (
        start === -1 ||
        end === -1
    ) {

        console.error(
            '❌ Could not locate Debug.VERSION polling block.'
        );

        process.exit(1);
    }


    const replacement =
`        // CNEST_NAV_DEBUG_WAIT
        //
        // waitForFunction survives execution-context replacement.
        const authTimeout =
            this.options.authTimeoutMs ||
            30000;


        await this.pupPage
            .waitForFunction(
                'window.Debug?.VERSION != undefined',
                {
                    timeout:
                        authTimeout,
                }
            )
            .catch(
                () => {
                    throw 'auth timeout';
                }
            );


`;


    source =
        source.slice(
            0,
            start
        ) +

        replacement +

        source.slice(
            end
        );


    changes += 1;


    console.log(
        '✅ Debug.VERSION wait converted to waitForFunction()'
    );

} else {

    console.log(
        '✅ Debug.VERSION patch already installed'
    );
}


// ============================================================================
// PATCH 3
//
// Socket state wait
// ============================================================================

if (
    !source.includes(
        'CNEST_NAV_SOCKET_WAIT'
    )
) {

    const injectStart =
        source.indexOf(
            '    async _cnestInjectOnce() {'
        );


    const start =
        source.indexOf(
            '        const needAuthentication = await this.pupPage.evaluate(async () => {',
            injectStart
        );


    const end =
        source.indexOf(
            '        if (needAuthentication) {',
            start
        );


    if (
        start === -1 ||
        end === -1
    ) {

        console.error(
            '❌ Could not locate WhatsApp socket authentication wait.'
        );

        process.exit(1);
    }


    const replacement =
`        // CNEST_NAV_SOCKET_WAIT
        //
        // The old implementation kept a single page.evaluate() alive while
        // WhatsApp changed connection state. Internal navigation could destroy
        // that execution context.
        //
        // waitForFunction() reevaluates inside the replacement context.

        const needAuthHandle =
            await this.pupPage
                .waitForFunction(
                    () => {

                        const state =
                            window.require?.(
                                'WAWebSocketModel'
                            )?.Socket?.state;


                        if (
                            !state ||
                            state === 'OPENING' ||
                            state === 'UNLAUNCHED' ||
                            state === 'PAIRING'
                        ) {

                            return false;
                        }


                        return {
                            need:
                                state === 'UNPAIRED' ||
                                state === 'UNPAIRED_IDLE',

                            state,
                        };
                    },

                    {
                        timeout:
                            authTimeout,
                    }
                );


        const needAuthResult =
            await needAuthHandle.jsonValue();


        const needAuthentication =
            Boolean(
                needAuthResult?.need
            );


`;


    source =
        source.slice(
            0,
            start
        ) +

        replacement +

        source.slice(
            end
        );


    changes += 1;


    console.log(
        '✅ WhatsApp socket wait converted to waitForFunction()'
    );

} else {

    console.log(
        '✅ Socket wait patch already installed'
    );
}


// ============================================================================
// PATCH 4
//
// window.WWebJS readiness wait
// ============================================================================

if (
    !source.includes(
        'CNEST_NAV_WWEBJS_WAIT'
    )
) {

    const injectStart =
        source.indexOf(
            '    async _cnestInjectOnce() {'
        );


    const loadUtilsPos =
        source.indexOf(
            'await this.pupPage.evaluate(LoadUtils);',
            injectStart
        );


    if (loadUtilsPos === -1) {

        console.error(
            '❌ Could not locate LoadUtils section.'
        );

        process.exit(1);
    }


    const start =
        source.indexOf(
            '                    let start = Date.now();',
            loadUtilsPos
        );


    const end =
        source.indexOf(
`                    /**
                     * Current connection information`,
            start
        );


    if (
        start === -1 ||
        end === -1
    ) {

        console.error(
            '❌ Could not locate WWebJS readiness polling block.'
        );

        process.exit(1);
    }


    const replacement =
`                    // CNEST_NAV_WWEBJS_WAIT
                    //
                    // Navigation-safe replacement for page.evaluate polling.

                    await this.pupPage
                        .waitForFunction(
                            'window.WWebJS != undefined',
                            {
                                timeout: 30000,
                            }
                        )
                        .catch(
                            () => {
                                throw 'ready timeout';
                            }
                        );


`;


    source =
        source.slice(
            0,
            start
        ) +

        replacement +

        source.slice(
            end
        );


    changes += 1;


    console.log(
        '✅ WWebJS ready wait converted to waitForFunction()'
    );

} else {

    console.log(
        '✅ WWebJS ready patch already installed'
    );
}


// ============================================================================
// VERIFY BEFORE WRITE
// ============================================================================

const markers = [
    'CNEST_NAV_RETRY_WRAPPER',
    'CNEST_NAV_DEBUG_WAIT',
    'CNEST_NAV_SOCKET_WAIT',
    'CNEST_NAV_WWEBJS_WAIT',
];


for (
    const marker of markers
) {

    if (
        !source.includes(
            marker
        )
    ) {

        console.error(
            `❌ Verification failed: ${marker}`
        );

        console.error(
            'NO FILE WAS WRITTEN.'
        );

        process.exit(1);
    }
}


// ============================================================================
// BACKUP
// ============================================================================

const backupPath =
    clientPath +
    '.before-cnest-nav-v3.bak';


if (
    !fs.existsSync(
        backupPath
    )
) {

    fs.copyFileSync(
        clientPath,
        backupPath
    );


    console.log('');
    console.log(
        'Backup created:'
    );

    console.log(
        backupPath
    );
}


// ============================================================================
// WRITE
// ============================================================================

if (usesCRLF) {

    source =
        source.replace(
            /\n/g,
            '\r\n'
        );
}


fs.writeFileSync(
    clientPath,
    source,
    'utf8'
);


// ============================================================================
// VERIFY AFTER WRITE
// ============================================================================

const verify =
    fs.readFileSync(
        clientPath,
        'utf8'
    );


for (
    const marker of markers
) {

    if (
        !verify.includes(
            marker
        )
    ) {

        console.error(
            `❌ Post-write verification failed: ${marker}`
        );

        process.exit(1);
    }
}


console.log('');
console.log(
    '='.repeat(70)
);

console.log(
    '✅ WHATSAPP NAVIGATION PATCH V3 INSTALLED'
);

console.log(
    '='.repeat(70)
);

console.log('');
console.log(
    `Changes applied: ${changes}`
);

console.log('');
console.log(
    'Next command:'
);

console.log('');
console.log(
    'npx patch-package whatsapp-web.js'
);