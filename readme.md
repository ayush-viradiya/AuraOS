<p align="center">
  <img src="assets/auraos_hero.svg" width="100%" alt="Aura OS — Ayush’s Unified Responsive Assistant" />
</p>

<h2 align="center">An Operating Assistant That Sees, Hears, Remembers &amp; Defends.</h2>

<p align="center">
  Speak naturally in <strong>English, Hindi, or Hinglish</strong>. Interrupt and redirect actions mid-sentence.<br/>
  Unify real-time voice, v4 face &amp; voice biometrics, autonomous desktop control, Android mirroring, and local AI failover inside one holographic HUD.
</p>

<p align="center">
  <a href="https://github.com/ayush-viradiya/AuraOS/actions/workflows/ci.yml"><img src="https://github.com/ayush-viradiya/AuraOS/actions/workflows/ci.yml/badge.svg" alt="AuraOS CI" /></a>
  <a href="https://ayush-viradiya.github.io/AuraOS/"><img src="https://img.shields.io/badge/Live_Demo-Launch_Now-00FF9D?style=flat-square&amp;labelColor=061523&amp;logo=googlechrome&amp;logoColor=00FF9D" alt="Launch Live Demo" /></a>
  <a href="requirements.txt"><img src="https://img.shields.io/badge/Python-3.11-22d3ee?style=flat-square&amp;labelColor=061523&amp;logo=python&amp;logoColor=white" alt="Python 3.11" /></a>
  <a href="gui/"><img src="https://img.shields.io/badge/HUD-PyQt6-5eead4?style=flat-square&amp;labelColor=061523&amp;logo=qt&amp;logoColor=white" alt="PyQt6 Desktop HUD" /></a>
  <a href="core/face_memory.py"><img src="https://img.shields.io/badge/Biometrics-YuNet_%2B_SFace_v4-38bdf8?style=flat-square&amp;labelColor=061523&amp;logo=opencv&amp;logoColor=white" alt="OpenCV Biometrics" /></a>
  <a href="plugins/android_control.py"><img src="https://img.shields.io/badge/Mobile-Android_ADB-a3e635?style=flat-square&amp;labelColor=061523&amp;logo=android&amp;logoColor=white" alt="Android via ADB" /></a>
  <a href="SECURITY.md"><img src="https://img.shields.io/badge/Security-Policy-f59e0b?style=flat-square&amp;labelColor=061523" alt="Security Policy" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-CC_BY--NC_4.0-c4b5fd?style=flat-square&amp;labelColor=061523" alt="CC BY-NC 4.0" /></a>
</p>

<p align="center">
  <a href="https://ayush-viradiya.github.io/AuraOS/"><strong>▶ LIVE DEMO</strong></a>　·　
  <a href="#why-aura-os">Why Aura</a>　·　
  <a href="#architecture">Architecture</a>　·　
  <a href="#capabilities">Capabilities</a>　·　
  <a href="#command-matrix">Commands</a>　·　
  <a href="#quick-start">Quick Start</a>　·　
  <a href="#developer-guide">Developers</a>
</p>

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Live Interactive Demo

<p align="center">
  <a href="https://ayush-viradiya.github.io/AuraOS/"><img src="demo/preview.png" width="100%" alt="Aura OS interactive demo console with holographic reactor, activity log, virtual desktop, and Android mirror" /></a>
</p>

<table>
  <tr>
    <td width="33%" valign="top">
      <strong>🌐 Hosted Web Demo</strong><br/>
      <a href="https://ayush-viradiya.github.io/AuraOS/">Launch ayush-viradiya.github.io/AuraOS ↗</a><br/>
      <sub>Zero install · Instant browser launch via GitHub Pages (enable once under <i>Settings → Pages → GitHub Actions</i>).</sub>
    </td>
    <td width="33%" valign="top">
      <strong>📦 Single-File Offline Demo</strong><br/>
      <a href="demo/AuraOS.html">Download <code>demo/AuraOS.html</code> ↗</a><br/>
      <sub>Click <i>Download raw file</i> and double-click to run locally in any browser — no server or API key needed.</sub>
    </td>
    <td width="34%" valign="top">
      <strong>💻 Full Desktop OS</strong><br/>
      <a href="#quick-start">Install with Python 3.11 ↗</a><br/>
      <sub>Real mic, webcam biometrics, desktop control, Telegram deck, Android ADB mirror &amp; Ollama failover.</sub>
    </td>
  </tr>
