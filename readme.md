<p align="center">
  <img src="assets/auraos_hero.svg" alt="Aura OS Animated Holographic Banner" width="100%" />
</p>

<p align="center">
  <img src="assets/aura_os_logo.jpg" alt="Aura OS Emblem" width="110" />
</p>

<h3 align="center">
  <strong>Real-Time Voice • Deep Biometrics • Active-Defense Security • Desktop + Android Autonomy</strong>
</h3>

<p align="center">
  <a href="https://github.com/ayush-viradiya/AuraOS"><img src="https://img.shields.io/badge/Python-3.11%2B-00F0FF?style=for-the-badge&logo=python&logoColor=02060B" alt="Python 3.11+"/></a>
  <img src="https://img.shields.io/badge/OS-Windows%20%7C%20macOS%20%7C%20Linux-062033?style=for-the-badge&logo=windows&logoColor=00F0FF" alt="Cross Platform"/>
  <img src="https://img.shields.io/badge/AI-Gemini%20Live%20%2B%20Ollama%20%2B%20Groq-00C896?style=for-the-badge&logo=googlegemini&logoColor=white" alt="AI Engines"/>
  <img src="https://img.shields.io/badge/Vision-YuNet%20%2B%20SFace%20v4-0EA5E9?style=for-the-badge&logo=opencv&logoColor=white" alt="OpenCV Biometrics"/>
  <img src="https://img.shields.io/badge/Tests-510%20Passing-00FF9D?style=for-the-badge&logo=pytest&logoColor=02060B" alt="510 Tests Passing"/>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-CC%20BY--NC%204.0-7C3AED?style=for-the-badge" alt="License"/></a>
</p>

<p align="center">
  <strong>Built, Customized & Maintained by <a href="https://github.com/ayush-viradiya">Ayush Viradiya</a></strong><br/>
  <a href="#-quick-start">Quick Start</a> •
  <a href="#-flagship-capabilities">Capabilities</a> •
  <a href="#-system-architecture">Architecture</a> •
  <a href="#-command-cheat-sheet">Commands</a> •
  <a href="#-security--privacy">Security</a>
</p>

<p align="center">
  <img src="assets/auraos_divider.svg" alt="divider" width="100%" />
</p>

## 🌌 Why Aura OS Feels Different

Most assistants live inside a browser tab and only reply in text.  
**Aura OS** lives directly on your machine inside a holographic **PyQt6 HUD** — it **sees your screen, recognizes faces & voices, defends your laptop while you step away, speaks with real human expression, and controls both your PC and Android phone from anywhere.**

<table>
  <tr>
    <td width="25%" align="center">
      <h3>🎙️ Human Voice</h3>
      <p>10 expressive Gemini Live HD voices, 8-emotion prosody, hot-reload switching & broadcast DSP mastering.</p>
    </td>
    <td width="25%" align="center">
      <h3>🧠 v4 Face Memory</h3>
      <p>4-view Gamma TTA, sub-centroids, lookalike guard, unknown-visitor clustering & one-command promotion.</p>
    </td>
    <td width="25%" align="center">
      <h3>🛡️ Active Face Lock</h3>
      <p>Challenge liveness, USB/power tamper alerts, duress PIN, hash-chained logs & panic lockdown.</p>
    </td>
    <td width="25%" align="center">
      <h3>⚡ Smart Autonomy</h3>
      <p>WhatsApp AI, Telegram deck, 60 FPS Android control, Privacy Auto-Hide & self-healing Watchdog.</p>
    </td>
  </tr>
</table>

<p align="center">
  <img src="assets/auraos_divider.svg" alt="divider" width="100%" />
</p>

## 🧭 System Architecture

```mermaid
flowchart TB
    subgraph Inputs ["🎯 Multimodal Inputs"]
        V["🎙️ Live Mic + Speaker Gate"]
        C["📷 Shared CameraHub (YuNet + SFace)"]
        T["📱 Telegram Mission Control"]
        W["💬 WhatsApp Desktop"]
    end

    subgraph Core ["⚡ Aura OS Intelligence Core"]
        F["⚡ Fast-Path Router (<10ms)"]
        M["🧠 Hybrid AI Router\n(Gemini Live + Ollama + Groq)"]
        B["🔐 Biometric & Security Engine\n(Face Lock + Voice ID + Privacy Guard)"]
        WD["🩺 Self-Healing Watchdog\n+ Power Sense"]
    end

    subgraph Outputs ["🖥️ Real-World Control"]
        HUD["Holographic PyQt6 HUD\n+ Aura Pointer"]
        PC["Windows/OS Actions\nApps • Files • Audio • Browser"]
        PH["Android Control (ADB)\n+ 60 FPS scrcpy Mirror"]
        RPT["PDF Reports • Rewind DB\n• Security Audit Chain"]
    end

    Inputs --> F
    F --> Outputs
    F --> M
    M --> B
    B --> Outputs
    M --> PC
    M --> PH
    M --> RPT
    WD -. monitors & recovers .-> Core
    Core --> HUD
```

