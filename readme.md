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
- **Conversation controls** — Esc interrupts playback. On the local pipeline, pressing push-to-talk while Aura speaks also cuts playback. Turning push-to-talk on or off resets partially buffered speech. Hands-free voice interruption remains disabled.
- **Corrections** — Short app and search requests such as “Open Chrome, actually Firefox” use the corrected target in local speech and desktop text. Quoted, multi-action and ambiguous requests stay intact for the model. With Gemini Live, a superseded target can only be blocked if its correction has already arrived in the transcript. Interruption cannot undo an action already started.
- **Local turns** — New inputs queue behind unfinished tool exchanges. Esc cancels the current local reply and clears queued follow-ups. Prompt-based tools keep recognized JSON calls out of spoken replies.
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

### 7. 🖱️ Skydive-Style Aura Pointer & Autonomous Desktop Operator (`gui/aura_cursor.py`, `core/aura_pointer.py`)
- **Glowing Visual Pointer:** Always-on-top, click-through, capture-excluded (`WDA_EXCLUDEFROMCAPTURE`) cyan cursor with cubic-Bezier human glide paths, fading trail, click ripples, and live action pill label. Press **`Esc`** anytime to abort.
- **Pointer-First Smart Launcher:** Indexes Start Menu apps, Desktop shortcuts, Registry App Paths, and running Task Manager processes — opens installed software via Windows Search with its visual pointer, or opens the smart web app / search in **Chrome** if not installed.
- **Closed-Loop Computer Use (`plugins/screen_agent.py`):** Observes screen, plans next action with normalized `0–1000` grounding, moves the Aura pointer, acts, and verifies step by step (up to 15 steps).

### 8. 📱 Full State-Aware Android Mobile Control & 60 FPS Mirror (`core/android_bridge.py`, `plugins/android_control.py`)
- **Zero-root ADB control (USB & one-shot Wireless Debugging via `enable_wireless`).**
- **State-first & UI-XML verified:** Checks `screen_awake`, `locked`, and `foreground_app` before every step; distinguishes **WhatsApp** vs **WhatsApp Business**; taps real Send/Search/Clear All buttons (with automatic **vision fallback** for thumbnails and custom UIs).
- **True 60 FPS Mirroring:** Launches hardware-accelerated **`scrcpy`** (`--max-fps 60 --always-on-top`), with an interactive HiDPI HUD fallback (`gui/phone_mirror.py`).
- **Exact Volume, Live Notification Watcher & `beam_screen`:** Set exact volume (`0–100%`) in one call, watch incoming app notifications in the background, or beam your phone screen straight to Telegram.

### 9. 🎯 Mission Control & Luxury PDF Reports (`core/mission_control.py`, `core/doc_formatter.py`)
- Disk-persisted cross-domain mission orchestrator (`open_app`, `phone_op`, `memory_search`, `write_file`, `to_pdf`, `telegram`) with a live updating HUD checklist, spoken completion summary, and cancellation between actions. Only one mission runs at a time. Waits are interruptible and actions are never automatically repeated.
- Automatically formats raw data/package lists into categorized Markdown tables and renders **styled A4 PDFs** (navy banner headers, zebra-striped tables, accent section bars, and page-numbered footers).

### 10. 🧠 v4 Deep Face Recognition, Multi-Person Memory & Hardened Face Lock
- **Deep Biometric Engine (`core/face_memory.py`, `plugins/face_memory.py`):** OpenCV YuNet + SFace ONNX with **conditional 4-view adaptive Gamma TTA**, **MAD outlier pruning**, **cosine k-means++ sub-centroids**, **diverse exemplar selection**, **6-signal anti-confusion matching** (centroid, sub-centroid, pose, top-K, L2, 5-landmark geometry sanity), **Hard-Negative Lookalike Margin Guard**, **safe adaptive learning**, **multi-face tracker**, **unknown-visitor clustering & one-command promotion (`promote_visitor`)**, **pairwise face `compare`**, **profile drift detection**, and **optional Gemini Vision `analyze`**.
- **Active-Defense Face Lock (`plugins/face_lock.py`):** Active head-turn challenge liveness (defeats video replay attacks), multi-face bystander guard, camera-tamper detection, USB/charger hardware tamper alerts, repeat-intruder fingerprinting, dynamic threat-level escalation (`LOW` → `CRITICAL`), scheduled night strict hours, walk-away auto-lock (`arm_away`), panic lockdown (`lockdown`), silent **duress PIN**, optional secondary **passphrase 2FA**, SHA-256 **hash-chained tamper-evident security log**, and unified **`security_check`** posture score.