</table>

> **What’s inside the demo:** A guided virtual-desktop tour, interactive command console (`Remember the launch is Friday`, `Open notes`, `Start a 1 minute timer`), color-shifting reactor core, and a **112-entry Playground** with live controls and scripted scenarios. Runs strictly on mock local data — never touches your real desktop, camera, or accounts.

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Why Aura OS

<table>
  <tr>
    <td align="center" width="20%"><strong>68</strong><br/><sub><a href="plugins/">Plugins</a></sub></td>
    <td align="center" width="20%"><strong>22</strong><br/><sub><a href="actions/">Action Tools</a></sub></td>
    <td align="center" width="20%"><strong>22</strong><br/><sub><a href="skills/">Skill Packs</a></sub></td>
    <td align="center" width="20%"><strong>3</strong><br/><sub><a href="agents/">Background Agents</a></sub></td>
    <td align="center" width="20%"><strong>10</strong><br/><sub>HD Live Voices</sub></td>
  </tr>
</table>

| Capability | Typical Web Chatbot | Basic Voice Script | **Aura OS** |
| :--- | :---: | :---: | :---: |
| Real-time two-way voice + Hinglish | ❌ | ⚠️ Basic | ✅ **Gemini Live + Local Pipeline** |
| Mid-sentence corrections (`Live Operator`) | ❌ | ❌ | ✅ **Tracks & cancels superseded steps** |
| Local face & voice biometrics | ❌ | ❌ | ✅ **4-View TTA + 55-D Voiceprints** |
| Active-defense lock & tamper alerts | ❌ | ❌ | ✅ **Challenge liveness + Duress PIN** |
| Autonomous PC + Android control | ❌ | ❌ | ✅ **Aura Pointer + ADB 60 FPS Mirror** |
| Offline/quota AI failover | ❌ | ❌ | ✅ **Gemini → Ollama → Groq** |
| Zero-LLM instant commands | ❌ | ❌ | ✅ **`<10ms` local fast-path router** |

### Mid-Sentence Correction (Live Operator)

> *“Aura, open GitHub. Call the repository ‘Orbit’… no, sorry, ‘Orbit Labs’… **mera matlab ‘Orbit Studio’**.”*

```diff
- Orbit
- Orbit Labs
+ Orbit Studio
```

The [Live Operator](LIVE_OPERATOR.md) updates the pending intent while you speak, drops superseded queued actions, and opens a **read-only project review** (name, folder, visibility) inside the HUD before anything consequential runs.

[Correction test suite ↗](tests/test_live_operator.py) · [Live session coordinator ↗](core/live_session.py)

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Architecture

### System Topology

```mermaid
flowchart TB
    subgraph Inputs ["Multimodal Inputs"]
        MIC["Live Microphone\n+ Streaming Speaker Gate"]
        CAM["Shared CameraHub\n(YuNet + SFace ONNX)"]
        TG["Telegram Mission Control"]
        WA["WhatsApp Desktop"]
    end

    subgraph Core ["Aura OS Core Orchestrator (main.py)"]
        FAST["Fast-Path Router\n(<10ms zero-LLM)"]
        AI["Hybrid AI Router\nGemini Live · Ollama · Groq"]
        SEC["Security & Biometrics\nFace Lock · Voice ID · Privacy Guard"]
        WD["Watchdog & Power Sense\nAuto-recovery · Battery scaling"]
    end

    subgraph Execution ["Verified Execution Surfaces"]
        HUD["Holographic PyQt6 HUD\n+ Aura Pointer + Lip Sync"]
        PC["OS Actions & Desktop Pilot\nApps · Files · Chrome Bridge"]
        PH["Android Control (ADB)\n+ 60 FPS scrcpy Mirror"]
        MEM["Hybrid SQLite Memory\nKnowledge Graph · PDF Reports"]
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

### Active-Defense Security & Biometric Pipeline

```mermaid
sequenceDiagram
    participant U as Person at Desk
    participant C as CameraHub / Mic
    participant B as Face + Voice Engine
    participant S as Security Policy
    participant H as HUD / Telegram

    U->>C: Approaches PC / speaks
    C->>B: 4-View Gamma TTA + 55-D Voiceprint
    B->>B: 6-Signal Match + Lookalike Margin + Liveness
    alt Verified Owner
        B->>S: VERIFIED_OWNER_DUAL / OWNER_FACE
        S->>H: Restore hidden windows + Return Briefing
    else Known Guest (no Owner)
        B->>S: Privacy Shield Trigger
        S->>H: Minimize sensitive windows (no hostile alarm)
    else Stranger / Spoof / Tamper
        B->>S: Bump Threat Score (LOW → CRITICAL)
        S->>H: Challenge Liveness · Snapshot · Hash-Chained Log · Alert
    end