<p align="center">
  <img src="assets/auraos_divider.svg" alt="divider" width="100%" />
</p>

## 🚀 Flagship Capabilities

<details open>
  <summary><b>🧠 1. v4 Deep Face Recognition & Multi-Person Memory</b> — <code>core/face_memory.py</code> • <code>plugins/face_memory.py</code></summary>
  <br/>
  <ul>
    <li><b>Conditional 4-View Adaptive Gamma TTA:</b> fuses original, horizontally flipped, LAB-CLAHE, and automatic gamma-corrected views for rock-solid dim/backlit accuracy.</li>
    <li><b>MAD Outlier Pruning & Diverse Exemplars:</b> removes noisy frames and builds clean, pose-diverse biometric templates (up to <b>3 cosine k-means++ sub-centroids</b> per person).</li>
    <li><b>6-Signal Anti-Confusion Matching:</b> global centroid + sub-centroid + pose centroid + top-3 sample consensus + L2 distance + 5-landmark facial geometry sanity + <b>Hard-Negative Lookalike Margin Guard</b>.</li>
    <li><b>Unknown-Visitor Memory & Promotion:</b> clusters recurring strangers as <code>Visitor #1, #2...</code> and promotes them into named profiles in one command (<code>promote_visitor</code>).</li>
    <li><b>Smart Diagnostics:</b> pairwise face <code>compare</code>, biometric security <code>audit</code> (0–100 health), profile <code>drift</code> detection, time-aware greetings, and optional Gemini Vision <code>analyze</code>.</li>
  </ul>
</details>

<details open>
  <summary><b>🛡️ 2. Hardened Active-Defense Face Lock</b> — <code>plugins/face_lock.py</code> • <code>core/inputlock.py</code></summary>
  <br/>
  <ul>
    <li><b>Active Challenge Liveness:</b> random head-turn challenge (<code>left</code>/<code>right</code>/<code>up</code>/<code>down</code>) in High-Alert/night modes to defeat live video replay attacks.</li>
    <li><b>Multi-Layer Lock Defenses:</b> bystander/shoulder-surfing guard, camera-tamper detection (covered/blinded), USB & charger unplug alerts, repeat-intruder fingerprinting, and exponential anti-brute-force cooldown.</li>
    <li><b>Dynamic Threat Escalation:</b> live threat score (<code>0–100</code>, <code>LOW</code> → <code>CRITICAL</code>) automatically tightens verification to 4 frames + boosted cosine floor.</li>
    <li><b>Emergency & Night Controls:</b> walk-away auto-lock (<code>arm_away</code>), scheduled night strict hours, one-command <code>lockdown</code>, silent <b>duress PIN</b> (unlocks cleanly while firing silent snapshot + Telegram alert), and optional secondary <b>passphrase 2FA</b>.</li>
    <li><b>Tamper-Evident Forensics:</b> SHA-256 <b>hash-chained security log</b> (<code>memory/security_events.jsonl</code>) verified by <code>security_check</code>.</li>
  </ul>
</details>

<details open>
  <summary><b>🎙️ 3. Human Voice Realism & Speaker Voice Biometrics</b> — <code>core/voice_realism.py</code> • <code>core/voice_id.py</code> • <code>core/live_speaker_gate.py</code></summary>
  <br/>
  <ul>
    <li><b>10 Expressive Gemini Live HD Voices:</b> default <code>Orus</code>, plus <code>Algieba</code>, <code>Enceladus</code>, <code>Achird</code>, <code>Charon</code>, <code>Puck</code>, <code>Fenrir</code>, <code>Aoede</code>, <code>Kore</code>, and <code>Sulafat</code> — with <b>instant live hot-reload</b> wired directly into <code>main.py</code>.</li>
    <li><b>8-Emotion Prosody & Audio Mastering:</b> natural speech humanizer (paths, abbreviations, units, pauses) + pure-NumPy mastering chain (DC removal, 75 Hz high-pass, analog soft warmth, micro fade-in/out, peak normalization).</li>
    <li><b>55-D Speaker Voiceprints:</b> MFCC + delta-MFCC + F0 pitch + spectral shape + formant ratios to distinguish Owner vs roommate/friend/stranger.</li>
    <li><b>Owner-Priority Arbitration & Live Speaker Gate:</b> Owner always wins priority when multiple people speak; sensitive actions stay restricted to the verified Owner; fuses into dual Face + Voice ownership trust scores (<code>VERIFIED_OWNER_DUAL</code>).</li>
  </ul>
