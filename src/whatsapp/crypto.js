/**
 * AES-256-GCM utilities for encrypted
 * WhatsApp session storage.
 */
'use strict';

const crypto =
  require('crypto');


const ALGORITHM =
  'aes-256-gcm';

const IV_LENGTH =
  12;

const TAG_LENGTH =
  16;

const KEY_LENGTH =
  32;


// --------------------------------------------------
// Validate / derive encryption key
// --------------------------------------------------

function deriveKey(hexKey) {

  if (
    typeof hexKey !== 'string' ||
    !/^[0-9a-fA-F]{64}$/.test(hexKey)
  ) {
    throw new Error(
      'WHATSAPP_SESSION_ENCRYPTION_KEY must be exactly 64 hexadecimal characters (32 bytes).'
    );
  }


  const key =
    Buffer.from(
      hexKey,
      'hex'
    );


  if (
    key.length !== KEY_LENGTH
  ) {
    throw new Error(
      'Invalid WhatsApp session encryption key length.'
    );
  }


  return key;
}


// --------------------------------------------------
// Encrypt
// --------------------------------------------------

function encrypt(
  plainBuffer,
  hexKey
) {

  if (
    !Buffer.isBuffer(
      plainBuffer
    )
  ) {
    throw new TypeError(
      'encrypt() expects a Buffer.'
    );
  }


  const key =
    deriveKey(
      hexKey
    );


  const iv =
    crypto.randomBytes(
      IV_LENGTH
    );


  const cipher =
    crypto.createCipheriv(
      ALGORITHM,
      key,
      iv
    );


  const encrypted =
    Buffer.concat([
      cipher.update(
        plainBuffer
      ),

      cipher.final(),
    ]);


  const tag =
    cipher.getAuthTag();


  return Buffer
    .concat([
      iv,
      tag,
      encrypted,
    ])
    .toString(
      'base64'
    );
}


// --------------------------------------------------
// Decrypt
// --------------------------------------------------

function decrypt(
  encryptedBase64,
  hexKey
) {

  const key =
    deriveKey(
      hexKey
    );


  if (
    typeof encryptedBase64 !== 'string' ||
    !encryptedBase64
  ) {
    throw new Error(
      'Encrypted session payload is empty.'
    );
  }


  const combined =
    Buffer.from(
      encryptedBase64,
      'base64'
    );


  if (
    combined.length <
    IV_LENGTH +
    TAG_LENGTH +
    1
  ) {
    throw new Error(
      'Encrypted session payload is invalid or truncated.'
    );
  }


  const iv =
    combined.subarray(
      0,
      IV_LENGTH
    );


  const tag =
    combined.subarray(
      IV_LENGTH,
      IV_LENGTH +
      TAG_LENGTH
    );


  const ciphertext =
    combined.subarray(
      IV_LENGTH +
      TAG_LENGTH
    );


  const decipher =
    crypto.createDecipheriv(
      ALGORITHM,
      key,
      iv
    );


  decipher.setAuthTag(
    tag
  );


  return Buffer.concat([
    decipher.update(
      ciphertext
    ),

    decipher.final(),
  ]);
}


// --------------------------------------------------
// Generate new key
// --------------------------------------------------

function generateKey() {
  return crypto
    .randomBytes(
      KEY_LENGTH
    )
    .toString(
      'hex'
    );
}


// --------------------------------------------------
// Print key helper
// --------------------------------------------------

function printKey() {
  console.log(
    'Generated encryption key (store as WHATSAPP_SESSION_ENCRYPTION_KEY):'
  );

  console.log(
    generateKey()
  );
}


// --------------------------------------------------
// SHA-256 integrity hash
// --------------------------------------------------

function sha256(buffer) {
  return crypto
    .createHash(
      'sha256'
    )
    .update(
      buffer
    )
    .digest(
      'hex'
    );
}


module.exports = {
  encrypt,
  decrypt,
  generateKey,
  printKey,
  sha256,
};