```

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Capabilities

<details open>
<summary><b>01 · Human Voice Realism, Live Pipeline &amp; Holographic HUD</b></summary>

- **10 Expressive Gemini Live HD Voices:** Default **`Orus`**, plus `Algieba`, `Enceladus`, `Achird`, `Charon`, `Puck`, `Fenrir`, `Aoede`, `Kore`, and `Sulafat` — switchable in the 2×5 Settings grid or by voice with **instant live hot-reload** wired into [`main.py`](main.py).
- **8-Emotion Prosody & Broadcast DSP Mastering ([`core/voice_realism.py`](core/voice_realism.py)):** Spoken humanizer (strips markdown, expands units/abbreviations, speaks filenames cleanly) + pure-NumPy mastering chain (DC removal, ~75 Hz high-pass, analog soft warmth, micro fade-in/out, peak normalization).
- **Live Draft & Viseme Lip Sync:** Capture checklists, reorder items, and undo edits without losing newer revisions. [`VisemeStream`](core/viseme.py) syncs avatar mouth shapes to speech.
- **Modular Speech Pipeline:** Run Gemini Live for native two-way audio or swap in independent STT, LLM (Ollama/Groq), and TTS engines ([`providers/engine_pipeline.py`](providers/engine_pipeline.py)).

[`core/voice_realism.py`](core/voice_realism.py) · [`plugins/voice_control.py`](plugins/voice_control.py) · [`core/live_draft.py`](core/live_draft.py) · [`gui/hud.py`](gui/hud.py)

</details>

<details open>
<summary><b>02 · v4 Deep Face Recognition &amp; Multi-Person Memory</b></summary>

- **Conditional 4-View Adaptive Gamma TTA ([`core/face_memory.py`](core/face_memory.py)):** Fuses original, horizontally flipped, LAB-CLAHE, and automatic gamma-corrected crops for tough dim/backlit webcams.
- **Outlier Pruning & Sub-Centroids:** MAD outlier pruning, diverse exemplar selection, and up to **3 cosine k-means++ sub-centroids** per person (covers glasses, lighting, and expressions).
- **6-Signal Anti-Confusion Verification:** Combines centroid cosine, sub-centroid cosine, pose-matched centroid, top-3 sample mean, L2 norm, and 5-landmark facial geometry ratios with a **Hard-Negative Lookalike Margin Guard**.
- **Unknown-Visitor Clustering & Promotion:** Recurring strangers are grouped locally as `Visitor #1, #2...` and promoted into named profiles in one command (`promote_visitor`).
- **Diagnostics:** Pairwise `compare`, biometric security `audit` (0–100 health), profile `drift` detection, time-aware greetings, and optional Gemini Vision `analyze`.

[`core/face_memory.py`](core/face_memory.py) · [`plugins/face_memory.py`](plugins/face_memory.py) · [`core/camera_hub.py`](core/camera_hub.py)

</details>

<details open>
<summary><b>03 · Hardened Active-Defense Face Lock &amp; Tamper-Evident Forensics</b></summary>

