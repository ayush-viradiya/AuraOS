<p align="center">
  <img src="assets/aura_os_logo.jpg" alt="Aura OS Logo" width="190" />
</p>

<h1 align="center">⚡ AURA OS</h1>
<p align="center">
  <strong>Ayush's Unified Responsive Assistant — Real-Time Voice, Vision & Autonomous Desktop AI</strong><br/>
  Created & Owned by <a href="https://github.com/ayush-viradiya"><strong>Ayush Viradiya</strong></a>
</p>

---

## 🌟 What is Aura OS?

**Aura OS** is an intelligent, real-time AI desktop operating assistant that can **hear, see, speak, think, and control your computer** automatically. Built for **Windows** (with cross-platform support for macOS & Linux), Aura OS combines live voice conversation, screen understanding, mobile remote control via Telegram, autonomous WhatsApp replies, and offline local AI fallback in one unified holographic HUD.

Even if you have **never used a terminal or AI project before**, follow the step-by-step guide below to get Aura OS running on your computer in under 10 minutes.

---

## 🧠 How Aura OS Works (Simple Overview)

1. **Voice & Live Brain (`main.py`):** Listens to your microphone, streams native voice responses with real-time audio-to-text sync, and calls desktop tools automatically.
2. **Screen Vision & UI Automation (`core/screenview.py`, `plugins/screen_copilot.py`, `plugins/screen_vision.py`):** Reads what is on your screen, highlights buttons with cyan overlays, and guides or clicks UI elements accurately.
3. **Zero-Stall Multi-AI Router (`core/gemini.py`):** Uses Gemini Live & REST models by default, and automatically fails over to **local Ollama** (e.g., `qwen2.5:3b`) or **Groq** when cloud quotas run out.
4. **Remote Control & Automation (`core/telegram.py`, `plugins/whatsapp.py`):** Lets you control your laptop from your phone via Telegram buttons, or let Aura OS answer 1-on-1 WhatsApp messages intelligently while you are away.
5. **Safety & Privacy First (`core/confirm.py`, `core/undo.py`):** Irreversible actions (shutdown, restart, Wi-Fi toggle) always require your explicit confirmation on screen or Telegram, and local file/setting changes can be undone with one command.

---

## ✨ Complete Feature List

| Category | Feature | What It Does |
| :--- | :--- | :--- |
| **Voice & HUD** | **Holographic HUD** | Real-time audio-synced captions, live system gauges (CPU/RAM/GPU), activity log, and reactive state pill. |
| **Phone Remote** | **Telegram Mission Control** | `/deck`, `/remote`, `/watch` (live screen), `/apps`, `/top` (process killer), `/grab` (auto-PDF file beam), `/clip`, `/panic`, `/voice`, and 1-tap confirm cards. |
| **Messaging** | **WhatsApp AI Assistant** | Opens chats & sends messages reliably, monitors 1-on-1 chats (group chats blocked), escalates urgent messages to Telegram, and gives a Welcome-Back Briefing. |
| **Developer** | **Workspace Director 2.0** | Builds apps from voice prompts on any drive (e.g. `D:/MyApp`), streams code live in a new VS Code window, opens Chrome preview, and switches modes (`coding`, `study`, `research`). |
| **Audio Ears** | **System Audio Copilot** | Captures live system audio via WASAPI loopback (works even on Bluetooth earbuds), transcribes videos/calls, and extracts `Lecture_Notes_*.md` + reminders (`extract_notes`). |
| **Screen Help** | **Self-Healing Screen Co-Pilot** | Guides you step-by-step on screen with UIA + Vision snapping and pauses automatically if you close or switch apps. |
| **Automation** | **Watch & Learn Macros** | Records clicks, typing, and shortcuts into named macros with variable replacement during replay. |
| **Recall** | **Laptop Rewind & Smart Clipboard** | Tracks window activity, file changes, and clipboard history; merges multiple copied snippets (`synthesize`) into clean notes or tables. |
| **Security** | **Biometric Sentry Mode** | Low-light webcam face recognition that alerts Telegram with a photo + 1-tap `Speak Warning` / `Lock PC` buttons if an unknown person sits at your laptop. |
| **Files & Web** | **File Processor & Resilient Web Search** | Converts `.md`/`.docx`/images/PDFs, transcribes voice notes offline, and searches web + Google News RSS even when Gemini search quota is exhausted. |

---

