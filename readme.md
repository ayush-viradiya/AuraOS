<p align="center">
  <img src="assets/aura_os_logo.jpg" alt="Aura OS Logo" width="200" />
</p>

<h1 align="center">⚡ AURA OS</h1>
<p align="center">
  <strong>Ayush's Unified Responsive Assistant</strong><br/>
  <em>An autonomous, real-time voice, vision & desktop AI built to feel like a real-life JARVIS.</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-00F0FF?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+"/>
  <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-0A192F?style=for-the-badge" alt="Cross Platform"/>
  <img src="https://img.shields.io/badge/AI-Gemini%20Live%20%2B%20Ollama%20%2B%20Groq-00C896?style=for-the-badge" alt="AI Engines"/>
  <img src="https://img.shields.io/badge/Remote-Telegram%20%2B%20WhatsApp%20AI-26A5E4?style=for-the-badge" alt="Telegram & WhatsApp"/>
</p>

<p align="center">
  <strong>Created, Owned & Maintained by <a href="https://github.com/ayush-viradiya">Ayush Viradiya</a></strong>
</p>

---

## 🌌 What Is Aura OS? (In Plain English)

Imagine having an intelligent AI co-pilot living inside your computer — one that **actually sees your screen, hears your voice, speaks back in real time, controls your apps, watches your WhatsApp while you step away, and lets you run your entire laptop from your phone.**

That is **Aura OS**.

Most AI chatbots live inside a browser tab and can only type text. **Aura OS** sits right on your desktop inside a futuristic, glassmorphic HUD:
- **Talk naturally** — It listens continuously, speaks back with audio-synced captions, and never interrupts itself.
- **Show it your screen** — Ask *"what's wrong with this code?"* or *"guide me step by step"* and it highlights exact buttons on your screen in glowing cyan.
- **Step away from your desk** — Control your laptop from **Telegram** with interactive buttons, live screen previews, and webcam snapshots, while Aura OS answers your **1-on-1 WhatsApp messages** as your personal AI assistant and briefs you when you return.
- **Never stop when APIs hit limits** — If cloud AI quotas run out, Aura OS automatically switches to **local Ollama** (`qwen2.5:3b`) or **Groq** with zero stalls.

---

## 🧭 How Aura OS Works Under the Hood

```mermaid
flowchart LR
    U["🎙️ Voice / Chat / Telegram / WhatsApp"] --> B["⚡ Aura OS Core (main.py)"]
    B --> R["🧠 Smart AI Router (Gemini Live + Ollama + Groq)"]
    B --> A["⚙️ Desktop Actions (Apps, Files, Audio, Browser, Search)"]
    B --> P["🔌 Smart Plugins (WhatsApp Bot, Co-Pilot, Sentry, Director)"]
    B --> H["🖥️ Holographic PyQt6 HUD + Live Gauges"]
    A --> S["🔒 Safety Gate (Confirmations + Undo + Local Privacy)"]
```

1. **You speak or type** (on your laptop mic, in the HUD chat box, or from Telegram on your phone).
2. **Aura OS's Situational Awareness** (`core/situation.py`) instantly reads your active window, battery level, and active watchers in <5 ms so it understands *"this"*, *"that"*, or *"him"* without guessing.
3. **The Brain chooses the right tool** — opening apps, switching audio between Bluetooth and laptop speakers, capturing screen/webcam, searching Google News/web, or launching a background research agent.
4. **Everything stays safe & reversible** — dangerous actions (shutdown, restart, Wi-Fi off) wait for your **1-tap confirmation** on screen or Telegram, and file/setting changes can be reversed anytime with *"undo that"*.

---

## ✨ Deep Dive Into Aura OS Features

### 1. 🎙️ Real-Time Voice & Holographic HUD
- **Audio-Synced Captions:** Live text reveals at natural spoken speed and waits for your speakers to finish playing.
- **Live Hardware Telemetry:** Real-time CPU, RAM, GPU, temperature, and network gauges built into the glass HUD.
- **Instant Audio Output Switching:** Say *"switch audio to laptop speakers"* or *"switch to bluetooth"* and Aura OS switches Windows playback devices in milliseconds.