- **Active Challenge Liveness ([`plugins/face_lock.py`](plugins/face_lock.py)):** High-Alert and night modes issue a random head-pose challenge (`left`/`right`/`up`/`down`) to block live video replay attacks.
- **Layered Lock Defenses:** Multi-face bystander guard, camera-tamper detection (covered/blinded), USB & charger unplug alerts, repeat-intruder fingerprinting, exponential anti-brute-force cooldown, and live HUD reticle overlays.
- **Dynamic Threat Escalation:** Real-time threat score (`0–100`, `LOW` → `CRITICAL`) escalates verification to 4 consecutive frames with a tightened cosine floor.
- **Emergency & Night Controls:** Walk-away auto-lock (`arm_away`), scheduled night strict hours, panic `lockdown`, silent **duress PIN** ([`core/inputlock.py`](core/inputlock.py)), optional secondary **passphrase 2FA**, and SHA-256 **hash-chained security log** (`memory/security_events.jsonl`).

[`plugins/face_lock.py`](plugins/face_lock.py) · [`core/inputlock.py`](core/inputlock.py) · [`core/security_sync.py`](core/security_sync.py) · [`plugins/sentry_mode.py`](plugins/sentry_mode.py)

</details>

<details>
<summary><b>04 · Speaker Voice Biometrics &amp; Owner-Priority Gate</b></summary>

- **55-D Acoustic Voiceprints ([`core/voice_id.py`](core/voice_id.py)):** MFCC mean/std, delta-MFCC, autocorrelation F0 pitch statistics, spectral shape, and formant band ratios — 100% offline with NumPy.
- **Owner-Priority Arbitration:** Recognizes Owner alongside roommates/friends/family. When voices overlap, **Owner always wins primary control** (`owner_override=True`).
- **Permission Guard & Streaming Gate:** Restricts sensitive actions (`lockdown`, `delete`, `shell`, `pin`, etc.) to the verified Owner, integrates [`LiveSpeakerGate`](core/live_speaker_gate.py) with smooth holdover filtering, and reports fused Face + Voice trust verdicts (`VERIFIED_OWNER_DUAL`).

[`core/voice_id.py`](core/voice_id.py) · [`plugins/voice_id.py`](plugins/voice_id.py) · [`core/live_speaker_gate.py`](core/live_speaker_gate.py)

</details>

<details>
<summary><b>05 · Unified Smart Desk, Privacy Auto-Hide &amp; Self-Healing Watchdog</b></summary>

- **Smart Desk Mode ([`plugins/smart_desk.py`](plugins/smart_desk.py)):** Coordinates `arrive` (restores windows, time-aware mood, contextual briefing) and `leave` (hides sensitive apps, battery-aware power scaling).
- **Privacy Guard ([`core/privacy_guard.py`](core/privacy_guard.py)):** Auto-minimizes sensitive windows (`WhatsApp`, `Gmail`, banking, vaults, `.env`, `Telegram`, incognito) when non-owners are present, restoring only those exact windows for the Owner.
- **Behavior Monitor & Watchdog:** Privacy-respecting anomaly scorer ([`core/behavior_guard.py`](core/behavior_guard.py), zero keylogging) and self-healing probe + auto-recovery ([`core/watchdog.py`](core/watchdog.py)).

[`plugins/smart_desk.py`](plugins/smart_desk.py) · [`core/privacy_guard.py`](core/privacy_guard.py) · [`core/behavior_guard.py`](core/behavior_guard.py) · [`core/watchdog.py`](core/watchdog.py) · [`core/power_sense.py`](core/power_sense.py)

</details>

<details>
<summary><b>06 · Desktop Pilot, Aura Pointer &amp; Chrome Bridge</b></summary>

- **Aura Pointer ([`gui/aura_cursor.py`](gui/aura_cursor.py)):** Always-on-top, click-through, capture-excluded cyan cursor with cubic-Bezier glide paths, trail ripples, and live action pill (`Esc` aborts anytime).
- **Closed-Loop Screen Agent ([`plugins/screen_agent.py`](plugins/screen_agent.py)):** Inspects Windows controls, verifies before/after screen changes, and executes streamed [Pilot DSL](core/pilot_dsl.py) commands.
- **Chrome Bridge & Macros:** Browser extension + native host ([`integrations/chrome_bridge/README.md`](integrations/chrome_bridge/README.md)), Workspace Director, and repeatable semantic macros.