### 11. 🗣️ Human Voice Realism & Speaker Voice Biometrics
- **Deep Human Voice Engine (`core/voice_realism.py`, `plugins/voice_control.py`):** 10 official expressive Gemini Live HD voices (default **`Orus`**, plus `Algieba`, `Enceladus`, `Achird`, `Charon`, `Puck`, `Fenrir`, `Aoede`, `Kore`, `Sulafat`), live hot-reload switching wired directly into `main.py`, **8-emotion prosody engine**, spoken text humanizer, and a **pure-NumPy broadcast vocal mastering chain** (DC removal, high-pass, soft analog warmth, micro fade-in/out, peak normalization).
- **Speaker Voice ID & Owner Priority (`core/voice_id.py`, `plugins/voice_id.py`, `core/live_speaker_gate.py`):** 55-D acoustic voiceprints (MFCC + delta + F0 pitch + spectral shape + formant ratios) to recognize Owner vs roommate/friend/stranger, **Owner-Priority Arbitration**, sensitive-command permission gating, streaming **`LiveSpeakerGate`**, and **fused Face + Voice ownership status**.

### 12. ⚡ Unified Smart Desk, Privacy Auto-Hide & Self-Healing Hub
- **Smart Desk Mode (`plugins/smart_desk.py`):** Coordinates arrival/leave workflows, time-aware desk mood, **`privacy_guard.py`** (auto-minimizes WhatsApp/Gmail/bank/secret windows when a non-owner appears and restores only those exact windows for the Owner), **`behavior_guard.py`** (privacy-respecting window-switch & admin-tool anomaly scorer), and **`watchdog.py`** (self-healing probe + auto-recovery).
- **Shared Infrastructure:** Reference-counted **`camera_hub.py`**, battery-aware **`power_sense.py`**, contextual **`return_briefing.py`**, cross-device **`security_sync.py`**, and zero-LLM **`fast_commands.py`** (wired into Telegram `/fast`).

### Live Operator

The voice receiver can process corrections while a tool runs. One worker dispatches
foreground actions in order. A correction can invalidate queued actions. An action
already sent to an app may still finish.

- **Quick reports** — Try “Jarvis, system health dikhao”, “privacy status”,
  “voice filter status” or “voices dikhao”. With Live Operator on, an exact
  desktop request starts a local report when the transcript is committed.
  If the model also calls a tool for that request it gets the same result.
  Normal transcription and conversation still use your configured provider.
- **Owner voice setup** — Close Jarvis and run `python -m tools.enroll_owner`
  from the project root. Turn off videos. Press Enter when ready for each line.
  Wait for “Speak now”, read one line naturally for 3–5 seconds, then pause.
  Only six accepted sentences replace the old profile. Ctrl+C cancels setup.
  The local model checks speech and speaker consistency, not the words read.
  Voice features are stored in `memory/voice_registry.json`. Keep this file private.
  Raw enrollment audio stays in memory. The older voice summaries cannot be
  converted. With an old profile, hold Ctrl+Space on Windows until setup is done.
- **Owner-only listening** — Successful owner enrollment enables filtering
  across restarts. Check “Voice filter status”. “Voice filter band karo” disables
  it and “Sirf meri awaaz suno” re-enables it. This covers desktop and dashboard
  microphone audio, not typed commands. The filter checks up to about one
  second at a time before local preview or provider input. In push-to-talk mode,
  hold the key briefly after speaking. Very short requests may be missed.
  Overlapping voices or recordings of your voice can fool the matcher.
  For noisy rooms, enable push-to-talk as well. Voice matching is not authentication.
  See [speaker model notes](models/speaker/NOTICE.md) for local dependencies.
- **Privacy previews** — Smart Desk reports how many windows would change on
  a dry run. It keeps previous restore targets intact. Actual restore checks
  the process, thread, window class and minimized state. Minimizing windows
  doesn't lock your desktop.
- **Follow-up choices** — “GitHub ya Gmail kholo” offers two choices. Reply
  “dusra wala”, “the first one” or name the destination. Answer within 40
  seconds. Changing the subject or pressing Escape clears the choice.
  Early opening can already have requested the first destination by the time
  you say “or”. Choosing it again reuses that request.
- **Task names** — With a draft open, try “Move the dashboard task to the top”,
  “Microphone wala task hata do” or “Microphone wala task wapas lao”.
  The words must match the current task wording. Several matches appear as
  a numbered list. “Second one” then means the second match. If the draft
  changes in the meantime, repeat the request against the updated list.
- **Session progress** — “Ab tak kya kiya?” shows up to 12 recent action
  labels and their reported states, plus the current unsaved checklist count.
  This local summary resets with the voice connection. It retains no command
  arguments or raw results. Check a background job directly for its final status.
