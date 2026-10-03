/**
 * Firebase RemoteAuth store for CNEST AutoEngage.
 *
 * Stores whatsapp-web.js RemoteAuth ZIP files in Firebase RTDB
 * using:
 *
 *   ZIP
 *    ↓
 *   AES-256-GCM
 *    ↓
 *   Base64
 *    ↓
 *   individually uploaded Firebase chunks
 *
 * IMPORTANT:
 * Firebase SDK writes are limited to 16 MB, so the complete
 * encrypted WhatsApp session must NEVER be uploaded using one
 * giant .set().
 */
'use strict';

const fs = require('fs');
const path = require('path');

const {
  encrypt,
  decrypt,
  sha256,
} = require('./crypto');


// --------------------------------------------------
// Configuration
// --------------------------------------------------

// 512 KB text chunks.
//
// Well below:
// - Firebase 16 MB SDK single-write limit
// - Firebase 10 MB maximum string size
const CHUNK_SIZE_CHARS =
  512 * 1024;


class FirebaseRemoteStore {

  constructor(
    firebaseDb,
    encryptionKey,
    basePath =
      'cnest-auto-engage/whatsapp_session'
  ) {
    this.db =
      firebaseDb;

    this.encryptionKey =
      encryptionKey;

    this.basePath =
      basePath;
  }


  // ==================================================
  // Helpers
  // ==================================================

  _ref(subPath = '') {

    const suffix =
      subPath
        ? `/${subPath}`
        : '';

    return this.db.ref(
      `${this.basePath}${suffix}`
    );
  }


  _log(message) {

    console.log(
      `[FirebaseStore] ${message}`
    );
  }


  _warn(message) {

    console.warn(
      `[FirebaseStore] WARN: ${message}`
    );
  }


  _error(message) {

    console.error(
      `[FirebaseStore] ERROR: ${message}`
    );
  }


  _getSession(options) {

    if (
      typeof options === 'string'
    ) {
      return options;
    }


    if (
      options &&
      typeof options.session === 'string'
    ) {
      return options.session;
    }


    throw new Error(
      'RemoteAuth store call is missing the session name.'
    );
  }


  /**
   * Find the ZIP created by whatsapp-web.js RemoteAuth.
   *
   * Current whatsapp-web.js:
   *   .wwebjs_auth/RemoteAuth-xxxx.zip
   *
   * Older versions may use:
   *   ./RemoteAuth-xxxx.zip
   */
  _findSessionZip(session) {

    const filename =
      `${session}.zip`;


    const candidates = [

      path.resolve(
        '.wwebjs_auth',
        filename
      ),

      path.resolve(
        filename
      ),

    ];


    for (
      const candidate
      of candidates
    ) {

      if (
        fs.existsSync(candidate)
      ) {
        return candidate;
      }
    }


    return null;
  }


  /**
   * Generate a unique ID for one complete uploaded
   * WhatsApp session generation.
   */
  _newGenerationId() {

    return (
      Date.now().toString(36) +
      '-' +
      Math.random()
        .toString(36)
        .slice(2, 10)
    );
  }


  /**
   * Delete one generation chunk-by-chunk.
   *
   * We intentionally DO NOT remove a huge parent node
   * in one operation because that can also hit Firebase's
   * write-size limits.
   */
  async _deleteGeneration(
    generation
  ) {

    if (!generation) {
      return;
    }


    const chunksRef = this._ref(`generations/${generation}/chunks`);
    const metadata = (await this._ref(`generations/${generation}/metadata`).get()).val();
    // Completed generations have deterministic chunk keys. Never download an
    // entire encrypted archive just to find the keys needed for deletion.
    const keys = metadata?.chunk_count
      ? Array.from({ length: metadata.chunk_count }, (_, index) => String(index + 1).padStart(4, '0'))
      : Object.keys((await chunksRef.get()).val() || {});
    for (let offset = 0; offset < keys.length; offset += 4) {
      const results = await Promise.allSettled(keys.slice(offset, offset + 4).map(key => chunksRef.child(key).remove()));
      const failure = results.find(result => result.status === 'rejected');
      if (failure) throw failure.reason;
    }

    await this
      ._ref(
        `generations/${generation}/metadata`
      )
      .remove();


    await this
      ._ref(
        `generations/${generation}`
      )
      .remove()
      .catch(
        () => {}
      );
  }


  // ==================================================
  // sessionExists()
  // ==================================================

  async sessionExists(options) {

    const session =
      this._getSession(
        options
      );


    try {

      const snap =
        await this
          ._ref('metadata')
          .get();


      if (
        !snap.exists()
      ) {

        return false;
      }


      const metadata =
        snap.val() || {};


      if (
        metadata.session &&
        metadata.session !== session
      ) {

        return false;
      }


      return Boolean(

        metadata.version &&

        metadata.active_generation &&

        metadata.chunk_count &&

        metadata.hash

      );


    } catch (error) {

      this._error(
        `sessionExists failed: ${error.message}`
      );


      throw error;
    }
  }


