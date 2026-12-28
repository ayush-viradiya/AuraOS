<p align="center">
  <img src="assets/auraos_hero.svg" width="100%" alt="Aura OS · Ayush’s Unified Responsive Assistant" />
</p>

<h2 align="center">A desktop you can interrupt mid-sentence.</h2>

<p align="center">
  Speak in English, Hindi or Hinglish. Watch Aura work on your desktop.<br />
  Change the plan while it’s listening.
</p>

<p align="center">
  <a href="https://github.com/ayush-viradiya/AuraOS/actions/workflows/ci.yml"><img src="https://github.com/ayush-viradiya/AuraOS/actions/workflows/ci.yml/badge.svg" alt="AuraOS CI" /></a>
  <a href="requirements.txt"><img src="https://img.shields.io/badge/Python-3.11-22d3ee?labelColor=0d1b2a&amp;logo=python&amp;logoColor=white" alt="Python 3.11" /></a>
  <a href="gui/"><img src="https://img.shields.io/badge/Desktop-PyQt6-5eead4?labelColor=0d1b2a&amp;logo=qt&amp;logoColor=white" alt="PyQt6 desktop" /></a>
  <a href="plugins/android_control.py"><img src="https://img.shields.io/badge/Android-ADB-a3e635?labelColor=0d1b2a&amp;logo=android&amp;logoColor=white" alt="Android via ADB" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-CC_BY--NC_4.0-c4b5fd?labelColor=0d1b2a" alt="CC BY-NC 4.0" /></a>
</p>

<p align="center">
  <a href="demo/AuraOS.html"><strong>▶　GET THE INTERACTIVE DEMO</strong></a>　·　
  <a href="#quick-start">Install Aura</a>　·　
  <a href="#command-deck">Commands</a>　·　
  <a href="#inside-aura">Features</a>　·　
  <a href="#build-your-own">Build a skill</a>
</p>

<p align="center">
  <a href="demo/AuraOS.html"><img src="demo/preview.png" width="100%" alt="Aura OS demo console with a glowing reactor, activity log, virtual desktop and Android mirror" /></a>
</p>

### Try Aura in one file

Open [**AuraOS.html**](demo/AuraOS.html), click **Download raw file** in the GitHub toolbar, then open the downloaded file in your browser. No clone, Python setup or API key required.

- **Guided tour** — Watch the pointer open Chrome and find Study Coach in a virtual desktop. Then try the phone, face scanner, briefing, memory graph and quiz.
- **Console** — Try `Remember the launch is Friday`, `Open notes` or `Start a 1 minute timer`. Tap the reactor to shift its color.
- **Playground** — Browse 112 entries. **Try** opens an interactive control. **Scenario** shows a scripted example.

The [web demo](demo/) uses local commands and sample data. It never connects to your real desktop, phone, camera or accounts. Optional voice input depends on your browser and may use its online speech service.

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## One breath, three names

> “Aura, open GitHub. Call the repository ‘Orbit’… no, sorry, ‘Orbit Labs’… **mera matlab ‘Orbit Studio’**.”

Here’s what the [Live Operator](LIVE_OPERATOR.md) keeps for review as you correct yourself.

```diff
- Orbit
- Orbit Labs
+ Orbit Studio
```

Aura can start opening GitHub while you’re still speaking. A project review shows the corrected name, folder and visibility in the desktop HUD. **The review is read-only.** It won’t sign in, create a repository or upload files.

[See the correction tests ↗](tests/test_live_operator.py) · [Follow the live session ↗](core/live_session.py)

## Command deck

Start with **“Aura, system health dikhao.”** These phrases have [local shortcuts](core/fast_commands.py), so Aura can pick the right tool without asking a model to interpret them.

| Say it | What to look for |
| :--- | :--- |
| `Readiness check` | Which backends are available and where a fallback might be needed |
| `Skills dikhao` | A list of installed skill packs in the HUD |
| `Abhi kaunsi voice hai?` | The current voice selection |
| `Privacy hide` → `Privacy restore` | Sensitive windows minimize, then the same windows return |
| `Kaun bol raha hai?` | A speaker identification attempt using enrolled voices |
| `Security check` | A report from Face Lock |

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Inside Aura

