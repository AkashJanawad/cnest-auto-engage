# CNEST AutoEngage

> **Current implementation:** a daily startup-word poster plus up to five linked news updates, a practical insight and a student question. The daily pipeline uses **zero AI API calls**. See [current operations and recovery guide](docs/daily-digest-operations.md) for session checkpointing, free-tier estimates and remaining live verification. The older setup/architecture notes below describe the previous Gemini-based version and are retained as historical reference for reference.

**Autonomous Daily WhatsApp Startup & Innovation Update System**

> Automatically delivers one high-quality startup, entrepreneurship, and innovation update to your WhatsApp Community group every morning at **10:00 AM IST** — powered by Google Gemini AI, Firebase, and GitHub Actions. **₹0/month operating cost.**

---

## 🏗️ System Architecture

```
GitHub Actions (cron: 10:00 AM IST daily)
    │
    ▼
Python Orchestrator (main.py)
    │
    ├── RSS/API Sources (13 feeds)
    │       │
    │       ▼
    │   Relevance Engine ──► Duplicate Detector
    │                              │
    │                              ▼
    │                        Gemini API
    │                              │
    │                    Structured JSON Content
    │                        │           │
    │               WhatsApp Caption   Poster Generator (Pillow)
    │                                        │
    │                                   PNG Image (1080×1350)
    │                                        │
    ▼                                        ▼
Firebase RTDB ◄──────────── whatsapp-web.js ──► WhatsApp Group
(state, history, analytics)
```

---

## ✅ Features

| Feature | Details |
|---|---|
| 🤖 Fully automated | Runs via GitHub Actions — no laptop needed |
| 📰 13 content sources | YourStory, Inc42, TechCrunch, HackerNews, MIT Tech Review + more |
| 🧠 Gemini AI | Generates student-friendly summaries from verified articles |
| 🖼️ 5 rotating templates | Professional CNEST-branded poster, never the same two days in a row |
| 🔁 Duplicate prevention | 30-day fingerprint history in Firebase |
| 📚 Evergreen fallback | Educational content when no fresh news qualifies |
| 🔒 AES-256-GCM session | WhatsApp session encrypted in Firebase |
| ✅ Idempotency | Never posts twice for the same day |
| 🛡️ Dry-run mode | Test everything without sending a real message |
| 📊 Analytics | Post history, success/failure counts in Firebase |

---

## 📋 Complete Setup Guide

### Step 1 — Get Your Gemini API Key (Free)