[`plugins/screen_agent.py`](plugins/screen_agent.py) · [`core/pilot_dsl.py`](core/pilot_dsl.py) · [`gui/aura_cursor.py`](gui/aura_cursor.py) · [`integrations/chrome_bridge/README.md`](integrations/chrome_bridge/README.md)

</details>

<details>
<summary><b>07 · Hybrid Memory, Knowledge Graph, Study Coach &amp; Audio Copilot</b></summary>

- **Local SQLite Recall ([`core/hybrid_memory.py`](core/hybrid_memory.py)):** Searches saved facts, past conversations, and reports with timeline awareness and conflict detection.
- **Knowledge Graph & Flashcards:** Maps relationships across notes ([`plugins/knowledge_graph.py`](plugins/knowledge_graph.py)) and schedules reviews via SM-2 spaced repetition ([`plugins/ai_professor.py`](plugins/ai_professor.py)).
- **Audio Copilot & Rewind:** Optional WASAPI loopback capture (works with Bluetooth) for lecture notes and a bounded local activity timeline.

[`core/hybrid_memory.py`](core/hybrid_memory.py) · [`plugins/knowledge_graph.py`](plugins/knowledge_graph.py) · [`plugins/ai_professor.py`](plugins/ai_professor.py) · [`plugins/system_audio_copilot.py`](plugins/system_audio_copilot.py)

</details>

<details>
<summary><b>08 · Mission Control, Background Agents &amp; Luxury PDFs</b></summary>

- **Persistent Missions ([`core/mission_control.py`](core/mission_control.py)):** Breaks multi-step goals into dependent checkpoints, checks saved file fingerprints on resume, and streams live progress in the HUD.
- **Autonomous Agents:** Long-running research and writing powered by [`researcher`](agents/researcher.md), [`analyst`](agents/analyst.md), and [`general`](agents/general.md) profiles via [`core/tasks/engine.py`](core/tasks/engine.py).
- **Styled PDF Reports:** Formats Markdown tables and findings into polished A4 PDFs with [`core/doc_formatter.py`](core/doc_formatter.py).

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

## Command Matrix

Frequent phrases bypass cloud model latency via [`core/fast_commands.py`](core/fast_commands.py) in **`<10ms`**.

| Say / Type | Telegram Command | Effect |
| :--- | :--- | :--- |
| `Lock karo` / `Face lock` | `/fast lock` | Hardened active-defense Face Lock |
| `Panic lockdown` | `/lockdown` | `CRITICAL 100/100` lock + snapshot + alert |
| `Security check` | `/sec_check` | Unified posture score + SHA-256 log verification |
| `Threat report` | `/threat` | Threat score, repeat intruders & guest visits |
| `Who is here?` | `/fast who is here` | Multi-face 6-signal scan |
| `Kaun bol raha hai?` | `/fast kaun bol raha hai` | 55-D speaker voiceprint identification |
| `Ownership status` | `/fast ownership status` | Fused Face + Voice trust verdict |
| `Switch voice to Algieba` | `/fast switch voice to Algieba` | Hot-reloads live Gemini voice session |
| `System health` | `/fast system health` | Watchdog + DB + Battery Health Card |
| `Privacy hide` / `Privacy restore` | `/fast privacy hide` | Minimizes / restores sensitive windows |
| `Readiness check` | — | Checks available backends & fallbacks |
| `Deeply enroll my face as owner` | — | 20-sample multi-view Gamma TTA face enrollment |

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Quick Start

**Target:** Windows 10/11 with **Python 3.11** (PowerShell). *(macOS/Linux supported for core voice, dashboard & cross-platform actions.)*

```powershell
# 1. Clone & set up isolated environment
git clone https://github.com/ayush-viradiya/AuraOS.git
cd AuraOS
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Launch the HUD
.\.venv\Scripts\python.exe main.py
```