<table>
  <tr>
    <td align="center" width="33%"><a href="plugins/"><strong>68</strong><br />Plugins</a></td>
    <td align="center" width="34%"><a href="actions/"><strong>22</strong><br />Action tools</a></td>
    <td align="center" width="33%"><a href="skills/"><strong>22</strong><br />Skill packs</a></td>
  </tr>
</table>

These are bundled tools and packs. Expand a section to see how they work together and what each one needs.

<details open>
<summary><b>01　◉　Voice &amp; HUD</b>　·　Correct a draft while you dictate</summary>

Ask Aura to capture a checklist, move an item to another section, then undo the last edit. The HUD keeps the draft visible while you speak. If you edit during a save, the newer revision stays open.

- **Gemini Live** handles two-way audio. The configurable pipeline lets you choose speech recognition, a language model and speech synthesis separately.
- **VisemeStream** turns speech into timed mouth shapes for the avatar. The HUD also hosts quizzes, code reviews, videos and mission checklists.

[Live Draft](core/live_draft.py) · [Voice pipeline](providers/engine_pipeline.py) · [Lip sync](core/viseme.py) · [HUD](gui/hud.py)

</details>

<details>
<summary><b>02　⌖　Desktop Pilot</b>　·　Follow the pointer from intent to action</summary>

The screen agent reads Windows controls and compares the screen before and after an action. The Aura pointer shows the target. A visible change gives the agent evidence to inspect before it continues.

- **Turbo Pilot** parses streamed commands one line at a time.
- **Chrome Bridge** connects to live tabs. Its setup includes a browser extension and a native host.
- **Workspace Director** and the macro recorder handle repeatable desktop routines.

[Screen agent](plugins/screen_agent.py) · [Pilot commands](core/pilot_dsl.py) · [Chrome setup](integrations/chrome_bridge/README.md) · [Pointer](gui/aura_cursor.py)

</details>

<details>
<summary><b>03　◇　Memory &amp; study</b>　·　Pick up yesterday’s work</summary>

Search saved facts, earlier conversations and reports through a local SQLite index. Explore relationships in the knowledge graph or revisit a study topic with flashcards scheduled by the SM-2 algorithm.

- **Laptop Rewind** keeps a bounded local activity timeline when enabled.
- **System Audio Copilot** can capture playback audio for lecture notes. Check the selected input because automatic mode can fall back to the microphone.
- **Study Coach** puts questions directly in the HUD so you can answer at your own pace.

[Recall](core/hybrid_memory.py) · [Knowledge graph](plugins/knowledge_graph.py) · [Flashcards](plugins/ai_professor.py) · [Audio Copilot](plugins/system_audio_copilot.py)

</details>

<details>
<summary><b>04　↻　Mission Control</b>　·　Pause, revise and resume</summary>

A mission can split work into dependent steps, show progress in the HUD and save checkpoints. On resume, Aura checks saved file fingerprints so you can catch missing or changed outputs.

For longer research and writing, the background task engine uses [researcher](agents/researcher.md), [analyst](agents/analyst.md) and [general](agents/general.md) profiles. You can steer a running task while the voice session continues.

[Mission engine](core/mission_control.py) · [Checkpoint rules](core/mission_plan.py) · [Background tasks](core/tasks/engine.py)

</details>

<details>
<summary><b>05　▣　Android &amp; remote control</b>　·　Reach across devices</summary>

On an authorized Android device, Aura can inspect the current UI through ADB and target controls by their labels. The mirror tries scrcpy with a 60 FPS cap and can fall back to screenshots in the HUD.

The phone dashboard connects in the other direction. Telegram Remote adds a command deck, while the WhatsApp Desktop plugin offers opt-in one-to-one auto-replies.

[Android bridge](core/android_bridge.py) · [Phone mirror](gui/phone_mirror.py) · [Dashboard](dashboard/) · [Telegram](plugins/telegram_remote.py) · [WhatsApp](plugins/whatsapp.py)

</details>

<details>
<summary><b>06　◈　Identity &amp; privacy</b>　·　Know what the sensors can tell you</summary>

Face Memory uses YuNet and SFace for local detection and matching. Face Lock adds head-turn challenges, away locking, strict hours and optional alerts. Smart Desk can hide sensitive windows and report subsystem health.

Speaker filtering helps choose which speech reaches the session. An ownership report summarizes recent observations. It does **not** authenticate a sensitive request.

[Face Lock](plugins/face_lock.py) · [Speaker gate](core/live_speaker_gate.py) · [Privacy Guard](core/privacy_guard.py) · [Security events](core/security_sync.py)

