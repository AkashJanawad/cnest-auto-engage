# Daily digest and session reliability

## Content

- Poster: one word and its exact meaning from `Daily_Startup_Words.xlsx`, sheet `Daily Startup Words`, in Day order. Starts with Day 1 (Idea). `system/next_word_index` is a zero-based Firebase cursor, advanced atomically with the production server-acceptance receipt. Dry runs, tests and generation alone never advance it. After Day 365 the sequence repeats. Missed days do not skip words. Keep workbook row order stable after starting; a missing or malformed workbook fails generation instead of inventing a word.
- Caption: up to five fresh, distinct bold headlines and original source URLs, without the longer feed excerpts; a one-sentence insight and one student question.
- No AI calls in the daily pipeline. Insights are curated learning tips, not claims that an AI has inferred a market trend.
- Only dated articles within 72 hours qualify. Fewer than five qualifying articles is disclosed. No old news or invented stories fill empty slots.
- Default relevance threshold is 0.55. An existing Firebase `settings/minimum_relevance` overrides it; a high value may produce fewer stories.
- Duplicate history records all sent articles, not dry runs. Near-identical titles and identical URLs within an edition are filtered; this is not perfect semantic story clustering.
- Uses `Template1.png` through `Template5.png` in `assets/templates/`. Each white writing panel has its own measured safe area. Output width is 1080 px; height preserves the source aspect ratio (1350 px for 1/4, 1620 px for 2/3/5). Long text shrinks to fit; definitions are never silently clipped.
- Sunday captions include a three-option mini-quiz from the workbook, reviewing the word three sequence positions earlier (or the first word during startup). The sent quiz is persisted; Monday reveals its answer only if that Sunday quiz was recorded. Other days retain the student question. No API calls or additional messages are needed.

## What was observed on October 3, 2026

A read-only Firebase check found October 1, 2 and 3 posts marked `sent`, each with ACK 1. The session metadata was last updated on September 25 at 20:28 UTC (September 26 at 01:58 IST), with a 20.53 MB ZIP / 27.37 MB encrypted payload.

The original five-minute backup timer could outlive the short sender job: the sender exited shortly after acknowledgment without saving the updated profile. Restoring that stale profile is a plausible contributor to the reported encryption placeholders. It is not proof of the only cause, and neither server acknowledgment nor these code changes prove recipient readability.

## Updated sending behavior

1. Reject stale handoffs and respect Firebase enabled/auto-send/dry-run controls.
2. Atomically claim the production date. A sent, sending or unverified submission is not automatically retried.
3. Acquire a 30-minute exclusive Firebase session lease, shared by local clients, discovery and pairing. Workflows have a shared concurrency group; daily runs are limited to 20 minutes.
4. Restore the session and wait for a stable connection. Save a pre-send checkpoint.
5. Send once and require ACK >= 1. This means **server acceptance**, not all group members receiving or decrypting the message.
6. Keep the client alive for another minute, close Chromium to flush its profile, then save a final encrypted checkpoint. Backup operations are serialized.
7. A failed final checkpoint fails the job and sets `system/session_checkpoint_failed`, blocking later sends until repaired. A timeout or uncertain send is not retried automatically.

If a process crashes, its lease expires after 30 minutes. Never manually clear an active lease while another process is running. A `sending` or `send_unverified` post requires inspection in the target group before anyone deliberately resets it for another attempt.

## Readability recovery

If a local run ends with `Final session checkpoint timed out` and leaves a complete `.wwebjs_auth/RemoteAuth-cnest-autoengage.zip`, run `node src/whatsapp/recover-checkpoint.js` before another send. This validates the archive, waits for the previous session lease to expire, refuses to overwrite a newer Firebase session, and saves the local archive without opening WhatsApp or sending a message. It clears the failure flag only after a successful save. Keep the terminal open until the recovery success message. The final sender checkpoint now permits ten minutes and uploads four chunks concurrently. Completed-generation cleanup reads only metadata, avoiding a full archive download.

1. Update WhatsApp on the sending phone and affected recipient phone. Keep both online and open WhatsApp in the affected group.
2. After deploying these changes, use a separate test group with a member who can confirm readability. A server ACK alone is insufficient.
3. A text probe can be run with `node src/whatsapp/sender.js --test --probe`. This sends a real message to `WA_TEST_CHAT_ID`; use it deliberately. Then test a poster using the workflow's test mode.
4. If placeholders persist, re-link the automation device. Do not repeatedly restore the same stale backup and expect a QR code: pairing normally restores an existing remote session. Re-linking requires deliberately retiring the old automation session, then running the pairing workflow and scanning its QR from WhatsApp > Linked devices. Preserve other linked devices. This destructive reset has **not** been performed by this change.
5. Confirm the new session metadata timestamp advances after the test run and that recipients can read the message. Do not automatically resend the two old messages: they may later decrypt and create duplicates.

The historical placeholders are not repaired by editing source code. Live testing and possibly re-linking remain necessary.

## Free-tier budget

- AI: zero daily API requests by default; no paid fallback.
- Firebase Spark: published allowances are 1 GB stored and 10 GB/month downloaded. Current encrypted payload is about 27.37 MB. A daily restore plus two old-generation cleanup reads is about 82 MB/day, or 2.55 GB in 31 days, before protocol overhead, console usage and extra tests. Two checkpoints upload about 55 MB/day. Measure actual usage; archives can grow.
- Daily post and history retention is 60 days; duplicate lookback is 30 days. Session replacement removes its previous generation. An interrupted upload can leave an orphan generation; inspect storage if growth is unexpected.
- GitHub Free private repositories include 2,000 minutes/month and 500 MB artifact storage, shared with other use. Windows costs more than Linux; retain the current Windows environment until Linux is verified with the WhatsApp session. A hypothetical 6-minute daily job uses 186 raw runner minutes in 31 days; consult the account billing meter for its applicable allowance treatment.
- Artifacts retain only output files for three days. Sessions and credentials must never be uploaded as workflow artifacts.
- Schedule is 10:00 IST (04:30 UTC); GitHub scheduling can be delayed. Free services and unofficial WhatsApp Web automation cannot guarantee uninterrupted long-term operation.

Sources: https://firebase.google.com/docs/database/usage/billing ; https://docs.github.com/en/billing/concepts/product-billing/github-actions ; https://faq.whatsapp.com/3398056720476987/

## Offline checks

```
python -m pytest tests -q
node --test tests/test_sender.cjs
```

No WhatsApp connection, real send or Firebase write is required by these unit tests.