### 2. 📱 Telegram Mission Control (Your Laptop in Your Pocket)
Turn any Telegram chat with your private bot into a full remote control deck:
- **`/deck`** — 1-tap buttons for Screenshot, Webcam Snap, PC Health, Laptop/Bluetooth Audio, Play/Pause, Arm Sentry, Lock PC, and Panic Mode.
- **`/remote`** — Control Volume, Brightness, Media Playback, Sleep Display, and Coding/Study Workspace Modes.
- **`/watch [sec]`** — Live-updating screen stream inside a single Telegram message so you can watch downloads or builds finish from away.
- **`/apps` & `/top`** — See open windows (Focus/Close) or top RAM-hungry apps (with 1-tap Kill if something freezes).
- **`/grab <name> pdf`** — Searches `Desktop`, `JARVIS_Outputs`, `Downloads`, and `Documents`, converts `.md`/`.txt`/`.docx` to PDF automatically, and sends it straight to your phone.
- **`/clip` & `/getclip`** — Instant phone ↔ laptop clipboard sync.
- **`/panic`** — One tap mutes audio, stops media, minimizes everything, locks Windows, and arms Sentry Mode.
- **Proactive Alerts:** Automatically pings your Telegram when battery drops below 15%, when a background report finishes (with the file attached), or when Sentry detects someone at your laptop.

### 3. 💬 Intelligent WhatsApp Desktop Assistant (`plugins/whatsapp.py`)
- **Reliable Contact Messaging:** Searches and opens 1-on-1 chats accurately and types directly into the message box.
- **Smart Auto-Reply Mode:** When you step away (*"Watch WhatsApp and auto-reply as my chatbot"*), Aura OS monitors incoming 1-on-1 messages and replies cleanly with **`🤖 [J.A.R.V.I.S. • Ayush's AI]:`** branding, conversation memory, and live weather/web lookup.
- **Strict Safety Built In:**
  - **Group chats are strictly blocked** from auto-replies.
  - Ignores `"typing..."` / `"online"` indicators and never double-replies to the same message.
  - **Respects your return:** Stops automatically if you close WhatsApp, never steals focus while you're actively working, and delivers a **Welcome-Back Briefing** summarizing every message handled while you were away.
  - **Urgent Escalation:** Flags urgent messages straight to Telegram with 1-tap reply buttons.