</details>

<details>
  <summary><b>⚡ 4. Unified Smart Desk, Privacy Auto-Hide & Self-Healing Hub</b> — <code>plugins/smart_desk.py</code></summary>
  <br/>
  <ul>
    <li><b>Privacy Guard (<code>core/privacy_guard.py</code>):</b> automatically minimizes sensitive windows (WhatsApp, Gmail, bank, vault, <code>.env</code>, Telegram) when a non-owner appears and restores only those exact windows for the Owner.</li>
    <li><b>Behavior Anomaly Monitor (<code>core/behavior_guard.py</code>):</b> privacy-respecting (no keylogging) window-switch burst & admin-tool anomaly scorer (<code>0–100</code>).</li>
    <li><b>Self-Healing Watchdog (<code>core/watchdog.py</code>):</b> probes subsystems and auto-recovers faults with cooldown backoff.</li>
    <li><b>Shared Infrastructure:</b> reference-counted <code>camera_hub.py</code>, battery-aware <code>power_sense.py</code>, contextual <code>return_briefing.py</code>, cross-device <code>security_sync.py</code>, and zero-LLM <code>fast_commands.py</code>.</li>
  </ul>
</details>

<details>
  <summary><b>📱 5. Telegram Mission Control & WhatsApp AI Assistant</b></summary>
  <br/>
  <ul>
    <li><b>Telegram Deck:</b> <code>/deck</code>, <code>/remote</code>, <code>/watch</code>, <code>/apps</code>, <code>/top</code>, <code>/grab</code>, <code>/clip</code>, <code>/panic</code>, plus direct security commands: <code>/lockdown</code>, <code>/threat</code>, <code>/intruders</code>, <code>/sec_check</code>, <code>/away_lock</code>, and <code>/fast</code>.</li>
    <li><b>WhatsApp Desktop AI (<code>plugins/whatsapp.py</code>):</b> reliable 1-on-1 messaging, smart away auto-reply with memory, group-chat protection, welcome-back briefing, and urgent Telegram escalation.</li>
  </ul>
</details>

<details>
  <summary><b>🖱️ 6. Aura Pointer, Screen Co-Pilot, Workspace Director & Android Control</b></summary>
  <br/>
  <ul>
    <li><b>Skydive-Style Aura Pointer (<code>gui/aura_cursor.py</code>):</b> click-through, capture-excluded cyan cursor with cubic-Bezier glide paths, trail ripples, and live label pill (<code>Esc</code> aborts).</li>
    <li><b>Autonomous Computer Use (<code>plugins/screen_agent.py</code>):</b> closed-loop observe → plan → act → verify desktop operator.</li>
    <li><b>Workspace Director & Macros:</b> voice-to-live-app builder, one-word workspace modes, and variable-aware semantic macros.</li>
    <li><b>Audio Copilot & Rewind:</b> WASAPI loopback listener (works with Bluetooth), lecture note extractor, and local SQLite activity timeline.</li>
    <li><b>Android Mobile Control & 60 FPS Mirror:</b> zero-root ADB UI-XML verified actions, hardware-accelerated <code>scrcpy</code> mirroring, notification watcher, and <code>beam_screen</code>.</li>
    <li><b>Mission Control & Luxury PDFs:</b> disk-persisted multi-step orchestration with styled A4 PDF report rendering.</li>
  </ul>
</details>

<p align="center">
  <img src="assets/auraos_divider.svg" alt="divider" width="100%" />
</p>

## ⚡ Command Cheat-Sheet

