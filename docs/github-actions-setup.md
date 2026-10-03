# GitHub Actions configuration

Repository: `AkashJanawad/cnest-auto-engage` (origin), branch `main`.

Open Settings > Secrets and variables > Actions. GitHub does not receive your local `.env` file.

## Repository secrets

| Name | Value to copy from your local setup |
|---|---|
| `FIREBASE_DATABASE_URL` | The existing Firebase Realtime Database URL |
| `FIREBASE_SERVICE_ACCOUNT_JSON` | The complete service-account JSON, including its private key; paste the JSON value, not the environment variable name |
| `WHATSAPP_SESSION_ENCRYPTION_KEY` | The **same existing** 64-character hex key used locally. Do not generate a new key: it must decrypt the saved session. |

## Repository variables (or repository secrets)

| Name | Value |
|---|---|
| `WA_TEST_CHAT_ID` | Your separate test group's exact chat ID, ending in `@g.us` |
| `WA_TARGET_CHAT_ID` | Your production group's exact chat ID, ending in `@g.us` |

Both chat IDs may be stored as Secrets instead. Workflows check Variables first, then Secrets. If both exist, keep their values consistent or remove the duplicate yourself.

`OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `GEMINI_API_KEY` and `WA_PHONE_NUMBER` are not required by these workflows. The daily pipeline uses no AI API calls. `DRY_RUN` and `LOG_LEVEL` are set in the workflows and need no GitHub secret. Never paste the whole `.env` into a single secret or commit it.

## Workflows

- **CNEST AutoEngage**: scheduled at 10:00 IST; manual modes `dry-run`, `test`, and `production`. Offline Python/Node tests run first. `test` sends a real message to the test group. `dry-run` generates and validates without sending. Output artifacts expire after three days.
- **System Test**: `python_tests_only` runs all offline Python and Node tests without credentials. The other scopes also generate real content using Firebase settings, but never send.
- **Pair WhatsApp Device**: QR-based pairing/restoration on Windows with Node 22.17.0. Uses the same concurrency group as the daily sender. Existing Firebase sessions are restored; running this is not a reset of an existing session.

Keep Firebase `settings/enabled=true`. Production also requires `auto_send=true` and `dry_run=false`. Existing `minimum_relevance` overrides the YAML default of 0.55. Do not run a local WhatsApp client at the same time as an Actions sender.

Suggested first run after adding configuration: System Test > full_dry_run. Then run CNEST AutoEngage > test and confirm recipient readability plus the final checkpoint success log. Scheduled runs use production mode; GitHub may start them later than the nominal schedule.