### 4. 💻 Workspace Director 2.0 & Watch-and-Learn Macros
- **Voice-to-Live-App:** Say *"Build an Expense Tracker in D:/ExpenseTracker and show live progress"* — Aura OS creates the folder on `D:\`, opens a **new VS Code window** on the left, streams the code line-by-line live, starts a local server, and opens Chrome on the right.
- **One-Word Modes:** *"Activate coding mode"* / *"study mode"* / *"research mode"* snaps already-open windows cleanly side-by-side without duplicating tabs.
- **Semantic Macros (`macro_recorder.py`):** Record any click/typing workflow once and replay it with variable substitutions (e.g. replacing `"AYUSH"` with `"SEM3"`).

### 5. 🎧 System Audio "Ears" & Lecture Note Extractor (`plugins/system_audio_copilot.py`)
- Uses **WASAPI Loopback (`pyaudiowpatch`)** so it hears YouTube videos, Google Meets, and movies **even when Bluetooth earbuds are connected**.
- Say *"Start listening to this video"* → ask *"What did he just say?"* or say *"Extract lecture notes"* to save structured formulas, key points, and automatic **reminders** for deadlines into `Desktop/JARVIS_Outputs/`.

### 6. 🛡️ Biometric Sentry Mode & Laptop Rewind
- **Low-Light Face Recognition:** Uses CLAHE adaptive enhancement so dim room lighting doesn't break recognition; snaps intruder photos to Telegram with 1-tap `Speak Warning` / `Lock PC` buttons.
- **Laptop Rewind (`laptop_rewind.py`):** Tracks window switches, file events, and clipboard history in local SQLite so you can ask *"What file did I save in Downloads 10 minutes ago?"*

---

## 🛠️ Complete Step-by-Step Setup Guide (Zero Experience Needed)

Follow these steps in exact order. Every command can be copy-pasted directly.

### Step 1: Install Required Software
1. **Python 3.11 (Required):**
   - Go to [python.org/downloads](https://www.python.org/downloads/) and download **Python 3.11.x**.
   - **CRITICAL:** On the very first installer screen, check the box **"Add python.exe to PATH"**, then click **Install Now**.
2. **Git (Required to download Aura OS):**
   - Go to [git-scm.com/downloads](https://git-scm.com/downloads), download, and click Next through the installer.
3. **Ollama (Optional — Recommended for Free Offline Backup AI):**
   - Go to [ollama.com/download](https://ollama.com/download) and install Ollama.
   - After installing, open **PowerShell** (or Terminal) and run:
     ```powershell
     ollama pull qwen2.5:3b
     ```
     *(Why `qwen2.5:3b`? It takes ~2.2 GB VRAM, runs smoothly on 6 GB laptop GPUs like RTX 3050, and works even with no internet.)*

---

### Step 2: Download the Aura OS Code
Open **PowerShell** (Windows) or **Terminal** (macOS/Linux), navigate to where you want the project (for example `D:\` or `Desktop`), and run:

```powershell
git clone https://github.com/ayush-viradiya/AuraOS.git
cd AuraOS
```

---

### Step 3: Set Up the Isolated Environment & Install Libraries
Still inside the `AuraOS` folder, run these commands one by one:

#### On Windows (PowerShell)
```powershell
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install pyaudiowpatch
```
*(You should now see `(.venv)` at the start of your PowerShell line — that means your environment is active!)*

#### On macOS / Linux
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

---

### Step 4: Get Your Free API Keys
1. **Gemini API Key (Required for Voice Live Mode):**
   - Visit [aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey)
   - Sign in with Google → click **Create API Key** → copy the key (`AIza...`).
2. **Telegram Bot (Optional — Needed for Phone Remote Control):**
   - Open Telegram and search for **@BotFather**.
   - Send `/newbot`, choose a name (e.g. `Aura OS Remote`) and username (ending in `bot`), and copy the **Bot Token** (`123456:ABC...`).
   - Search for **@userinfobot** on Telegram, tap Start, and copy your numeric **Id** (e.g. `123456789`).
3. **Groq API Key (Optional — Ultra-Fast Free Cloud Backup):**
   - Visit [console.groq.com](https://console.groq.com), create a free API key (`gsk_...`).

---

### Step 5: Launch & Configure Aura OS
> **Note for Fresh Installs:** You will not see `config/api_keys.json`, `memory/*.db`, `logs/`, or `reports/` in the cloned folder — **this is intentional.** Aura OS automatically generates these files and folders on first launch and when you save your settings.

Start Aura OS with:
```powershell
python main.py
```

1. **First-Time Setup Screen:** On a fresh install, Aura OS boots straight to the setup screen. Paste your **Gemini API Key** and click **Save** (this automatically creates `config/api_keys.json` with your key protected locally).
2. **Connect Backup AI (Optional):** Click **⚙ PROVIDERS** → under **Sidecar**, choose **Ollama (`qwen2.5:3b`)** or **Groq**, select **After Gemini**, click **Test** → **Save**.
3. **Connect Telegram Remote (Optional):** Click **⚙ PLUGIN SETTINGS → Telegram Remote**, paste your **Bot Token** and **Authorized User ID**, enable it, and save.
4. **Restart & Verify Everything Works:**
   - Restart `python main.py` if you changed Telegram or Provider settings.
   - Say *"Hello Aura, check my system health"* on your mic.
   - Open your Telegram bot and send **`/start`** or **`/deck`**.

---

## 📁 Project Structure (Quick Map)

| Folder / File | Purpose |
| :--- | :--- |
| `main.py` | Core voice session, audio-synced live captions, and startup orchestrator. |
| `actions/` | Built-in desktop powers (apps, browser, files, settings, web search, YouTube, weather). |
| `plugins/` | Modular smart extensions (WhatsApp AI, Screen Co-Pilot, Vision, Sentry, Audio Copilot, Workspace Director, Rewind, Macros). |
| `core/` | Brain & safety layer (`gemini.py` router, `telegram.py` bot, `confirm.py`, `undo.py`, `situation.py`, `tasks/`). |
| `gui/` | PyQt6 holographic interface, gauges, overlays, themes, and provider settings. |
| `memory/` | Local SQLite/JSON storage for preferences, reminders, and rewind timeline (gitignored). |
| `tests/` | Automated `pytest` suite (`python -m pytest -q`). |

---

## 🧪 Troubleshooting & Tips

- **PowerShell says `Activate.ps1 cannot be loaded`:** Run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first, then activate `.venv`.
- **Telegram buttons don't respond:** Make sure you restarted `python main.py` after updating and your Telegram User ID is listed in **Authorized Telegram user IDs**.
- **No sound captured from YouTube on Bluetooth:** Make sure `pyaudiowpatch` is installed (`pip install pyaudiowpatch`).
- **Run Automated Health Check:**
  ```powershell
  python -m pytest -q
  ```

---

## 🔒 Security & Privacy Guarantee

- **100% Local Control:** Your API keys, memories, timeline, and screenshots stay strictly on your machine.
- **Zero Accidental Leaks:** `.gitignore` automatically blocks `config/api_keys.json`, `config/mcp_servers.json`, `config/certs/`, `uploads/`, `cloud_state/`, `memory/*.json`, `memory/*.sqlite3*`, and `reports/`.
- **Human Confirmation Gate:** Irreversible actions never run silently without your explicit approval.

---

## 👤 Ownership & License

**Aura OS** is created, customized, and owned by **Ayush Viradiya** ([github.com/ayush-viradiya](https://github.com/ayush-viradiya)).  
© 2026 **Ayush Viradiya**. All rights reserved.