## 🛠️ Step-by-Step Setup Guide (For Any Desktop — Beginner Friendly)

### Step 1: Install Prerequisites
1. **Install Python 3.11** (recommended):
   - Download from [python.org/downloads](https://www.python.org/downloads/)
   - ⚠️ **Important on Windows:** Check **"Add Python to PATH"** at the bottom of the installer before clicking *Install Now*.
2. **Install Git:**
   - Download from [git-scm.com](https://git-scm.com/downloads) and install with default settings.
3. *(Optional, for offline AI)* **Install Ollama:**
   - Download from [ollama.com/download](https://ollama.com/download), then open a terminal and run:
     ```bash
     ollama pull qwen2.5:3b
     ```

---

### Step 2: Download Aura OS
Open **Command Prompt** or **PowerShell** (Windows) / **Terminal** (macOS/Linux) and run:

```bash
git clone https://github.com/ayush-viradiya/Aura-OS.git
cd Aura-OS
```

---

### Step 3: Create a Virtual Environment & Install Packages
Inside the `Aura-OS` folder, run:

**On Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt
pip install pyaudiowpatch
```

**On macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

*(Note: `pyaudiowpatch` is optional and only needed on Windows for capturing Bluetooth/speaker audio directly.)*

---

### Step 4: Get Your Free API Keys
1. **Gemini API Key (Required for Voice Live Mode):**
   - Go to [aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey), sign in with Google, and click **Create API Key**.
2. *(Optional)* **Telegram Bot (Control Your PC From Your Phone):**
   - Open Telegram and message **[@BotFather](https://t.me/BotFather)** → send `/newbot` → copy your **Bot Token**.
   - Message **[@userinfobot](https://t.me/userinfobot)** to get your numeric **Telegram User ID**.
3. *(Optional)* **Groq API Key (Fast Cloud Backup AI):**
   - Get a free key at [console.groq.com](https://console.groq.com).

---

### Step 5: Launch Aura OS
Run:
```bash
python main.py
```

1. On first launch, Aura OS opens the **Setup / Providers** screen.
2. Paste your **Gemini API Key** (and optionally configure **Ollama `qwen2.5:3b`** or **Groq** under **⚙ PROVIDERS → Sidecar**).
3. To enable Telegram remote control, open **⚙ PLUGIN SETTINGS → Telegram Remote**, paste your **Bot Token** and **Authorized User ID**, and save.
4. Click **Save** — Aura OS is now online!

---

## 🎯 Quick Commands to Try First

### By Voice or Chat in Aura OS
- *"Aura / JARVIS, switch audio output to laptop speakers"* (or *"to bluetooth"*)
- *"Activate coding mode"* (snaps VS Code left + Chrome right)
- *"Build a personal Expense Tracker in D:/ExpenseTracker and show live progress"*
- *"Watch WhatsApp and auto-reply as my chatbot"*
- *"Summarize this YouTube video"*
- *"Start listening to this video"* → *"Extract lecture notes"*

### In Your Telegram Bot
- `/start` or `/bar` — Enables the permanent quick-control thumb bar
- `/deck` — Opens Mission Control buttons (`Screen`, `Webcam`, `PC Health`, `Audio`, `Sentry`, `Lock`)
- `/remote` — Volume, Brightness, Media & Workspace mode controls
- `/watch 15` — Live-updating 15-second screen preview
- `/apps` — View & focus/close running windows
- `/top` — View top RAM-using processes with 1-tap kill
- `/grab report pdf` — Finds your file, converts to PDF, and sends it to your phone
- `/panic` — Instant mute, pause media, minimize desktop, lock PC, and arm Sentry

---

## 🧪 Running Tests (For Developers)

```bash
python -m pytest -q
```

---

## 🔒 Security & Privacy

- **100% Local Data Ownership:** All configs, memories, and task logs stay locally on your machine (`config/`, `memory/`, `reports/`).
- **Never Commit Secrets:** `.gitignore` automatically blocks `config/api_keys.json`, `config/mcp_servers.json`, `config/certs/`, `uploads/`, `cloud_state/`, and `memory/*.json` / `*.sqlite3*`.
- **Confirmation Gate:** Destructive or external actions require explicit human confirmation before executing.

---

## 👤 Author & Ownership

**Aura OS** — Designed, customized, and maintained by **Ayush Viradiya** ([GitHub](https://github.com/ayush-viradiya)).  
© 2026 Ayush Viradiya. All rights reserved.
