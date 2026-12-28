# AuraOS and OpenUltron | Project reference

**Scope** · Local Windows checkouts, 26 December 2026. This is a static engineering review. It describes available implementation paths and their prerequisites. No voice assistant, account, phone, camera, remote service or automation was activated. No application test suite or performance benchmark was run.

**Bottom line** · AuraOS has the more integrated Windows voice experience for a person who wants to interrupt a task, correct it, see its progress and recover the work. OpenUltron has the broader platform for building different assistants and a substantially more independent Android client. Both can operate a desktop. The model, enabled tools, permissions and feedback from the target application determine how well either completes a particular request. There is no measured winner for accuracy, speed or resource use.

[Search the code](Explorer.html) · [Tool and skill directory](Catalog.md) · [Folder map](Folders.md) · [Dependency inventory](Requirements.md) · [Session handoff](CONTEXT.md) · [Supplementary findings and corrections](Review.md)

## 1. What was compared

| Measure | AuraOS | OpenUltron |
|---|---:|---:|
| Git base | c32e3370e60f47e2db7ceecd48414e91824a6373 | f7d3dc40a9453f95abf4affc849601ed48f19f85 |
| Files indexed | 336 | 2,446 |
| Python files / physical lines including tests, comments and blanks | 300 / 107,875 | 1,525 / 358,447 |
| Python functions and methods including nested definitions | 4,460 | 17,030 |
| Python classes | 281 | 3,034 |
| All indexed declarations including non-Python symbols | 4,912 | 25,820 |
| Python lines under tests/ | 8,402 | 157,061 |
| test_ functions and methods under tests/ | 408 | 8,625 |
| Project license as recorded locally | CC BY-NC 4.0, adaptation credited to FatihMakes | Apache 2.0, NOTICE credits Nitish and OpenJarvis |