- **Hinglish mission controls** — “Mission roko” pauses before the next step,
  “Mission chalu karo” resumes and “Mission cancel karo” requests cancellation.
- **Missions** — “Pause mission”, “Continue mission” and “Stop mission” work on
  the active mission. A pause holds new steps while the time budget keeps running.
  Try “In this mission, change the pending app from Chrome to Firefox.”
  Only one exact pending app or search can change at a time.
- **Editable checklists** — “Make a Markdown checklist from the tasks on my screen.”
  A visible-screen read sends one primary-monitor image to the configured vision
  service, which may be remote. Dictate a list instead to avoid a screenshot.
  The draft stays in memory and appears in the HUD. Try “I completed the first task”,
  “Restore task one” or “Add suggestions at the top”. You can also say “Move
  task three to first”, “Show draft changes” or “Undo the last draft edit”.
  You can also say “Meri screen dekh kar pending tasks ki list bana do”,
  “Task 1 aur task 4 hata do” or “Remove task two, actually task seven instead”.
  “Ruk jao” stops a pending scan from updating the draft. An image already sent
  for analysis cannot be recalled. Numbers refer to the source list even after
  reordering. After scrolling manually, leave an overlapping task visible and say
  “Read the next screen”. Review before saying “Save the draft”. A new Markdown
  file is created in JARVIS_Outputs on the Desktop, with the home folder as fallback.
- **Chrome checklists** — Reload the unpacked [Chrome Bridge](integrations/chrome_bridge/README.md),
  focus the tab and click the extension icon. Say “Scroll through my Chrome
  checklist and draft the remaining tasks”. This reads labeled checkboxes locally
  over at most five views. Review incomplete scans before saving.
- **Project review** — “Open GitHub and create a repo named Atlas, actually Atlas Two,
  and upload the Rover folder.” Once both names are clear, the HUD can show a
  review automatically. Try “Actually change its name to Atlas Three and make it
  private” as a follow-up. The review checks exact folder names under Home,
  Desktop, Documents, Downloads, beside AuraOS and beside the selected folder. When there is
  one match, it estimates file and ignore lists and flags sensitive filenames.
  This is a local review. No login, repository creation or upload takes place.

In **Plugin Settings → Live Operator**, early opening defaults to **on**.
Voice interruption during playback defaults to **off** because echo varies
by room. Restart the voice session after changing either preference.
Early opens use available partial speech from Live or an extra local Whisper
pass on long utterances. **Local Windows speech preview** also defaults to on
for early opens. It uses Windows English (US) speech recognition through an
in-memory PowerShell worker when provider text is late. Switch it off separately
in Live Operator settings. Without partial speech, an eligible final command
can start before the model replies. Supported targets are GitHub, Gmail,
YouTube and, on Windows, Notepad, Calculator, Google Chrome and Visual Studio
Code. A correction after launch cannot undo the open. Escape and push-to-talk
remain available.

To test early opening, say “Open GitHub and tell me how repositories work”
in one continuous sentence. The activity log shows the source of the launch request.
**Windows** means the system recognizer found the command, **Whisper** means
the optional local speech model found it, **stream** means the
provider sent partial words, and **final** means AuraOS waited for a complete
transcript. **Correction** means a different destination was requested after
the first launch. Timing, when available, runs from estimated speech onset to
the launch request. Browser startup and page loading take additional time.

To set up Whisper on another Windows installation, run
'python -m pip install faster-whisper==1.2.1' followed by
'python -m tools.setup_live_preview'. The installer verifies about 148 MB
of model files in the current user's .cache/auraos/whisper-base.en directory.
Restart AuraOS. The Local Windows speech preview switch controls both local
recognizers. The first words should be in English, e.g. “Open GitHub and…”.
The main voice provider still handles the rest of your request.

Run 'python -m tools.check_live_mic --mic' for an optional 15-second local
microphone check. It reports mock launch requests, keeps audio in memory,
and does not connect to the speech provider or open a browser.

See the [Live Operator roadmap and verification plan](LIVE_OPERATOR.md).

### Adaptive assistant and practice

- In plugin settings, **Adaptive Assistant** controls response language, answer length, teaching style and workflow suggestions. The automatic language setting follows the conversation, including mixed Hindi and English. To set a lasting preference, try “Hamesha Hinglish mein reply karo” or “From now on, explain with examples.” A one-off request for a shorter answer should only affect that reply. Saved settings load when the voice session starts.
- “Catch me up on the lunar rover project” groups matching facts, chat excerpts, reports and mission checkpoints by source. Recaps include direct matches and aliases, excluding inferred links.
- “Which workflows do I repeat?” checks the latest 40 mission records for sequences completed three or more times within 30 days. Suggestions during existing check-ins default to off. Patterns use step types only and never run automatically.
- “Where did my interrupted report stop?” reviews unfinished checkpoints. A saved running flag without an active worker is unconfirmed. Review does not repeat actions.
- “Quiz me on fractions”, then “Test me again on what I missed.” Study Coach can retry missed multiple-choice questions locally. Typed answers need review. The latest practice set stays in memory until replaced, cleared or the plugin reloads.