| Say / Send | Action | Latency |
| :--- | :--- | :--- |
| `"Deeply enroll my face as owner"` | 20 multi-view adaptive Gamma TTA face scan | Background |
| `"Enroll my voice as owner"` | 6-clip 55-D speaker voiceprint enrollment | Background |
| `"Lock karo"` / `/fast lock` | Hardened active-defense Face Lock | `<10ms` local |
| `"Panic lockdown"` / `/lockdown` | `CRITICAL 100/100` lock + snapshot + alert | `<10ms` local |
| `"Run security check"` / `/sec_check` | Unified score + hash-chain log verification | `<10ms` local |
| `"Who is here?"` / `"Kaun bol raha hai?"` | Face scan / Speaker voice identification | Fast local |
| `"Ownership status"` | Fused Face + Voice trust verdict | `<10ms` local |
| `"Switch voice to Algieba"` | Live Gemini voice hot-reload | Instant |
| `"System health"` / `"Privacy hide"` | Unified Health Card / auto-minimize sensitive apps | `<10ms` local |

<p align="center">
  <img src="assets/auraos_divider.svg" alt="divider" width="100%" />
</p>

## 🛠️ Quick Start

### 1. Clone & Create Virtual Environment
```powershell
git clone https://github.com/ayush-viradiya/AuraOS.git
cd AuraOS
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install pyaudiowpatch   # Optional: WASAPI loopback audio for Bluetooth
```

### 2. Optional Local Backup AI (Ollama)
```powershell
ollama pull qwen2.5:3b
```

### 3. Launch Aura OS
```powershell
python main.py
```
1. Paste your **Gemini API Key** from [aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey) on the first-time setup screen.
2. *(Optional)* Add **Ollama** or **Groq** under **⚙ PROVIDERS → Sidecar** for automatic quota failover.
3. *(Optional)* Add your **Telegram Bot Token & User ID** under **⚙ PLUGIN SETTINGS → Telegram Remote**.
4. *(Optional)* Set your **Unlock PIN** in Settings before enabling Face Lock / walk-away auto-lock.

### 4. Verify Health
```powershell
python -m pytest -q
```

<p align="center">
  <img src="assets/auraos_divider.svg" alt="divider" width="100%" />
</p>

## 📁 Project Map

| Path | Responsibility |
| :--- | :--- |
| `main.py` | Live voice session, audio-synced captions, hot-reload hooks & orchestrator |
| `core/` | Biometrics (`face_memory`, `voice_id`), voice mastering (`voice_realism`), security (`inputlock`, `privacy_guard`, `behavior_guard`, `watchdog`), hubs (`camera_hub`, `power_sense`, `fast_commands`, `security_sync`, `telegram`) |
| `plugins/` | Modular extensions (`face_lock`, `face_memory`, `voice_id`, `voice_control`, `smart_desk`, `sentry_mode`, `whatsapp`, `android_control`, `screen_agent`, `system_audio_copilot`, `laptop_rewind`, etc.) |
| `actions/` | Native OS powers (apps, browser, files, settings, search, YouTube, weather) |
| `agents/` | Specialized background agent profiles (`analyst`, `general`, `researcher`) |
| `gui/` | Holographic PyQt6 HUD, gauges, lock screen, Aura pointer & theme engine |
| `assets/` | Custom Aura OS logo & animated SVG HUD graphics |
| `tests/` | Automated `pytest` suite (**510 passing**) |

<p align="center">
  <img src="assets/auraos_divider.svg" alt="divider" width="100%" />
</p>

## 🔒 Security & Privacy

- **Local-First Biometrics:** All face embeddings, voiceprints, intruder snapshots, and activity timelines stay strictly on your machine.
- **Zero Secret Leaks:** `.gitignore` protects `config/api_keys.json`, `config/mcp_servers.json`, `config/certs/`, `memory/*.json`, `memory/*.sqlite3*`, `uploads/`, and `reports/`.
- **Human-in-the-Loop Safety:** Irreversible actions require explicit confirmation; file/setting changes support *"undo that"*.
- **Tamper-Evident Logs:** Security events are SHA-256 hash-chained (`memory/security_events.jsonl`).

<p align="center">
  <img src="assets/auraos_divider.svg" alt="divider" width="100%" />
</p>

## 👤 Ownership & License

<p align="center">
  <strong>Aura OS</strong> is built, customized, and maintained by <strong>Ayush Viradiya</strong> (<a href="https://github.com/ayush-viradiya">@ayush-viradiya</a>).<br/>
  Licensed under <strong>CC BY-NC 4.0</strong> — see <a href="LICENSE">LICENSE</a> for full terms and attribution notice.
</p>