AuraOS has 224 tracked files including 45 modified files, plus 112 selected untracked files. **24 of the 59 plugin declarations are in new files.** A comparison based on HEAD alone would miss much of the current assistant. OpenUltron was clean at indexing. Its origin matches [the supplied repository](https://github.com/codeWithNitish01/OpenUltron.git). This review makes no claim about a newer upstream revision. OpenUltron has 196,050 Python lines in src/ and a substantial evaluation and test tree. Its repository size overstates the difference in everyday desktop capabilities.

### Counting tools fairly

| Layer | Evidence | Interpretation |
|---|---|---|
| AuraOS session | main.py lines 386, 755–790, 2160–2231 | 9 inline + 22 action + 59 plugin declarations = 90 unique names before runtime gates. |
| OpenUltron assistant | src/ultron/server/ultron_brain.py lines 690–753 | 38 declarations across the brain and five modules, 7 Windows desktop declarations and 4 in a separately gated security module. Maximum 49 by source count. The catalog details the first 45. |
| OpenUltron framework | src/ultron/tools, scheduler and core/registry.py | 65 distinct literal ToolRegistry registrations. Separate dispatch from the desktop assistant, with overlapping tasks. |
| OpenUltron extensions | src/ultron/skills/data, agents, channels, connectors | 20 skill manifests, 24 agent decorators including a repeated name, 30 channel and 27 connector decorators. These are source entries, not connected accounts. |

One AuraOS tool such as browser_control can implement many operations. OpenUltron splits browser operations into six desktop declarations. A number alone does not measure capability. Likewise a manifest may require tools absent from a particular runtime. MCP can expand either system beyond this snapshot.

## 2. How a spoken request travels

### AuraOS

1. **Startup and ownership.** main.py contains JarvisLive and the startup runner. ui.py creates the single Qt application. The main thread owns gui/window.py. An asyncio loop on another thread handles voice and delegates blocking action and plugin work to workers. JarvisUI emits signals for UI changes. This is the boundary to preserve when changing the app.
2. **Discovery.** Inline operations own session state, vision, memory, monitoring and undo. core/action_loader.py reserves those names. core/plugin_loader.py also reserves action names, exposes settings and supports orchestration through the UI facade. Four action modules without a TOOL dictionary supply helpers, including system monitoring and screen processing. A Python file count would overstate callable tools.
3. **Listening and correction.** core/live_session.py groups partial input in Turn and BargeBuffer, handles local prefixes, previews, launch choices and cancellation. core/live_operator.py detects early starts, unfinished commands and amendments. core/live_draft.py manages draft changes. The distinction matters for “open … actually use another app” or editing a list while dictating. Check the Live Operator settings in main.py around 3847 before assuming early execution is active.
4. **Model paths.** main.py around 3838–3901 chooses the live session or PipelineEngine. Gemini Live gets the combined declarations. The configurable pipeline can withhold vision tools or all tools based on declared capabilities. providers/engine_pipeline.py ranks with core/tool_router.py and passes max_tools=None, so ranking alone does not establish a small fixed shortlist. providers/ contains Whisper input, OpenAI-compatible inference, and ElevenLabs, Piper and system speech options. core/gemini.py supplies deadlines, provider selection, fallback and JSON parsing for model calls made by features.
5. **Execution.** _run_tool_batches at main.py:2946 serializes foreground batches for each connection. _execute_tool at 2324 handles inline state and worker dispatch. core/outcome.py, session_progress.py, tool_router.py and plugins/aura_diagnostics.py support outcome reporting and timings. A queued action, a completed action and a verified external effect are distinct states.
6. **Feedback.** Audio playback, echo handling, interruption, visemes and presentation span main.py, core/echo.py, viseme.py, voice_realism.py and the GUI. A spoken reply can accompany a review, file, checklist, quiz, video or highlight. That separation lets a long result stay on screen.

### OpenUltron

1. **Startup.** Start Ultron.cmd checks the local virtual environment and calls ultron.launcher. launcher.py handles setup and launch checks. ultron_desktop.py manages services, tray, microphone, floating widget and HUD. ensure_services, open_hud, Widget and UltronApp are the main entry points. The package name in pyproject.toml is OpenJarvis and the CLI is ultron.
2. **Voice.** Ears, Brain and Mouth in ultron_desktop.py divide capture, request and playback. Brain.ask sends a system prompt, example exchange and the last 12 history entries to /v1/ultron/reply/stream. It streams speech in pieces, checks the playback generation for interruption and handles connection failure. voice_id.py provides optional speaker matching. ultron_voice.py covers synthesis and audio processing.
3. **Assistant decisions.** server/ultron_brain.py implements reply_stream, reply_events and reply. The Telegram UltronAgent calls reply. The desktop stream evaluates Pilot eligibility, fetches remembered facts and handles tool use. _tools filters user-disabled entries and can hide the dedicated browser. _run_tool checks switches and processes results for logging and redaction. _run_tool_raw applies owner checks and feature gates. A visible tool can still decline an operation.
4. **Pilot.** When active on a supported desktop and the request is actionable, reply_events delegates to server/pilot_mode.py. A question can stay with the conversational path. Pilot reads numbered controls, parses streamed command lines, dispatches actions through the brain and updates state. Its stop watcher responds to manual intervention. The real distinction from AuraOS early launch is which stream drives work. AuraOS can react to incoming speech fragments. Pilot can act on completed lines of outgoing model text.
5. **Framework.** The SDK, CLI, server routes, engine registry, agent manager, workflow engine and tool executor support other applications. agents/ultron.py is a channel adapter. The larger platform also has simple, native ReAct, deep research, hybrid routing, orchestration and coding agents. Selecting an agent or loading a registry is a separate operation from opening the tray assistant.

## 3. Capability comparison

| User goal | AuraOS implementation | OpenUltron implementation | Practical distinction |
|---|---|---|---|
| Operate Windows | open_app, installed_apps, window_control, computer_control, computer_settings, inspect_desktop, aura_pointer | pc_control, desktop_control, screen_text, pilot_cursor, pilot_pill | AuraOS has dedicated launch and settings paths. Pilot emphasizes a continuing loop with current control labels. |
| Use a browser | browser_control, chrome_bridge, browser_dom, two extension directories, shadow_browser | server/browser_control.py, separate Edge profile and a single Playwright worker, plus generic browser tools | Existing session continuity favors the Chrome bridge. A separate profile isolates browser state and requires its own sign-in. |
| Work with documents | file_controller, file_processor, doc_formatter, live_draft, media_alchemist, video_player, youtube_video | assistant_tools file operations, upload_router, PDF, audio, image, file tools and skills | AuraOS puts more document work directly in the desktop action layer. Verify the selected OpenUltron agent has the required framework tools. |
| Stay on track | session_status, reminders, focus_timer, quick_timer, routines, tasks, missions | reminders, morning brief, scheduler, operators, recipes and workflows | AuraOS exposes several different task lifecycles. OpenUltron adds reusable backend orchestration. |
| Learn and review | study_coach, ai_professor, HUD quiz, review panel, knowledge_vault | knowledge connectors, retrieval, research agents, packaged study-adjacent document skills | AuraOS has a direct user answer and grading loop in its GUI. |
| Communicate | Gmail, Calendar, Telegram remote and beam, WhatsApp, send_message, phone dashboard | Gmail draft flow, calendar, Telegram, channel adapters, connector ingestion | A channel is a conversation transport. A connector imports data. Availability differs by account and configuration. |
| Observe the workspace | screen_vision, screen_copilot, screen_agent, laptop_rewind, smart_clipboard, workspace_map, workspace_director | assistant_tools, vision_mode, app_tracker, screen_text, desktop_elements | AuraOS has more named personal context features. OpenUltron couples inspection to Pilot and app usage reporting. |
| Sense surroundings | face_lock, face_memory, gesture_control, posture_guard, pushup_counter, sentry_mode, smart_desk | voice identity, owner lock, camera or screen vision, Sentinel appearance | The similar names are misleading. AuraOS Sentry monitors a camera. OpenUltron Sentinel changes the orb into a hologram. |
| Diagnose and maintain | pc_doctor, network_guard, self_healer, watchdog, power_modes, diagnostics, eval_lab | dashboard, analytics, telemetry, traces, logs, evals, bench and model cost reporting | The former concentrates on this PC and assistant. The latter also instruments agents and model experiments. |
| Create or modify software | dev_agent, code_helper, git_workspace, ui_cloner, skill_lab | experimental self_dev, apply_patch, Git tools, coding agents, sandbox integrations | OpenUltron separates experimental code edits into a worktree. AuraOS distinguishes full development jobs from plugin proposals. |
| Extend other services | mcp_bridge, core/mcp_client.py, task tools, dashboard, cloud link | mcp, a2a, SDK, channels, connectors, server and deployment files | OpenUltron has the broader integration framework. Whether an endpoint is usable depends on configuration. |

### A browser click is a useful comparison

In AuraOS, actions/browser_control.py around 1174–1234 calls match_controls, resolves the target again, checks stale bounds, maps page coordinates to the desktop and compares before/after state. That path can explain why a target moved. A page change alone may still be unrelated to the user's intended outcome. The manifests and service workers in integrations/chrome_bridge and chrome_bridge_ext were byte-identical at review time. Only the former contains the native host and setup code. Keep a single source of truth for future edits.

In OpenUltron, server/browser_control.py owns a separate browser worker. server/desktop_control.py handles native Windows controls through UI Automation. Both include confirmation handling for selected actions. Pilot can use desktop controls even when the dedicated browser is absent from the current tool list. A reliable comparison should measure whether the intended page or control reached its final state, how often the assistant asks for clarification and what happens when the user interrupts.

## 4. Work, memory and skills

**AuraOS has several distinct ways to do work.** Use core/tasks/engine.py for long research or drafting. TaskEngine includes recovery, scheduling, cancel, steer, dispatch, accounting and report creation. Its constructor defaults to two concurrent jobs. agents/general.md, researcher.md and analyst.md define the bundled profiles. core/tasks/research.py includes quote support and citation repair. core/tasks/store.py handles persistence. core/routines/ handles triggers and repeated behavior.

For a bounded plan, core/mission_control.py provides start, pause, edit pending steps, abort, resume, recovery review and HUD updates. core/mission_plan.py sets a 32-step limit, up to three workers and a 1–900 second budget with a 120-second default. Its topic helper accepts one to eight topics. ready and step_input resolve dependencies. verify_outputs checks saved file digests for completed write_file and to_pdf steps. External effects retain receipts. This distinction matters on resume because repeating a message or submission could duplicate it.

plugins/teach_demo.py saves parameterized recipes and invokes missions. macro_recorder handles recorded interactions. skill_lab drafts Python proposals, checks syntax and contract, offers review, approval and rollback. A promoted plugin is executable application code. plugins/multi_agent.py assigns planner, executor and critic roles. These are different extension models even though a user may call all of them skills.

**OpenUltron separates reusable instructions from execution infrastructure.** skills/loader.py and parser.py read manifests. security.py and executor.py handle capability checks, templates, ordered tool calls, outputs and nested skills. For example, topic-research.toml performs memory_search → web_search → think → memory_store. The catalog shows the ordered sequence for all 20 bundled manifests. They cover file housekeeping, code, research, meetings, documents and communication. The 16 TOML files under recipes/ include assistant and benchmark configurations. They are a different layer.

workflow/engine.py executes dependency graphs with parallel stages, conditions and guarded loops. Its constructor defaults to four workers and 300 seconds per node. These limits are not directly comparable with a whole AuraOS mission budget. scheduler/, operators/, sessions/ and daemon/ support longer-running work. learning/, mining/, evals/, bench/, traces/ and telemetry/ support experimentation. Their presence does not establish automatic learning in the tray app.

**Memory.** AuraOS separates memory/memory_manager.py, chat_history.py, local SQLite FTS5 indexing in core/hybrid_memory.py, project associations and conflicts in project_memory.py and memory_conflicts.py, and return briefings. The index can incorporate saved facts, chat, reports and optional rewind data. This is strong support for local text retrieval. The word “hybrid” alone does not demonstrate vector similarity. The report is stored outside reports/ to avoid automatically adding this comparison to that source.

OpenUltron's desktop assistant draws on explicit facts in server/assistant_tools.py and the conversation history. Its general memory service, extraction and storage code offer an additional framework path. Eight source registrations cover knowledge, BM25, ColBERT, dense, FAISS, hybrid, knowledge graph and SQLite. Optional packages and backend selection determine availability. A desktop remember request does not prove that a vector index was consulted.

## 5. Interfaces, phone and device ownership

**AuraOS GUI** · gui/window.py builds the header, left and right panels, quick and control drawers, input row, content panel and footer. Lines 2092–2494 implement content, code jobs, reviews and quizzes. Later slots handle highlights, alerts and confirmation. gui/hud.py, reactor.py, widgets.py, overlays.py, providers_panel.py, lock_screen.py, image_studio.py, aura_cursor.py and phone_mirror.py specialize the presentation. gui/theme.py and style.py are the palette and font authorities. A quiz can remain open while the originating tool returns. A new panel should follow the existing signal and slot pattern.

**OpenUltron GUI** · The tray and floating widget are Python surfaces. The HUD is a separate web surface opened by open_hud. frontend/src/App.tsx routes chat, dashboard, settings, setup, data sources, agents and logs inside a layout and mounts /ultron separately. UltronPage.tsx is 3,015 lines. frontend/public/sentinel provides the alternative visual. The separation supports a management console and different clients, with additional service and frontend startup dependencies.

**Phone** · AuraOS has three relevant directions. dashboard/server.py and its HTML deliver a remote interface. core/android_bridge.py inspects Android screen state and UI XML via ADB. gui/phone_mirror.py and plugins/android_control.py expose desktop-driven interaction. device_portal and Telegram add continuity paths. ADB availability and device authorization matter. core/cloud.py also contains pairing, certificate and remote wake support.

OpenUltron includes an Android project with Tauri, Rust and Kotlin. Under android/src-tauri/gen/android/app/src/main/java/com/ultron/phone, BrainPlugin supports cloud requests and local Gemma via LiteRT-LM, VoicePlugin handles speech, PilotService and PilotRules support device interaction, and CommandPlugin, Lessons and UpdatePlugin cover commands, learned procedures and updates. phone_link.py separately handles paired access to the PC. The local model needs its files and adequate device resources. This is the strongest architectural difference if the goal is an assistant that can operate with the PC offline.

## 6. Requirements, engineering risks and verification

| Area | AuraOS | OpenUltron |
|---|---|---|
| Runtime | README specifies Python 3.11. requirements.txt has 44 active entries including Windows markers. | pyproject.toml declares Python >=3.11 and <3.14, 22 base entries and 57 optional dependency groups. |
| Desktop stack | PyQt6, sounddevice, NumPy, google-genai, HTTP clients, OpenCV, MSS, Windows automation and audio integrations | Windows launcher names desktop, voice, ultron-desktop and browser extras. Some paths need model files, speech engines or a separate router. |
| Web and native | FastAPI, Uvicorn, static dashboard, Playwright, Chrome extension and native host | React 19, Vite 8, TypeScript 7, Node >=22.22, npm 11.19.0 in frontend/package.json. 17 Rust crate directories, plus Android. |
| Phone | Dashboard or ADB depending on the direction of control | Android Gradle minSdk 24, compileSdk and targetSdk 37 at this revision. |
| Models and accounts | Whisper preview is optional. Speaker inference imports onnxruntime in an isolated process. Gmail uses authenticated IMAP and SMTP. Calendar supports local events without account setup. | Cloud keys, local Ollama or other provider choices, voice and browser extras. _rust_bridge.py distinguishes optional fallbacks from paths that require a built module. |

### Findings to act on first

1. **Preserve the working tree.** A clone of current AuraOS HEAD would lose Live Operator, the new mission modules, many tests, speaker assets and other work. Review source and model notices separately from private runtime data before publishing anything. No files were staged by this review.
2. **Check capability readiness at startup.** core/speaker_worker.py imports onnxruntime, absent from the 44 direct entries. faster-whisper is optional and can bring runtime dependencies. requirements.txt alone does not establish speaker readiness. Report actual model, worker and device status separately. OpenUltron voice_id.py explicitly allows input without a model or enrollment. AuraOS live_speaker_gate.py describes filtering as distinct from authentication.
3. **Track the actual execution path.** Record engine, offered tools, chosen tool, confirmation, completion and evidence of the desired effect. OpenUltron's separate desktop and framework catalogs illustrate why a single global “enabled tools” count can mislead. AuraOS already has diagnostics and outcome reporting to build on.
4. **Preserve recoverability.** Keep AuraOS's file fingerprints and pending-step edits. Consider adding explicit input types, required tools and version fields to teach_demo recipes, using OpenUltron manifests as a design reference. Avoid creating a second mission executor.
5. **Isolate software changes.** AuraOS dev_agent contains planning, rejection checks, interface review, testing and repair. OpenUltron server/self_dev.py describes an opt-in worktree and branch with checks before review. Worktree isolation would be especially useful for a personal assistant with many uncommitted edits.
6. **Split by responsibility when changing large files.** AuraOS main.py has 4,344 lines and gui/window.py 3,556. OpenUltron ultron_brain.py has 3,508. Refactor only behind tests that preserve startup, interruption, confirmation and final result behavior. Keeping Qt ownership intact is essential.

### What would establish real-world power

| Scenario | Observable result | Relevant test areas |
|---|---|---|
| Correct a launch mid-utterance | Correct final app, duplicate launches, time to stop | AuraOS test_live_launch, test_live_session, test_pipeline_steering. OpenUltron desktop and Pilot tests. |
| Select a moving browser control | Target identity and final page state after layout changes | AuraOS test_browser_dom and Chrome bridge tests. OpenUltron browser and desktop control tests. |
| Resume a report after changing its file | Detect stale output, preserve edits, avoid duplicate side effects | AuraOS mission and project preflight tests. OpenUltron workflow and skill tests. |
| Recall a revised project fact | Correct latest fact, source and visible uncertainty | AuraOS contextual memory and project memory tests. OpenUltron memory and storage tests. |
| Lose connectivity mid-turn | Clear failure, surviving local functions and recovery time | Provider, voice, server and phone tests. |
| Compare speed on matched hardware | Median and p95 first audio, completed action latency, CPU, RAM, idle power and verified success rate | Same prompts, accounts, models where possible, warm and cold runs reported separately. |

## 7. Evidence and limits

The explorer contains a file hash, size, status and available source metadata for each included file. Python was parsed with ast without importing either application. Function records include qualified name, line range, parameter names, docstring excerpt where present and syntactic call references. These do not resolve dynamic dispatch or prove reachability. JavaScript and TypeScript were parsed with Babel including inline scripts. The Sentinel import map is JSON. Minified vendor JS was inventoried only. Native and shell symbol extraction uses declaration patterns, so multiline names, macros, anonymous constructs and some methods can be missed. Rust and Kotlin markers in parentheses indicate declaration type. One evaluation TOML template contains placeholders and could not be parsed as ordinary TOML.

All tracked files and selected new AuraOS project files were inventoried. Generated environments, dependency installations, private captures, personal reports, uploads, secrets and runtime data were excluded. Binary assets were inventoried by metadata and hash. The review traces major code paths and indexes definitions throughout both trees. It does not certify every branch, test pass rate, UI appearance, security property or model claim. Counts of test definitions exclude parameter expansion and are not coverage. The local source links assume the original D: paths. Recheck changed files against the snapshot before relying on line numbers.