  // ==================================================
  // save()
  // ==================================================

  async save(options) {

    const session =
      this._getSession(
        options
      );


    this._log(
      `Saving session "${session}" to Firebase...`
    );


    // --------------------------------------------------
    // Find ZIP created by RemoteAuth
    // --------------------------------------------------

    const zipPath =
      this._findSessionZip(
        session
      );


    if (!zipPath) {

      throw new Error(
        'RemoteAuth ZIP not found. Checked: ' +
        `${path.resolve('.wwebjs_auth', `${session}.zip`)} and ` +
        `${path.resolve(`${session}.zip`)}`
      );
    }


    this._log(
      `RemoteAuth ZIP found: ${zipPath}`
    );


    // --------------------------------------------------
    // Read ZIP
    // --------------------------------------------------

    const rawBuffer =
      fs.readFileSync(
        zipPath
      );


    if (
      !rawBuffer.length
    ) {

      throw new Error(
        'RemoteAuth ZIP exists but is empty.'
      );
    }


    this._log(
      `Session ZIP size: ${rawBuffer.length} bytes`
    );


    // --------------------------------------------------
    // Integrity hash BEFORE encryption
    // --------------------------------------------------

    const hash =
      sha256(
        rawBuffer
      );


    // --------------------------------------------------
    // Encrypt
    // --------------------------------------------------

    this._log(
      'Encrypting WhatsApp session...'
    );


    const encryptedBase64 =
      encrypt(
        rawBuffer,
        this.encryptionKey
      );


    this._log(
      `Encrypted payload size: ${encryptedBase64.length} characters`
    );


    // --------------------------------------------------
    // Split payload
    // --------------------------------------------------

    const chunks =
      [];


    for (
      let offset = 0;
      offset < encryptedBase64.length;
      offset += CHUNK_SIZE_CHARS
    ) {

      chunks.push(

        encryptedBase64.slice(
          offset,
          offset +
          CHUNK_SIZE_CHARS
        )

      );
    }


    if (
      chunks.length === 0
    ) {

      throw new Error(
        'Encrypted session unexpectedly produced zero chunks.'
      );
    }


    this._log(
      `Prepared ${chunks.length} Firebase chunks.`
    );


    // --------------------------------------------------
    // Get previous active generation
    // --------------------------------------------------

    let previousGeneration =
      null;


    try {

      const previousSnap =
        await this
          ._ref(
            'metadata/active_generation'
          )
          .get();


      if (
        previousSnap.exists()
      ) {

        previousGeneration =
          previousSnap.val();
      }

    } catch {
      // Safe to continue.
    }


    // --------------------------------------------------
    // Upload NEW generation
    //
    // Nothing becomes active until every chunk has
    // successfully uploaded.
    // --------------------------------------------------

    const generation =
      this._newGenerationId();


    const generationBase =
      `generations/${generation}`;


    this._log(
      `Uploading generation: ${generation}`
    );


    try {

      // Four bounded parallel writes reduce latency without increasing payload size.
      // Await ALL writes in a batch before cleanup, even when one fails.
      for (let offset = 0; offset < chunks.length; offset += 4) {
        const results = await Promise.allSettled(chunks.slice(offset, offset + 4).map((chunk, index) => {
          const key = String(offset + index + 1).padStart(4, '0');
          return this._ref(`${generationBase}/chunks/${key}`).set(chunk);
        }));
        const failure = results.find(result => result.status === 'rejected');
        if (failure) throw failure.reason;
        this._log(`Uploaded chunks ${Math.min(offset + 4, chunks.length)}/${chunks.length}`);
      }

      // ------------------------------------------------
      // Save metadata INSIDE generation
      // ------------------------------------------------

      const generationMetadata = {

        version:
          5,

        session,

        generation,

        chunk_count:
          chunks.length,

        hash,

        raw_size_bytes:
          rawBuffer.length,

        encrypted_size_chars:
          encryptedBase64.length,

        updated_at:
          new Date()
            .toISOString(),

      };


      await this
        ._ref(
          `${generationBase}/metadata`
        )
        .set(
          generationMetadata
        );


      // ------------------------------------------------
      // Switch ACTIVE POINTER LAST.
      //
      // Until this tiny write succeeds, old session is
      // still considered active.
      // ------------------------------------------------

      await this
        ._ref(
          'metadata'
        )
        .set({

          ...generationMetadata,

          active_generation:
            generation,

        });


      this._log(
        `✅ Session saved successfully. ` +
        `Generation: ${generation}, ` +
        `Chunks: ${chunks.length}, ` +
        `Hash: ${hash.slice(0, 12)}...`
      );


      // ------------------------------------------------
      // Cleanup previous generation AFTER new session
      // has safely become active.
      // ------------------------------------------------

      if (
        previousGeneration &&

        previousGeneration !==
          generation
      ) {

        this._log(
          `Cleaning old session generation: ${previousGeneration}`
        );


        try {

          await this
            ._deleteGeneration(
              previousGeneration
            );


          this._log(
            'Old session generation removed.'
          );


        } catch (cleanupError) {

          // Cleanup failure is NOT fatal.
          // New session is already active.
          this._warn(
            `Old generation cleanup failed: ${cleanupError.message}`
          );

        }
      }


    } catch (error) {

      this._error(
        `Session upload failed: ${error.message}`
      );


      // Best-effort cleanup of incomplete generation.
      try {

        await this
          ._deleteGeneration(
            generation
          );

      } catch {
        // Ignore cleanup error.
      }


      throw error;
    }
  }