1. Paste your [Gemini API key](https://aistudio.google.com/app/apikey) in the first-time setup screen.
2. Select your microphone and speakers, then try **“Readiness check”** and **“Voice status”**.
3. Set an **Unlock PIN** in Settings before enabling Face Lock or walk-away auto-lock.

<details>
<summary><b>Optional Equipment &amp; Troubleshooting</b></summary>

| Integration | Setup |
| :--- | :--- |
| **Local LLM Fallback** | Install Ollama → `ollama pull qwen2.5:3b` → select under **Providers → Sidecar**. |
| **Local Speech Preview** | Follow the [Windows preview guide](LIVE_OPERATOR.md) for the optional Whisper worker. |
| **Bluetooth Audio Copilot** | `.\.venv\Scripts\python.exe -m pip install pyaudiowpatch` (WASAPI loopback). |
| **Chrome Tabs Bridge** | Install the [extension and native host](integrations/chrome_bridge/README.md). |
| **Android 60 FPS Mirror** | Install ADB, authorize debugging on your phone, and optionally install `scrcpy`. |
| **Telegram Remote** | Add Bot Token & Authorized User ID under **Plugin Settings → Telegram Remote**. |

**Quick troubleshooting:** If PowerShell blocks venv activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`. If Telegram buttons don’t respond after saving settings, restart `main.py`.

</details>

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Developer Guide

| Layer | Entry Point | Responsibility |
| :--- | :--- | :--- |
| **Orchestrator** | [`main.py`](main.py) | Live audio loop, voice hot-reload & ordered tool dispatch |
| **Desktop HUD** | [`ui.py`](ui.py) → [`gui/window.py`](gui/window.py) | Single Qt main thread; worker updates marshaled via signals |
| **Tools** | [`actions/`](actions/) · [`plugins/`](plugins/) | Background execution returning short spoken summaries |
| **Skills** | [`core/skill_loader.py`](core/skill_loader.py) | Declarative TOML packs handed into Mission Control |
| **Providers** | [`providers/`](providers/) · [`core/gemini.py`](core/gemini.py) | Multi-model routing, deadlines, cooldowns & failover |
| **CI &amp; Demo** | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) · [`.github/workflows/pages.yml`](.github/workflows/pages.yml) | Automated verification + GitHub Pages live demo deploy |

```powershell
# Run core biometric, security, voice & smart-hub test suites
.\.venv\Scripts\python.exe -m pytest tests/test_face_memory.py tests/test_voice_id.py tests/test_voice_realism.py tests/test_next_tier.py tests/test_smart_hub.py -v

# Run capability scorecard
.\.venv\Scripts\python.exe -m tools.eval_suite
```

Read [`AGENTS.md`](AGENTS.md) before contributing. Plugins declare `PLUGIN` and export `run(parameters, player=None, session_memory=None)`, must never touch Qt widgets directly, and must return concise speech-ready strings.

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Security &amp; Privacy

- **Local-First Biometrics:** Face embeddings, voiceprints, intruder snapshots, activity timelines, and SQLite indexes stay strictly on your machine.
- **Zero Accidental Leaks:** `.gitignore` excludes `config/api_keys.json`, `config/mcp_servers.json`, `config/certs/`, `memory/*.json`, `memory/*.sqlite3*`, `uploads/`, and `reports/`.
- **Human-in-the-Loop Safety:** Irreversible actions require confirmation; reversible edits support *“undo that”*.
- **Security Policy:** See [`SECURITY.md`](SECURITY.md) for responsible disclosure.

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

<p align="center">
  <img src="assets/aura_os_logo.jpg" width="64" alt="Aura OS emblem" /><br/>
  <strong>Aura OS · Ayush’s Unified Responsive Assistant</strong><br/>
  Built and maintained by <a href="https://github.com/ayush-viradiya"><strong>Ayush Viradiya</strong></a><br/>
  <sub>Originally adapted from Mark-LVII / MARK 56 by FatihMakes · <a href="LICENSE">CC BY-NC 4.0</a> · Non-commercial use only</sub>
</p>
