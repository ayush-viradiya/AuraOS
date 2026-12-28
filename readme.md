<p align="center">
  <img src="assets/auraos_hero.svg" width="100%" alt="Aura OS — Ayush’s Unified Responsive Assistant" />
</p>

<h3 align="center">
  <strong>Autonomous Voice, Vision, Biometric &amp; Multi-Device Desktop Operating Assistant</strong>
</h3>

<p align="center">
  Speak naturally in <strong>English, Hindi, or Hinglish</strong>. Interrupt and redirect tasks mid-sentence.<br/>
  Operate your Windows desktop, Android phone, Telegram deck, and local AI models from one holographic HUD.
</p>

<p align="center">
  <a href="https://github.com/ayush-viradiya/AuraOS/actions/workflows/ci.yml"><img src="https://github.com/ayush-viradiya/AuraOS/actions/workflows/ci.yml/badge.svg" alt="AuraOS CI" /></a>
  <a href="https://ayush-viradiya.github.io/AuraOS/"><img src="https://img.shields.io/badge/Live_Demo-Launch_Now-00FF9D?style=flat-square&amp;labelColor=061523&amp;logo=googlechrome&amp;logoColor=00FF9D" alt="Launch Live Demo" /></a>
  <a href="requirements.txt"><img src="https://img.shields.io/badge/Python-3.11-22d3ee?style=flat-square&amp;labelColor=061523&amp;logo=python&amp;logoColor=white" alt="Python 3.11" /></a>
  <a href="gui/"><img src="https://img.shields.io/badge/HUD-PyQt6-5eead4?style=flat-square&amp;labelColor=061523&amp;logo=qt&amp;logoColor=white" alt="PyQt6 Desktop HUD" /></a>
  <a href="core/face_memory.py"><img src="https://img.shields.io/badge/Biometrics-YuNet_%2B_SFace_v4-38bdf8?style=flat-square&amp;labelColor=061523&amp;logo=opencv&amp;logoColor=white" alt="OpenCV Biometrics" /></a>
  <a href="plugins/android_control.py"><img src="https://img.shields.io/badge/Mobile-Android_ADB-a3e635?style=flat-square&amp;labelColor=061523&amp;logo=android&amp;logoColor=white" alt="Android via ADB" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-CC_BY--NC_4.0-c4b5fd?style=flat-square&amp;labelColor=061523" alt="CC BY-NC 4.0" /></a>
</p>

<p align="center">
  <a href="https://ayush-viradiya.github.io/AuraOS/"><strong>▶ LAUNCH LIVE WEB DEMO</strong></a>　·　
  <a href="#quick-start">Quick Start</a>　·　
  <a href="#architecture">Architecture</a>　·　
  <a href="#deep-feature-breakdown">Capabilities</a>　·　
  <a href="#command-reference">Commands</a>　·　
  <a href="#developer-guide">Developers</a>
</p>

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Live Interactive Demo

Try Aura OS **directly in your browser** — no Python install, no clone, and no API key required.

<p align="center">
  <a href="https://ayush-viradiya.github.io/AuraOS/"><img src="demo/preview.png" width="100%" alt="Aura OS interactive demo console featuring holographic reactor, activity log, virtual desktop, and Android mirror" /></a>
</p>