</details>

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

## Quick start

The steps below target **Windows with Python 3.11** and PowerShell. Start with the desktop and microphone. Add the camera, phone or messaging integrations when you need them.

**1　Get the source and install dependencies**

```powershell
git clone https://github.com/ayush-viradiya/AuraOS.git
cd AuraOS
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**2　Launch the HUD**

```powershell
.\.venv\Scripts\python.exe main.py
```

For Gemini Live, enter your [Gemini API key](https://aistudio.google.com/app/apikey) in the setup screen. Select your audio devices, then try **“Voice status”** and **“Readiness check.”**

<details>
<summary><b>Optional equipment &amp; integrations</b></summary>

| Add | Setup |
| :--- | :--- |
| Local model | With Ollama installed, run `ollama pull qwen2.5:3b`. Select the model in Providers. |
| Local speech preview | Follow the [Windows preview guide](LIVE_OPERATOR.md) for the optional Whisper worker. |
| Windows playback capture | Run `.\.venv\Scripts\python.exe -m pip install pyaudiowpatch` for WASAPI loopback. |
| Chrome tabs | Install the [extension and native host](integrations/chrome_bridge/README.md). |
| Android mirror | Install ADB, authorize your computer on your phone and optionally install scrcpy. |
| Telegram | Configure your bot token and user ID in the Telegram Remote plugin settings. |
| Face Lock | Set and test your unlock PIN before enabling automatic locking. |

</details>

> [!IMPORTANT]
> Keep API keys, personal memory, recordings and camera captures out of commits. Cloud models and remote integrations can send selected content off your device. Check the active provider and the destination before sharing a screen, file or message.

## Build your own

**Start with a [skill pack](skills/)** when the tools already exist. **Write a [plugin](plugins/_template.py)** when Aura needs a new ability.

The [project briefing pack](skills/project-preflight-and-brief.toml) shows how one step feeds another. A memory search produces notes, a file step writes Markdown, and the final step converts it to PDF.

```mermaid
flowchart LR
    A["Project name"] --> B["Search memory"]
    B --> C["Write Markdown"]
    C --> D["Create PDF"]
    classDef input fill:#102338,stroke:#38bdf8,color:#e0f2fe
    classDef work fill:#092d32,stroke:#2dd4bf,color:#ccfbf1
    classDef result fill:#261d42,stroke:#a78bfa,color:#ede9fe
    class A input
    class B,C work
    class D result
```

<details>
<summary><b>Developer console</b>　·　Runtime architecture, plugin contract and tests</summary>

| Layer | Entry point | Responsibility |
| :--- | :--- | :--- |
| Voice session | [main.py](main.py) | Async audio, live turns and ordered tool dispatch |
| Desktop | [ui.py](ui.py) → [window.py](gui/window.py) | One Qt application, with signals carrying updates to the main thread |
| Tools | [actions/](actions/) · [plugins/](plugins/) | Worker-thread execution and short spoken results |
| Skills | [skill_loader.py](core/skill_loader.py) → [Mission Control](core/mission_control.py) | Pack discovery, readiness checks and execution |
| Providers | [providers/](providers/) · [gemini.py](core/gemini.py) | Speech, model selection and fallback |
| Reliability | [tests/](tests/) · [CI](.github/workflows/ci.yml) | Regression suites and capability checks |

Read [AGENTS.md](AGENTS.md) before contributing. A plugin declares `PLUGIN` and exports `run(parameters, player=None, session_memory=None)`. Use the player methods for UI updates. Only the Qt main thread should touch widgets.

Run the focused Live Operator tests from the project root.

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest tests/test_live_flow.py tests/test_windows_prefix.py -q
```

</details>

<p align="center">
  <img src="assets/auraos_divider.svg" width="100%" alt="" />
</p>

<p align="center">
  <img src="assets/aura_os_logo.jpg" width="64" alt="Aura OS emblem" /><br />
  <strong>Ayush’s Unified Responsive Assistant</strong><br />
  Built and maintained by <a href="https://github.com/ayush-viradiya"><strong>Ayush Viradiya</strong></a><br />
  <sub>Originally adapted from Mark-LVII / MARK 56 by FatihMakes · <a href="LICENSE">CC BY-NC 4.0</a> · Non-commercial use only</sub>
</p>