  // ==================================================
  // extract()
  // ==================================================

  async extract(options) {

    const session =
      this._getSession(
        options
      );


    if (
      !options ||

      typeof options !==
        'object' ||

      !options.path
    ) {

      throw new Error(
        'RemoteAuth extract() did not provide an output path.'
      );
    }


    const outputPath =
      path.resolve(
        options.path
      );


    this._log(
      `Extracting session "${session}" from Firebase...`
    );


    // --------------------------------------------------
    // Read active metadata
    // --------------------------------------------------

    const metadataSnapshot =
      await this
        ._ref(
          'metadata'
        )
        .get();


    if (
      !metadataSnapshot.exists()
    ) {

      throw new Error(
        'SESSION_NOT_FOUND: Firebase session metadata is missing.'
      );
    }


    const metadata =
      metadataSnapshot.val() || {};


    if (
      metadata.session &&
      metadata.session !==
        session
    ) {

      throw new Error(
        `Session mismatch. ` +
        `Expected "${session}", ` +
        `Firebase contains "${metadata.session}".`
      );
    }


    const generation =
      metadata.active_generation;


    if (
      !generation
    ) {

      throw new Error(
        'SESSION_NOT_FOUND: No active Firebase session generation.'
      );
    }


    this._log(
      `Active generation: ${generation}`
    );


    // --------------------------------------------------
    // Fetch chunks
    // --------------------------------------------------

    const chunksSnapshot =
      await this
        ._ref(
          `generations/${generation}/chunks`
        )
        .get();


    if (
      !chunksSnapshot.exists()
    ) {

      throw new Error(
        'SESSION_NOT_FOUND: Active session chunks are missing.'
      );
    }


    const chunkMap =
      chunksSnapshot.val() || {};


    const chunkKeys =
      Object
        .keys(
          chunkMap
        )
        .sort();


    if (
      metadata.chunk_count &&

      chunkKeys.length !==
        metadata.chunk_count
    ) {

      throw new Error(
        'Session chunk count mismatch. ' +
        `Expected ${metadata.chunk_count}, ` +
        `got ${chunkKeys.length}.`
      );
    }


    this._log(
      `Downloading ${chunkKeys.length} encrypted chunks...`
    );


    // --------------------------------------------------
    // Reassemble encrypted Base64
    // --------------------------------------------------

    const encryptedBase64 =
      chunkKeys
        .map(
          key =>
            chunkMap[key]
        )
        .join('');


    if (
      !encryptedBase64
    ) {

      throw new Error(
        'SESSION_NOT_FOUND: Encrypted Firebase session is empty.'
      );
    }


    // --------------------------------------------------
    // Decrypt
    // --------------------------------------------------

    this._log(
      'Decrypting WhatsApp session...'
    );


    const rawBuffer =
      decrypt(
        encryptedBase64,
        this.encryptionKey
      );


    // --------------------------------------------------
    // Verify integrity
    // --------------------------------------------------

    const actualHash =
      sha256(
        rawBuffer
      );


    if (
      !metadata.hash ||

      actualHash !==
        metadata.hash
    ) {

      throw new Error(
        'Session integrity verification FAILED. ' +

        `Expected ${
          String(
            metadata.hash ||
            'missing'
          ).slice(
            0,
            12
          )
        }, got ${
          actualHash.slice(
            0,
            12
          )
        }.`
      );
    }


    // --------------------------------------------------
    // Restore ZIP for RemoteAuth
    // --------------------------------------------------

    fs.mkdirSync(
      path.dirname(
        outputPath
      ),
      {
        recursive:
          true,
      }
    );


    fs.writeFileSync(
      outputPath,
      rawBuffer
    );


    this._log(
      `✅ Session restored and verified: ${outputPath}`
    );
  }


  // ==================================================
  // delete()
  // ==================================================

  async delete(options) {

    const session =
      this._getSession(
        options
      );


    try {

      const metadataSnapshot =
        await this
          ._ref(
            'metadata'
          )
          .get();


      if (
        metadataSnapshot.exists()
      ) {

        const metadata =
          metadataSnapshot.val() || {};


        if (
          metadata.active_generation
        ) {

          await this
            ._deleteGeneration(
              metadata.active_generation
            );

        }
      }


      await this
        ._ref(
          'metadata'
        )
        .remove();


      this._log(
        `Session "${session}" deleted from Firebase.`
      );


    } catch (error) {

      this._error(
        `delete failed: ${error.message}`
      );


      throw error;
    }
  }
}


module.exports =
  FirebaseRemoteStore;