| Option | How to Open | Notes |
| :--- | :--- | :--- |
| **Live Hosted Demo** | **[ayush-viradiya.github.io/AuraOS](https://ayush-viradiya.github.io/AuraOS/)** | Instant browser launch via GitHub Pages (enable *Settings → Pages → GitHub Actions* once if not yet enabled). |
| **Offline Single-File** | Open [`demo/AuraOS.html`](demo/AuraOS.html) → **Download raw file** → double-click | Works 100% locally in any modern browser. |

Inside the demo:
- **Guided Tour:** Watch the simulated Aura pointer open Chrome and launch Study Coach inside a virtual desktop, then explore the phone mirror, face scanner, briefing, memory graph, and quiz UI.
- **Interactive Console:** Try `Remember the launch is Friday`, `Open notes`, or `Start a 1 minute timer`. Tap the reactor core to switch HUD color themes.
- **Playground (112 entries):** Interactive previews (`Try`) and scripted flows (`Scenario`).
- **Privacy Note:** The [web demo](demo/) runs purely on local sample commands and mock data — it never touches your real desktop, camera, phone, or accounts.

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Executive Overview

Most AI tools are trapped inside a browser tab. **Aura OS** runs natively on your desktop inside a single-window **PyQt6 holographic HUD** designed for real-time voice interaction, visual desktop grounding, local biometric security, and cross-device orchestration.

<table>
  <tr>
    <td align="center" width="25%"><strong>68</strong><br/><sub>Modular <a href="plugins/">Plugins</a></sub></td>
    <td align="center" width="25%"><strong>22</strong><br/><sub>Core <a href="actions/">Action Tools</a></sub></td>
    <td align="center" width="25%"><strong>22</strong><br/><sub>Declarative <a href="skills/">Skill Packs</a></sub></td>
    <td align="center" width="25%"><strong>3</strong><br/><sub>Specialized <a href="agents/">Agents</a></sub></td>
  </tr>
</table>

### Mid-Sentence Correction (Live Operator)

> *“Aura, open GitHub. Call the repository ‘Orbit’… no, sorry, ‘Orbit Labs’… **mera matlab ‘Orbit Studio’**.”*

```diff
- Orbit
- Orbit Labs
+ Orbit Studio
```

The [Live Operator](LIVE_OPERATOR.md) tracks spoken corrections in real time, cancels superseded queued steps, and presents a **read-only project review** (name, folder, visibility) in the HUD before anything sensitive runs.

[Correction test suite ↗](tests/test_live_operator.py) · [Live session coordinator ↗](core/live_session.py)

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Architecture

```mermaid
flowchart TB
    subgraph Inputs ["Multimodal Inputs"]
        MIC["Live Microphone\n+ Streaming Speaker Gate"]
        CAM["Shared CameraHub\n(YuNet + SFace ONNX)"]
        TG["Telegram Mission Control"]
        WA["WhatsApp Desktop"]
    end

    subgraph Core ["Aura OS Core Orchestrator (main.py)"]
        FAST["Fast-Path Router\n(<10ms zero-LLM dispatch)"]
        AI["Hybrid AI Router\nGemini Live · Ollama · Groq"]
        SEC["Biometric & Security Layer\nFace Lock · Voice ID · Privacy Guard"]
        WD["Watchdog & Power Sense\nAuto-recovery · Battery scaling"]
    end

    subgraph Execution ["Verified Execution Surfaces"]
        HUD["Holographic PyQt6 HUD\n+ Aura Pointer + Lip Sync"]
        PC["OS Actions & Desktop Pilot\nApps · Files · Browser · Chrome Bridge"]
        PH["Android Control (ADB)\n+ 60 FPS scrcpy Mirror"]
        MEM["Hybrid SQLite Memory\nKnowledge Graph · Reports · Logs"]
    end

    Inputs --> FAST
    FAST --> Execution
    FAST --> AI
    AI --> SEC
    AI --> PC
    AI --> PH
    AI --> MEM
    SEC --> Execution
    WD -. probes & recovers .-> Core
    Core --> HUD
```

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Deep Feature Breakdown

<details open>
<summary><b>01 · Voice Realism, Live Pipeline &amp; Holographic HUD</b></summary>

- **10 Expressive Gemini Live Voices:** Default **`Orus`**, plus `Algieba`, `Enceladus`, `Achird`, `Charon`, `Puck`, `Fenrir`, `Aoede`, `Kore`, and `Sulafat` — selectable in the 2×5 Settings grid or by voice command with **live hot-reload** wired directly into [`main.py`](main.py).
- **8-Emotion Prosody & Broadcast DSP Mastering ([`core/voice_realism.py`](core/voice_realism.py)):** Speech humanizer (strips markdown, expands units/abbreviations, speaks filenames cleanly) paired with a pure-NumPy mastering chain (DC removal, ~75 Hz high-pass, soft analog saturation, micro fade-in/out, peak normalization).
- **Live Draft & Viseme Lip Sync:** Dictate checklists, move items, and undo edits while keeping newer revisions open. [`VisemeStream`](core/viseme.py) drives real-time mouth shapes on the HUD avatar.
- **Configurable Local Pipeline:** Run Gemini Live for two-way audio or swap in separate STT, LLM (Ollama/Groq), and TTS engines ([`providers/engine_pipeline.py`](providers/engine_pipeline.py)).

[`core/voice_realism.py`](core/voice_realism.py) · [`plugins/voice_control.py`](plugins/voice_control.py) · [`core/live_draft.py`](core/live_draft.py) · [`gui/hud.py`](gui/hud.py)

</details>

<details open>
<summary><b>02 · v4 Deep Face Recognition &amp; Multi-Person Memory</b></summary>

- **Adaptive 4-View Gamma TTA ([`core/face_memory.py`](core/face_memory.py)):** Fuses original, horizontally flipped, LAB-CLAHE, and conditional gamma-corrected crops for strong dim-room and backlit accuracy.
- **Outlier Pruning & Sub-Centroids:** MAD outlier rejection, diverse exemplar selection, and up to **3 cosine k-means++ sub-centroids** per person to cover lighting/glasses/expression variation.
- **6-Signal Anti-Confusion Verification:** Evaluates global centroid cosine, sub-centroid cosine, pose-matched centroid, top-3 sample mean, L2 norm, and 5-landmark facial geometry ratios with a **Hard-Negative Lookalike Margin Guard**.
- **Unknown-Visitor Clustering & Promotion:** Recurring strangers are grouped locally as `Visitor #1, #2...` and promoted into named profiles in one command (`promote_visitor`).
- **Diagnostics:** Pairwise `compare`, biometric security `audit` (0–100 health), profile `drift` detection, time-aware greetings, and optional Gemini Vision `analyze`.

[`core/face_memory.py`](core/face_memory.py) · [`plugins/face_memory.py`](plugins/face_memory.py) · [`core/camera_hub.py`](core/camera_hub.py)

</details>

<details open>
<summary><b>03 · Hardened Active-Defense Face Lock &amp; Security Forensics</b></summary>

- **Active Head-Turn Challenge Liveness ([`plugins/face_lock.py`](plugins/face_lock.py)):** High-Alert and night modes require a random head-pose challenge (`left`/`right`/`up`/`down`) to block video replay attacks.
- **Layered Lock Defenses:** Multi-face bystander guard, camera-tamper detection (covered/blinded), USB & charger unplug alerts, repeat-intruder fingerprinting, exponential anti-brute-force cooldown, and live HUD reticle overlays.
- **Dynamic Threat Escalation:** Real-time threat score (`0–100`, `LOW` → `CRITICAL`) escalates to 4-frame strict verification with a boosted cosine floor.
- **Smart Modes & Fallbacks:** Walk-away auto-lock (`arm_away`), scheduled night strict hours, panic `lockdown`, silent **duress PIN** ([`core/inputlock.py`](core/inputlock.py)), optional secondary **passphrase 2FA**, and SHA-256 **hash-chained security log** (`memory/security_events.jsonl`).

[`plugins/face_lock.py`](plugins/face_lock.py) · [`core/inputlock.py`](core/inputlock.py) · [`core/security_sync.py`](core/security_sync.py) · [`plugins/sentry_mode.py`](plugins/sentry_mode.py)

</details>

<details>
<summary><b>04 · Speaker Voice Biometrics &amp; Owner-Priority Gate</b></summary>

- **55-D Acoustic Voiceprints ([`core/voice_id.py`](core/voice_id.py)):** Extracts MFCC mean/std, delta-MFCC, autocorrelation F0 pitch statistics, spectral shape, and formant band energy ratios — 100% offline with NumPy.
- **Multi-Speaker Memory & Owner Priority:** Memorizes Owner plus roommates/friends/family. When multiple voices overlap, **Owner always wins primary control** (`owner_override=True`).
- **Command Permission Policy & Streaming Gate:** Restricts sensitive actions (`lockdown`, `delete`, `shell`, `pin`, etc.) to the verified Owner, pairs with [`LiveSpeakerGate`](core/live_speaker_gate.py) for holdover-smoothed streaming filtering, and reports fused Face + Voice ownership verdicts (`VERIFIED_OWNER_DUAL`).

[`core/voice_id.py`](core/voice_id.py) · [`plugins/voice_id.py`](plugins/voice_id.py) · [`core/live_speaker_gate.py`](core/live_speaker_gate.py)

</details>

<details>
<summary><b>05 · Unified Smart Desk, Privacy Auto-Hide &amp; Self-Healing Watchdog</b></summary>

- **Smart Desk Mode ([`plugins/smart_desk.py`](plugins/smart_desk.py)):** Coordinates `arrive` (restore windows, time-aware mood, contextual welcome briefing) and `leave` (hide sensitive apps, battery-aware power scaling).
- **Privacy Guard ([`core/privacy_guard.py`](core/privacy_guard.py)):** Automatically minimizes sensitive windows (`WhatsApp`, `Gmail`, banking, vaults, `.env`, `Telegram`, incognito) when non-owners are detected, and restores only those exact windows for the Owner.
- **Behavior Monitor & Watchdog:** Privacy-respecting anomaly scorer ([`core/behavior_guard.py`](core/behavior_guard.py), zero keylogging) and self-healing subsystem probe + auto-recovery ([`core/watchdog.py`](core/watchdog.py)).

[`plugins/smart_desk.py`](plugins/smart_desk.py) · [`core/privacy_guard.py`](core/privacy_guard.py) · [`core/behavior_guard.py`](core/behavior_guard.py) · [`core/watchdog.py`](core/watchdog.py) · [`core/power_sense.py`](core/power_sense.py)

</details>

<details>
<summary><b>06 · Desktop Pilot, Aura Pointer &amp; Chrome Bridge</b></summary>

- **Aura Pointer ([`gui/aura_cursor.py`](gui/aura_cursor.py)):** Always-on-top, click-through, capture-excluded cyan cursor with cubic-Bezier glide paths, trail ripples, and live action pill (`Esc` aborts immediately).
- **Closed-Loop Screen Agent ([`plugins/screen_agent.py`](plugins/screen_agent.py)):** Inspects Windows controls, compares before/after screenshots, and executes streamed [Pilot DSL](core/pilot_dsl.py) commands step by step.
- **Chrome Bridge & Macros:** Native messaging host + browser extension ([`integrations/chrome_bridge/README.md`](integrations/chrome_bridge/README.md)), Workspace Director, and repeatable desktop macros.

[`plugins/screen_agent.py`](plugins/screen_agent.py) · [`core/pilot_dsl.py`](core/pilot_dsl.py) · [`gui/aura_cursor.py`](gui/aura_cursor.py) · [`integrations/chrome_bridge/README.md`](integrations/chrome_bridge/README.md)

</details>

<details>
<summary><b>07 · Hybrid Memory, Knowledge Graph, Study Coach &amp; Audio Copilot</b></summary>

- **Local SQLite Recall ([`core/hybrid_memory.py`](core/hybrid_memory.py)):** Searches saved facts, past conversations, and reports with timeline awareness and conflict checks.
- **Knowledge Graph & Flashcards:** Explores relationships between topics ([`plugins/knowledge_graph.py`](plugins/knowledge_graph.py)) and schedules reviews via SM-2 spaced repetition ([`plugins/ai_professor.py`](plugins/ai_professor.py)).
- **System Audio Copilot & Laptop Rewind:** Optional WASAPI loopback capture (works with Bluetooth headphones) for live lecture notes and a bounded local activity timeline.

[`core/hybrid_memory.py`](core/hybrid_memory.py) · [`plugins/knowledge_graph.py`](plugins/knowledge_graph.py) · [`plugins/ai_professor.py`](plugins/ai_professor.py) · [`plugins/system_audio_copilot.py`](plugins/system_audio_copilot.py)

</details>

<details>
<summary><b>08 · Mission Control, Background Agents &amp; PDF Reports</b></summary>

- **Persistent Missions ([`core/mission_control.py`](core/mission_control.py)):** Splits complex multi-step work into dependent checkpoints, validates saved file fingerprints on resume, and streams progress into the HUD.
- **Autonomous Agents:** Long-running tasks use [`researcher`](agents/researcher.md), [`analyst`](agents/analyst.md), and [`general`](agents/general.md) profiles inside the background task engine ([`core/tasks/engine.py`](core/tasks/engine.py)).
- **Luxury PDF Rendering:** Formats structured Markdown into styled A4 reports via [`core/doc_formatter.py`](core/doc_formatter.py).

[`core/mission_control.py`](core/mission_control.py) · [`core/mission_plan.py`](core/mission_plan.py) · [`core/tasks/engine.py`](core/tasks/engine.py)

</details>

<details>
<summary><b>09 · Android Control, 60 FPS Mirror, Telegram &amp; WhatsApp</b></summary>

- **Android Bridge (ADB):** Zero-root UI-XML semantic control (`unlock`, `tap_text`, `send_message`, `search_in_app`, `clear_box`), distinguishing WhatsApp vs WhatsApp Business, with scrcpy 60 FPS mirroring and HUD fallback ([`gui/phone_mirror.py`](gui/phone_mirror.py)).
- **Telegram Mission Control:** `/deck`, `/remote`, `/watch`, `/apps`, `/top`, `/grab`, `/clip`, `/panic`, plus security commands `/lockdown`, `/threat`, `/intruders`, `/sec_check`, `/away_lock`, and `/fast`.
- **WhatsApp Desktop AI:** Opt-in 1-on-1 auto-reply with group-chat blocking, welcome-back briefing, and urgent Telegram escalation.

[`core/android_bridge.py`](core/android_bridge.py) · [`gui/phone_mirror.py`](gui/phone_mirror.py) · [`dashboard/`](dashboard/) · [`plugins/telegram_remote.py`](plugins/telegram_remote.py) · [`plugins/whatsapp.py`](plugins/whatsapp.py)

</details>

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Command Reference

Frequent commands route through [`core/fast_commands.py`](core/fast_commands.py) locally in **`<10ms`** without waiting for a cloud model round-trip.

| Command / Phrase | Telegram Shortcut | Behavior |
| :--- | :--- | :--- |
| `Lock karo` / `Face lock` | `/fast lock` | Engages hardened active-defense Face Lock |
| `Panic lockdown` | `/lockdown` | `CRITICAL 100/100` lock + snapshot + alert |
| `Security check` | `/sec_check` | Unified posture score + SHA-256 log integrity check |
| `Threat report` | `/threat` | Live threat score, repeat intruders & guest visits |
| `Who is here?` | `/fast who is here` | Multi-face scan with 6-signal breakdown |
| `Kaun bol raha hai?` | `/fast kaun bol raha hai` | 55-D speaker voiceprint identification |
| `Ownership status` | `/fast ownership status` | Fused Face + Voice ownership trust verdict |
| `Switch voice to Algieba` | `/fast switch voice to Algieba` | Hot-reloads live Gemini voice session |
| `System health` | `/fast system health` | Unified Watchdog + DB + Battery Health Card |
| `Privacy hide` / `Privacy restore` | `/fast privacy hide` | Minimizes / restores sensitive windows |

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Quick Start

**Target environment:** Windows 10/11 with **Python 3.11** and PowerShell. *(macOS/Linux supported for core voice, dashboard, and non-Windows actions.)*

### 1. Clone &amp; Install

```powershell
git clone https://github.com/ayush-viradiya/AuraOS.git
cd AuraOS
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. Launch Aura OS

```powershell
.\.venv\Scripts\python.exe main.py
```

On first launch, enter your [Gemini API key](https://aistudio.google.com/app/apikey) in the setup screen, choose your microphone/speakers, and test **“Readiness check”** and **“Voice status”**.

<details>
<summary><b>Optional Integrations &amp; Backends</b></summary>

| Integration | Setup |
| :--- | :--- |
| **Local LLM Fallback** | Install Ollama and run `ollama pull qwen2.5:3b`, then select it under **Providers → Sidecar**. |
| **Local Speech Preview** | Follow the [Windows preview guide](LIVE_OPERATOR.md) to enable the optional Whisper worker. |
| **WASAPI Playback Capture** | Run `.\.venv\Scripts\python.exe -m pip install pyaudiowpatch` for Bluetooth-compatible audio copilot. |
| **Chrome Tabs Bridge** | Install the [extension and native host](integrations/chrome_bridge/README.md). |
| **Android Mirror (60 FPS)** | Install ADB, authorize USB/Wireless debugging on your phone, and optionally install `scrcpy`. |
| **Telegram Remote** | Add your Bot Token and Authorized User ID under **Plugin Settings → Telegram Remote**. |
| **Face Lock &amp; Auto-Lock** | Set an **Unlock PIN** in Settings first, then run *“Deeply enroll my face as owner”*. |

</details>

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Developer Guide

| Layer | Entry Point | Responsibility |
| :--- | :--- | :--- |
| **Voice Session** | [`main.py`](main.py) | Async audio streams, live turns, voice hot-reload & ordered tool dispatch |
| **Desktop HUD** | [`ui.py`](ui.py) → [`gui/window.py`](gui/window.py) | Single Qt main thread; signals marshal updates safely from workers |
| **Tools** | [`actions/`](actions/) · [`plugins/`](plugins/) | Worker-thread execution returning short spoken summaries |
| **Skills** | [`core/skill_loader.py`](core/skill_loader.py) | Declarative TOML pack discovery, readiness checks & mission handoff |
| **Providers** | [`providers/`](providers/) · [`core/gemini.py`](core/gemini.py) | Multi-model routing, deadlines, cooldowns & failover |
| **CI &amp; Tests** | [`tests/`](tests/) · [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | Automated regression suite & capability scorecard |

```powershell
# Run core CI test suites
.\.venv\Scripts\python.exe -m pytest tests/test_face_memory.py tests/test_voice_id.py tests/test_voice_realism.py tests/test_next_tier.py tests/test_smart_hub.py -v

# Run capability scorecard
.\.venv\Scripts\python.exe -m tools.eval_suite
```

Read [`AGENTS.md`](AGENTS.md) before modifying plugins or GUI code. Plugins declare `PLUGIN` and export `run(parameters, player=None, session_memory=None)`, must never block or touch Qt widgets directly, and must return short strings suitable for speech.

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Security &amp; Privacy

- **Local-First Biometrics:** Face embeddings, voiceprints, intruder snapshots, activity timelines, and SQLite indexes remain strictly on your device.
- **Zero Accidental Leaks:** `.gitignore` excludes `config/api_keys.json`, `config/mcp_servers.json`, `config/certs/`, `memory/*.json`, `memory/*.sqlite3*`, `uploads/`, and `reports/`.
- **Human-in-the-Loop Safety:** Irreversible actions require explicit confirmation; reversible edits support *“undo that”*.
- **Responsible Disclosure:** See [`SECURITY.md`](SECURITY.md) for private vulnerability reporting.

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

<p align="center">
  <img src="assets/aura_os_logo.jpg" width="64" alt="Aura OS emblem" /><br/>
  <strong>Aura OS · Ayush’s Unified Responsive Assistant</strong><br/>
  Built and maintained by <a href="https://github.com/ayush-viradiya"><strong>Ayush Viradiya</strong></a><br/>
  <sub>Originally adapted from Mark-LVII / MARK 56 by FatihMakes · <a href="LICENSE">CC BY-NC 4.0</a> · Non-commercial use only</sub>
</p>