1. Go to **[aistudio.google.com](https://aistudio.google.com)**
2. Sign in with your Google account
3. Click **Get API Key → Create API Key**
4. Copy the key (starts with `AIza...`)

> Free tier: 15 requests/minute, 1 million tokens/day — more than enough for 1 post/day.

---

### Step 2 — Create Firebase Project (Free)

1. Go to **[firebase.google.com](https://firebase.google.com)** → Add Project
2. Name it `cnest-auto-engage` → Disable Google Analytics → Create
3. Go to **Build → Realtime Database → Create Database**
4. Select **Asia region** → Start in **test mode**
5. Go to **Project Settings → Service Accounts**
6. Click **Generate new private key** → Download the JSON file

> Free Spark plan: 1 GB storage, 10 GB/month transfer — far more than needed.

---

### Step 3 — Create a Private GitHub Repository

1. Go to **[github.com/new](https://github.com/new)**
2. Name it `cnest-auto-engage`
3. Set to **Private** (important — keeps credentials secure)
4. Clone this project and push all files:
   ```bash
   git init
   git remote add origin https://github.com/YOUR_ORG/cnest-auto-engage.git
   git add .
   git commit -m "Initial commit"
   git push -u origin main
   ```

---

### Step 4 — Add GitHub Secrets

Go to your repository → **Settings → Secrets and variables → Actions**

Add these **Repository Secrets**:

| Secret Name | Value |
|---|---|
| `GEMINI_API_KEY` | Your key from Step 1 |
| `FIREBASE_DATABASE_URL` | `https://cnest-auto-engage-default-rtdb.firebaseio.com` |
| `FIREBASE_SERVICE_ACCOUNT_JSON` | Entire contents of the JSON file from Step 2 (paste as one line) |
| `WHATSAPP_SESSION_ENCRYPTION_KEY` | Generate with: `node -e "require('./src/whatsapp/crypto').printKey()"` |

Add this **Repository Variable** (not secret — it's a chat ID, not a credential):

| Variable Name | Value |
|---|---|
| `WA_TARGET_CHAT_ID` | Your CNEST group Chat ID (from Step 8 below) |

---

### Step 5 — Upload CNEST Templates

Place your CNEST poster templates in `assets/templates/`:
```
assets/templates/
    Template1.png
    Template2.png
    Template3.png
    Template4.png
    Template5.png
```
Commit and push. The system chooses from all five, avoiding an immediate repeat, and preserves each image's aspect ratio. Sunday captions include a mini-quiz; Monday captions reveal its answer.

---

### Step 6 — Install Dependencies Locally (for pairing)

```bash
# Python
pip install -r requirements.txt

# Node.js
npm install
```

---

### Step 7 — Pair Your WhatsApp Device

**Option A — Local (easier, opens browser):**
```bash
node src/whatsapp/pair-device.js
```
Scan the QR code that appears in the browser.

**Option B — GitHub Actions (for CI):**
1. Go to Actions → **Pair WhatsApp Device**
2. Click **Run workflow**
3. Enter your phone number (e.g., `919876543210`)
4. Watch the logs — a QR code appears
5. Scan it with WhatsApp: Settings → Linked Devices → Link a Device

After successful pairing, the encrypted session is saved to Firebase automatically.

---

### Step 8 — Discover Your Group Chat ID

```bash
node src/whatsapp/discover-groups.js
```

This lists all your groups with their Chat IDs:
```
Name:         CNEST Community 2024
Chat ID:      120363XXXXXXXXXX@g.us
Participants: 87
Read Only:    false
```

Copy the Chat ID of your CNEST group.

---

### Step 9 — Configure Firebase Settings

In your Firebase Console → Realtime Database, navigate to `cnest-auto-engage/settings` and set:

```json
{
  "enabled": true,
  "auto_send": false,
  "dry_run": true,
  "minimum_relevance": 0.70
}
```

> Start with `dry_run: true` for testing.

---

### Step 10 — Run a Dry Test

1. Go to GitHub → Actions → **System Test**
2. Select `full_dry_run`
3. Run and check logs — you should see:
   - ✅ Articles collected
   - ✅ Content generated by Gemini
   - ✅ Poster PNG created
   - ✅ DRY RUN — no WhatsApp message sent

---

### Step 11 — Enable Production

1. In Firebase, update `cnest-auto-engage/settings`:
   ```json
   {
     "enabled": true,
     "auto_send": true,
     "dry_run": false,
     "minimum_relevance": 0.70
   }
   ```
2. The bot will now post automatically every day at **10:00 AM IST** 🎉

---

## 💰 Cost Breakdown

| Service | Free Tier | Daily Usage | Cost |
|---|---|---|---|
| GitHub Actions | 2,000 min/month | ~5 min/run | ₹0 |
| Gemini API | 1M tokens/day, 15 RPM | 1 call/day | ₹0 |
| Firebase RTDB | 1 GB, 10 GB transfer/month | < 1 MB/day | ₹0 |
| whatsapp-web.js | Open source | 1 message/day | ₹0 |
| **Total** | | | **₹0/month** |

---

## 📁 Project Structure

```
cnest-auto-engage/
├── .github/workflows/
│   ├── daily-update.yml        # 10 AM IST daily automation
│   ├── pair-whatsapp.yml       # One-time device pairing
│   └── test-system.yml         # Manual testing
│
├── assets/
│   ├── templates/              # 5 CNEST poster templates (place yours here)
│   └── fonts/                  # Optional custom fonts (Roboto recommended)
│
├── config/
│   ├── settings.yaml           # Master configuration
│   ├── sources.yaml            # 13 RSS/API content sources
│   └── categories.yaml         # 13 categories + day rotation
│
├── src/
│   ├── python/
│   │   ├── main.py             # 9-step daily orchestrator
│   │   ├── firebase_client.py  # All Firebase operations
│   │   ├── gemini_client.py    # Gemini API + evergreen pool
│   │   ├── relevance.py        # Weighted scoring engine
│   │   ├── duplicate_detector.py # SHA-256 fingerprint dedup
│   │   ├── poster_generator.py # Pillow image compositor
│   │   ├── schemas.py          # Data classes
│   │   └── sources/
│   │       ├── base.py         # Abstract source
│   │       ├── rss.py          # RSS/Atom adapter
│   │       └── hackernews.py   # HN API adapter
│   │
│   └── whatsapp/
│       ├── sender.js           # Main WhatsApp sender
│       ├── client.js           # Client factory (Firebase RemoteAuth)
│       ├── pair-device.js      # One-time pairing
│       ├── discover-groups.js  # Group Chat ID finder
│       ├── firebase-session-store.js  # Encrypted session RTDB store
│       └── crypto.js           # AES-256-GCM utilities
│
├── tests/
│   ├── test_relevance.py
│   ├── test_duplicate_detector.py
│   └── test_schemas.py
│
├── output/                     # Generated daily, gitignored
├── .env.example                # Credential template
├── requirements.txt            # Python deps
├── package.json                # Node.js deps
└── README.md
```

---

## 🔒 Security

- **WhatsApp session** → AES-256-GCM encrypted, chunked in Firebase RTDB
- **All credentials** → GitHub Secrets only, never in code or logs
- **Firebase** → Admin SDK with service-account auth, no public access
- **Gemini** → Only public articles are submitted — never private data

---

## 🛠️ Troubleshooting

| Problem | Solution |
|---|---|
| WhatsApp session expired | Re-run `pair-whatsapp` workflow |
| No content generated | Check Firebase `system/last_failure` |
| Post stuck in `generating` | Check GitHub Actions logs for Gemini errors |
| Wrong group targeted | Re-run `discover-groups.js`, verify `WA_TARGET_CHAT_ID` |
| Duplicate post prevented | Check `posts/YYYY-MM-DD/status` in Firebase |

---

## 🧑‍💻 Running Tests Locally

```bash
# Install test dependencies
pip install pytest pytest-mock

# Run all tests
PYTHONPATH=. pytest tests/ -v

# Run specific test file
PYTHONPATH=. pytest tests/test_relevance.py -v
```

---

## 📖 Firebase Database Structure

```
cnest-auto-engage/
├── settings/           → System-wide switches (enabled, dry_run, etc.)
├── posts/
│   └── 2026-09-25/    → Daily post record (status, caption, poster, etc.)
├── history/            → Fingerprints of past 30 days
├── evergreen_topics/   → Tracks used educational topics
├── analytics/          → Counters (total_sent, total_failed, etc.)
├── system/             → Health status, last_success, needs_reauthentication
└── whatsapp_session/   → Encrypted chunked session data
    ├── metadata/
    └── chunks/
```

---

*Built for CNEST — Centre for Next-Gen Entrepreneurship in Science and Technology Foundation*
*KLE Technological University, Dr. M. S. Sheshgiri Campus, Belagavi, Karnataka*
*[www.klecnest.org](https://www.klecnest.org)*