### Project memory

Use `recall_all` with a project name in `query`. The following actions analyze saved facts, the most recent 800 chat records, up to 60 Markdown reports and the latest 40 missions. Desktop rewind, mission arguments and execution results are excluded from these views.

| Action | Example request | How to interpret it |
|---|---|---|
| `timeline` | “Show me the Atlas project timeline.” | Shows the newest matching dated records in chronological order. Dates refer to fact updates, chat messages, report modifications and mission starts. |
| `connections` | “What topics keep coming up with Atlas?” | Shows terms shared by multiple matching records and lists supporting sources. |
| `related` | “Find related memories about Atlas.” | Uses local word groups and unambiguous acronyms. Inferred leads share at least two recurring terms. Confidence describes the match, not factual accuracy. |
| `conflicts` | “Check Atlas for conflicting deadlines.” | Compares explicit English statements about deadlines, versions, owners, budgets and status. Differences may reflect legitimate changes. |

Project analysis runs locally without downloading an embedding model. Selected excerpts can reach the configured conversation model when a tool returns results. The conversational `save_memory` tool asks about a conflicting project value and requires the previous value for a replacement. Direct memory edits remain available.

### 10. 🧠 Unified Hybrid Memory & Live Diagnostics (`core/hybrid_memory.py`, `core/tool_router.py`)
- **Project digests** — Try “Preview a mission to collect my phone sync and voice notes into atlas.md and a PDF.” Jarvis can turn one to eight topics into searches across saved facts, chats and reports. It tries matching terms first, then known aliases. A missing match blocks export. The default shows results on screen. Exports create new files under Desktop/JARVIS_Outputs.
- **Execution** — Plans support up to 32 steps. Set `depends_on` to an empty array or earlier step IDs on independent searches, notes or waits. Up to three run together. Other steps stay sequential. A document can combine an ordered array of `input_from` IDs. Each attempt has a 120-second default budget (1–900 seconds). Expiry interrupts waits and stops new work. Calls already in progress can finish.
- **Recovery** — Ask “Verify mission m_12345678” with your mission ID to check saved file fingerprints. Other actions retain their original receipts. After review, “Resume mission m_12345678” retries unfinished local steps and permits new, never-attempted exports. It skips completed work and refuses unfinished external actions or uncertain writes.
- **Mission previews** use `mission_control(action="preview")` to validate step references and display the checklist without running it. Give a step an `id` such as `notes`. A later `write_file` step can select that result with `input_from: "notes"` and insert it at `{last}`. A `to_pdf` step can reference a previous `write_file` by ID. Named memory inputs require all search terms by default.
- **Conversation recall** supports `source="chat"` and `include_context=true` to return an adjacent question or answer. The index covers the latest 800 chat records. Clearing the chat view keeps archived messages searchable and breaks pairing across the clear marker. A gap over 15 minutes also breaks pairing. Short follow-ups on budget-limited pipeline models can use the previous exchange to rank tools.
- **SQLite FTS5 + BM25 Search (`plugins/recall_all.py`):** Instant ranked search across `long_term.json`, `chat_history.jsonl`, `reports/*.md`, and `rewind_timeline.sqlite3`.
- **Live Tool Observability (`plugins/aura_diagnostics.py`):** Tracks per-tool call counts, average latency, and error counts in real time. Startup preloads the installed app catalog and memory index.
- **MCP sessions** start on the first tool listing or call. Aura reuses one process per server, queues calls to that server for up to two seconds, and closes idle sessions after five minutes. A lost connection never triggers an automatic replay. Use `aura_diagnostics` with action `mcp` to check active sessions, starts, and reuses. Slow calls return results to the HUD after two seconds. Without a HUD, each server exchange has a 2.5-second timeout.
- **Tool selection for smaller models** ranks extra tools for each request when a pipeline provider limits tool count or size. Core tools retain priority. Gemini Live keeps its full tool list.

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

**Aura OS** is created, customized, and maintained by **Ayush Viradiya** ([github.com/ayush-viradiya](https://github.com/ayush-viradiya)).  
Licensed under **CC BY-NC 4.0** — see [LICENSE](LICENSE) for full terms and required attribution notice.
