# Tool, skill and integration directory

Source declarations, grouped by their registration mechanism. Runtime settings, installed extras, credentials and platform decide which are usable. The four declarations in the optional security module are counted separately in the report. Empty detail means the declaration uses computed metadata or has no docstring.

## AuraOS

### PLUGIN (59)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`adaptive_assistant` | action, language, length, teaching, suggestions, topic | Use profile to view defaults. Save response language, length and teaching style with set. Use set or reset only when the user explicitly asks for a lasting preference. Use brief to reconstruct a project or study topic from local n | `plugins/adaptive_assistant.py#17`
`ai_professor` | action, deck, question, answer, source, card_id, quality, count | Adaptive AI Professor with SQLite SM-2 spaced-repetition flashcards and retention tracking. Actions: add_card, generate_deck, due, review, quiz, stats, delete_deck. | `plugins/ai_professor.py#23`
`ai_router` | action, task, private, offline | Inspect and preview Aura OS's Hybrid AI Brain routing between local (Ollama/sidecar) and cloud (Gemini/Groq) models. Shows active provider health, cooldowns, privacy-safe route recommendations, and local Ollama latency. Actions: s | `plugins/ai_router.py#17`
`android_control` | action, app, query, text, pin, level, stream, goal, key, direction, clear_first, press_enter, x, y, x1, y1, x2, y2, address, local_path, remote_path, max_steps | Control the user's connected Android phone reliably via ADB. ALWAYS checks screen awake, lock state, and foreground app before acting, and uses real UI XML element matching instead of guessing coordinates. Distinguishes 'WhatsApp' | `plugins/android_control.py#20`
`aura_diagnostics` | action | Run a live health and performance diagnostic across Aura OS: slowest/most-used tools, error counts, ADB/scrcpy/Android phone status, hybrid memory index stats, and installed software catalog count. Actions: report (default), tools | `plugins/aura_diagnostics.py#15`
`autopilot` | action, telegram_alerts, interval_seconds | Start/stop Aura's Smart Proactive Autopilot — quietly watches your laptop RAM/battery, clipboard errors/tracebacks, and connected Android phone battery, surfacing smart cooldown-gated alerts before you ask. Actions: start, stop, s | `plugins/autopilot.py#19`
`calendar` | action, title, start, notes, event_id, days | Manage calendar events and schedule: list upcoming events, add an event, delete an event, or check today's agenda. | `plugins/calendar.py#16`
`deep_cortex` | action, question, send_pdf_telegram | Multi-sense intelligence engine that fuses Laptop screen, clipboard, active window, Android phone state, Hybrid Memory, and Mission Control into one deep answer or executive brief. Actions: understand_everything, solve_screen_erro | `plugins/deep_cortex.py#23`
`device_portal` | action, url_or_text, file_path, source | Seamless Phone &lt;-> Laptop continuity portal ('Aura Shadow Sync'). Actions: bridge_status, handoff_to_phone, latest_photo, pull_latest_file, send_to_phone, ring_phone. | `plugins/device_portal.py#21`
`eval_lab` | action | Run Aura OS's safe Evaluation & Rehearsal Lab scorecard across core subsystems (plugin/action discovery, hybrid memory latency, conversation correction safety, browser DOM ambiguity guard, Android/scrcpy readiness), save snapshots | `plugins/eval_lab.py#17`
`face_lock` | action, away_seconds, pin, passphrase, enabled, start_hour, end_hour, name, clear_all, limit | Lock or unlock AuraOS using hardened, intelligent biometric Face Lock (6-signal TTA, active head-turn challenge liveness, scheduled strict night hours, USB/charger tamper alerts, duress PIN, optional passphrase 2FA, bystander guar | `plugins/face_lock.py#36`
`face_memory` | action, other_name, visitor_id, name, new_name, role, notes, samples, limit | Smart multi-person face observation, deep analysis, and memory. Deeply enroll the owner or any other person (family, friend, guest), scan and analyze all faces visible right now, watch continuously in the background, list/inspect/ | `plugins/face_memory.py#27`
`focus_timer` | action, minutes, label | Start, check, or stop a Pomodoro / deep-work focus timer and track completed sessions. | `plugins/focus_timer.py#17`
`gesture_control` | action, mode | Start, stop, switch mode ('desktop', 'air_mouse', 'window'), or check live 21-keypoint webcam hand-gesture control for your whole PC. | `plugins/gesture_control.py#41`
`git_workspace` | action, path | Inspect a Git repository's status, branches, recent commits, or diff summary. | `plugins/git_workspace.py#14`
`gmail` | action, query, to, subject, body, limit | Read, search, or send emails via Gmail / IMAP-SMTP. Sending an email always requires user confirmation on screen. | `plugins/gmail.py#19`
`holo_desk` | action, note | Open or update the Holo Desk workspace panel showing live system stats, local weather, and pinned desk notes. | `plugins/holo_desk.py#14`
`hud_xray` | action, mode, target_language, duration_ms | HUD X-Ray: scans the current screen and pins floating translucent HUD explanation/translation cards directly beside errors, code, foreign text, or unfamiliar buttons. Actions: xray, clear. | `plugins/hud_xray.py#15`
`image_studio` | operation, prompt, image_id, reference_path, image_path, width, height, seed | Use this tool only when the user explicitly asks to generate, edit, refine, vary, reference, describe, send to Telegram, save, cancel, or view generated images. It supports text-to-image, editing the selected/most recent generated | `plugins/image_studio.py#5`
`knowledge_vault` | action, title, content, tags, query | Save, search, list, or read structured Markdown notes in your personal Knowledge Vault (Second Brain). | `plugins/knowledge_vault.py#15`
`laptop_rewind` | action, query, minutes_ago | Local 'Rewind My Laptop' time-machine that remembers your recent active windows, File Explorer folders, copied text, copied files, and where you pasted them. Actions: start, stop, search, recent, status, clear. | `plugins/laptop_rewind.py#35`
`live_draft` | action, title, items, exclude, include, move, replace, section, section_items, suggest, suggestions, filename | Prepare an editable Markdown task list. create uses supplied items. Use screen only when the user asks to read tasks on their current screen. It sends one visible frame to the configured vision service. Use more only if the user e | `plugins/live_draft.py#5`
`live_operator` | repo_name, folder, visibility | Read-only project preflight. For a request to upload a project folder or create a repository, supply the final corrected repo_name, folder name and visibility. No sign-in, upload, repository creation or publishing. Never supply cr | `plugins/live_operator.py#27`
`living_hud` | action, mood | Mood-Reactive Living HUD: shifts the HUD, 3D Reactor Core, and Avatar colors by mood (calm, focus, success, alert, stealth, reset) or runs automatic reactive mode (auto_on, auto_off, status). | `plugins/living_hud.py#24`
`macro_recorder` | action, name, variables | Watch & Learn Semantic Macro Recorder: records mouse clicks, typed text, and keyboard shortcuts while you perform a workflow, saves it by name, and replays it later — including with variable substitutions (e.g. replace 'AYUSH' wit | `plugins/macro_recorder.py#39`
`mcp_bridge` | action, server, command, args, tool_name, arguments_json | Connect to and run tools from any external MCP (Model Context Protocol) server such as GitHub, Notion, Linear, Slack, SQLite, or Postgres. Actions: list_servers, add_server, remove_server, list_tools, call_tool. | `plugins/mcp_bridge.py#18`
`media_alchemist` | action, folder, file_path, paths, max_kb, seconds | Media & File Alchemist: batch-merge PDFs, compress images under a KB limit, turn a video clip into a GIF, or extract audio from a video. Actions: merge_pdfs, compress_images, video_to_gif, extract_audio. | `plugins/media_alchemist.py#18`
`mission_control` | action, kind, old_target, new_target, goal, topics, output, filename, budget_s, steps_json, query, mission_id | Run tracked, multi-step cross-domain missions spanning laptop apps, Android phone actions, Telegram bot alerts, and hybrid memory searches — with a live checklist on the HUD, one active mission at a time, persistence, and abort. A | `plugins/mission_control.py#13`
`multi_agent` | action, goal | Run a coordinated Planner-Executor-Critic multi-agent team on a complex goal, or compare it side-by-side against a single-agent baseline on latency and quality checks. Centralized permission check blocks unsafe actions. Actions: r | `plugins/multi_agent.py#21`
`network_guard` | action, host | Inspect network health, local/public IP, DNS resolution, HTTP latency, or open listening ports on this computer. | `plugins/network_guard.py#17`
`night_shift` | action, organize_downloads, workspace_mode | Night-Shift Autopilot & Daily Routine: reviews today's laptop activity and system health, safely organizes loose Downloads into categorized folders (undoable), generates a morning briefing report, smart_rename generic Screenshot/I | `plugins/night_shift.py#34`
`pc_doctor` | action | Read-only PC health & diagnostics doctor. Inspects CPU, memory, disk free space, top resource-hungry processes, temp cache size, battery, and Windows startup items — explaining evidence, likely causes, uncertainty, and safe revers | `plugins/pc_doctor.py#23`
`planet_watch` | target, city | Track the International Space Station (ISS) or satellites in real time, get their current position over Earth, or check if they are near a city. | `plugins/planet_watch.py#15`
`posture_guard` | action, shoulder_shield, privacy_minimize, auto_pause_media, drowsiness_guard, auto_brightness, head_gestures, voice_nudges, hud_feedback | Smart Posture & Wellness Guard: 5-landmark posture & neck-tilt checks, Shoulder-Surfing Shield (2+ faces + optional privacy minimize), Auto-Pause Media on walk/look away, Drowsiness & Phone-Distraction detector, Head-Gesture short | `plugins/posture_guard.py#34`
`power_modes` | mode | Activate one-phrase cross-domain Aura OS modes combining Laptop, Android phone, Telegram bot, Autopilot, Phone Mirror, and Hybrid Memory. Modes: morning_mode, study_mode, away_mode, night_mode, demo_mode, list. | `plugins/power_modes.py#16`
`pushup_counter` | action | Start or stop a webcam push-up counter session that tracks reps in real time. | `plugins/pushup_counter.py#15`
`quick_timer` | action, name, duration | Start, check, list, or cancel named countdown timers with live completion alerts on the HUD and voice. Actions: start, status, list, cancel. | `plugins/quick_timer.py#9`
`recall_all` | action, query, source, include_context, limit | Search across ALL of Aura OS's memory at once: long-term facts/preferences, past chat conversations, research reports, and Laptop Rewind timeline events. Actions: search (default), related (aliases and inferred links), timeline (d | `plugins/recall_all.py#13`
`screen_agent` | action, goal, max_steps | Autonomous Skydive-style desktop operator powered by Aura's glowing visual pointer. Give it any desktop task and it sees your screen, smoothly moves the Aura pointer, clicks, types, scrolls, uses shortcuts, opens apps (or Chrome i | `plugins/screen_agent.py#20`
`screen_copilot` | action, goal, app, max_steps | Live interactive Screen Co-Pilot that draws glowing AR step-by-step guides, arrows, and a HUD instruction banner directly over the user's screen while they work, automatically advancing as they click or switch windows. Actions: st | `plugins/screen_copilot.py#17`
`screen_vision` | action, kind, target, to_target, app, text, press_enter, button, index, find_all, direction, duration_ms, points | Analyze the screen (and automatically focus or launch a target app if in the background or closed) to recognize icons, buttons, taskbar items, text, or graphics; highlight, spotlight, circle, underline, point an arrow at, or sketc | `plugins/screen_vision.py#20`
`self_healer` | action, port, force | Autonomous laptop sentinel that watches for runaway CPU/RAM processes, stuck dev ports, and visible crash/error screens, and diagnoses or fixes them. Actions: arm, disarm, scan, fix_port, diagnose_screen, status. | `plugins/self_healer.py#18`
`sentry_mode` | action, lock_on_intruder, text, prefer_speakers | Arm or disarm Biometric Sentry Mode (watches webcam when you step away, snaps intruder photos to Telegram with remote /say, /lock, and /alarm controls). Actions: arm, disarm, status, snap, speak. | `plugins/sentry_mode.py#27`
`shadow_browser` | action, url, instruction, interval_s, watch_id | Shadow Browser: runs hidden background Playwright web tasks without touching your mouse or active Chrome window. Actions: fetch, watch, stop_watch, list, status. | `plugins/shadow_browser.py#16`
`skill_lab` | action, name, spec | Proposal-only self-improving plugin lab. Drafts new plugins in isolation, runs safety/contract checks, lets you review before approving into live `plugins/`, and supports one-command rollback. Never silently changes live code. Act | `plugins/skill_lab.py#21`
`smart_clipboard` | action, count, style, target_language, copy_result | Smart Context Clipboard Automator: inspects what you just copied (error traceback, JSON, URL, code, or email/text) and can debug, pretty-format JSON, explain, translate, draft a reply, or synthesize your last N copied snippets int | `plugins/smart_clipboard.py#16`
`smart_desk` | action, enabled, owner_only, dry_run | Smart Desk. Only restore windows (arrive or privacy_restore) on explicit request. Leave hides windows without locking. Includes behavioral anomaly detection, real-time owner-priority speaker gate, and system health diagnostics. Ac | `plugins/smart_desk.py#20`
`study_coach` | action, topic, file_path, source, count | Interactive Study Coach: generates an interactive on-screen HUD quiz from any topic, local file/PDF, or what is currently on your screen. Use progress to check scores and retry to practice missed choices from the latest quiz. | `plugins/study_coach.py#15`
`system_audio_copilot` | action, question, source | Live Call, Meeting & Video Copilot that listens to system audio/meetings, transcribes them continuously (English, Hindi, any language), answers questions about what was just said, and summarizes key decisions & action items. Actio | `plugins/system_audio_copilot.py#29`
`teach_demo` | action, name, goal, inputs_json, steps_json | Save, preview, enable/disable, delete, and run reusable parameterized workflow recipes ('teach by demonstration'). Always previews exact substituted steps before running via Mission Control. Actions: create, list, preview, run, en | `plugins/teach_demo.py#20`
`telegram_beam` | action, receiver, file_path | Beam a local file, the file you just copied/attached, or a live screenshot of your laptop screen straight to your Telegram chat. Actions: screen, file. | `plugins/telegram_beam.py#15`
`telegram_remote` | action | Control Aura OS and receive remote results through a personal Telegram bot. | `plugins/telegram_remote.py#1`
`ui_cloner` | image_path, notes, open_editor | Clone Any UI: screenshots the current screen (or uses an uploaded image), recreates its exact visual layout, colors, and components in clean HTML/CSS/JS, and opens the live clone in Chrome. | `plugins/ui_cloner.py#20`
`voice_control` | action, text, voice, mode | Switch JARVIS's human voice on demand (Orus, Algieba, Enceladus, Achird, Charon, Puck, Fenrir, Aoede, Kore, Sulafat), list available voices, or set emotion-aware speech tone mode (auto, warm, crisp, calm, lively). | `plugins/voice_control.py#18`
`voice_id` | action, name, role, notes, samples, command, speaker_status, limit | Recognize and memorize voices (owner, roommate, friend, family, guest), enforce owner-voice priority and sensitive-command permissions, and check fused Face + Voice ownership status. Actions: enroll, identify, list, forget, policy | `plugins/voice_id.py#23`
`war_room` | topic, context | Multi-Agent War Room Debate: spawns 3 parallel experts (Architect, Red-Team Skeptic, Pragmatist) to debate any hard decision, then delivers a synthesized verdict and risk matrix on the HUD. | `plugins/war_room.py#20`
`whatsapp` | action, recipient, message, auto_send, auto_reply | Control WhatsApp Desktop: open a contact chat, send a message reliably, check for new/unread messages ('check'), or start continuous WhatsApp monitoring ('watch') that notifies you when new messages arrive and—when auto_reply=true | `plugins/whatsapp.py#24`
`workspace_director` | action, mode, goal, project_name, port, with_art, left_app, right_app | Autonomous Workspace Director: builds a live web app from a voice description, optionally generates custom Image Studio artwork, starts a local server, opens VS Code on the left and Chrome on the right. Actions: build_and_launch,  | `plugins/workspace_director.py#22`
`workspace_map` | action, value | Inspect or clear Aura OS's session-aware Workspace Map (active window, open Chrome tabs, connected Android app, last created file, and last observed UI target — auto-invalidated when window focus changes). Actions: inspect (defaul | `plugins/workspace_map.py#15`

### TOOL (22)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`background_tasks` | action, task, agent, minutes, at, deliver, file_path, task_id, note | Long work that runs in the background on this computer while the conversation carries on: real research, reading and comparing many sources, writing a report, working through a list. For a quick answer the user is waiting for, use | `actions/background_tasks.py#155`
`browser_control` | action, browser, url, tab_id, query, engine, selector, text, description, direction, amount, key, path, incognito, clear_first | Controls the web browser and everything INSIDE a web page: open an address, search, click, type, scroll, read the page, manage tabs, go back and forward. Anything happening on a website is this tool - it reads the page itself, whi | `actions/browser_control.py#1941`
`code_helper` | action, description, language, output_path, file_path, code, args, timeout | Writes, edits, explains, runs, or builds code files. | `actions/code_helper.py#598`
`computer_control` | action, app_name, confirmed, text, x, y, keys, key, direction, amount, seconds, title, description, type, field, clear_first, path | Direct computer control: type, click, hotkeys, scroll, move mouse, screenshots, find elements on screen, and CLOSE an application. screen_find and screen_click prefer an exact accessible control and otherwise crop to the foregroun | `actions/computer_control.py#788`
`computer_settings` | action, description, value, url, times | Controls the computer: volume, mute, brightness, media playback (play/pause, next, previous, seek), window management, keyboard shortcuts, typing text on screen, fullscreen, dark mode, WiFi, restart, shutdown, scrolling, tab manag | `actions/computer_settings.py#1548`
`desktop_control` | action, path, url, mode | Controls the DESKTOP itself: the wallpaper, and tidying the files on it. Actions: wallpaper (needs 'path') &#124; wallpaper_url (needs 'url') &#124; current_wallpaper &#124; organize (needs 'mode': by_type or by_date) &#124; clean &#124; list &#124; stats. For | `actions/desktop.py#722`
`dev_agent` | description, mode, folder, language, project_name, timeout | The coding agent, running on the user's chosen coding model. mode='improve' changes an EXISTING project folder — the uploaded one or a path they name: fixes bugs, adds features, refactors. When a folder is uploaded, ANY request to | `actions/dev_agent.py#1625`
`file_controller` | action, path, destination, new_name, content, name, extension, count | Manages files and folders: list, create, delete, move, copy, rename, read, write, find, disk usage. Use the 'desktop' shortcut for the user's actual Desktop, including redirected Windows/OneDrive locations. | `actions/file_controller.py#756`
`file_processor` | file_path, action, instruction, format, width, height, scale, quality, start, end, timestamp, column, value, condition, ascending, save, destination | Processes any file that the user has uploaded, dropped onto the interface, or created via a task/report. Supports: images (describe/ocr/resize/compress/convert), PDFs (summarize/extract_text/to_word), Word docs, Markdown & text fi | `actions/file_processor.py#1127`
`flight_finder` | origin, destination, date, return_date, passengers, cabin, save | Searches Google Flights and speaks the best options. | `actions/flight_finder.py#364`
`game_updater` | action, platform, game_name, app_id, hour, minute, shutdown_when_done | THE ONLY tool for ANY Steam or Epic Games request. Use for: installing, downloading, updating games, listing installed games, checking download status, scheduling updates. ALWAYS call directly for any Steam/Epic/game request. NEVE | `actions/game_updater.py#1063`
`inspect_desktop` | action, app_name | Read-only app and screen inspection. Use list_windows to list visible application windows, inspect_app with an app_name to check whether that app is running and see its visible window titles, or inspect_screen to read accessible t | `actions/inspect_desktop.py#225`
`open_app` | app_name | Opens an application on this computer — and only that. Use it when the user wants a program opened and nothing more. When they also want something DONE in it after it opens (add a cube in Blender, make a playlist, change a setting | `actions/open_app.py#732`
`reminder` | date, time, message | Sets a timed reminder using Task Scheduler. | `actions/reminder.py#388`
`routines` | action, id, builtin, name, kind, text, at, time, days, monthly_day, every_minutes, between, on, idle_minutes, cooldown_minutes, enabled, quiet, deliver, agent, minutes, news_topic, news, extra, focuses | Routines — things the assistant does on its own when a moment comes. add: kind 'say' = speak a fixed reminder (text = the exact words, in the user's language); kind 'prompt' = carry out an instruction at that moment with your tool | `actions/routines.py#116`
`send_message` | receiver, message_text, platform | Sends a text message via WhatsApp, Telegram, or another messaging platform. Write 'message_text' in the USER'S OWN LANGUAGE, exactly what they asked to be said. This tool answers immediately and sends in the background. On status= | `actions/send_message.py#455`
`shell_exec` | command, cwd, timeout | Run any OS shell command directly on this machine (PowerShell on Windows, /bin/sh on macOS/Linux) to inspect processes, services, disk, network, installed software, environment, git/python tools, or automate system tasks without c | `actions/shell_exec.py#119`
`video_player` | action, seconds, position, source, source_type, where | Puts a VIDEO or a PICTURE on the assistant's own display, where the avatar normally is - and closes it, mutes it or unmutes it. Use it whenever the user wants to watch a video or look at a picture or photo, whatever words or langu | `actions/video_player.py#523`
`weather_report` | city, time | The real weather - now, today and the next days - for a city, from a weather service. Call it for ANY question about weather, temperature, rain, wind or the forecast, and answer only from what it returns; never state the weather w | `actions/weather_report.py#131`
`web_search` | query, mode, items, aspect | Use for ANY real-time or time-sensitive question: news, weather, prices, scores, rankings, releases, outages, current officials, today's events, and anything that may have changed since the model was trained. It uses live Google-g | `actions/web_search.py#789`
`window_control` | action, app, monitor, value, keep | An application's WINDOWS, by the app's name: minimize, maximize, restore, snap_left / snap_right (half the screen), focus (bring to the front), move_to_monitor (monitor: 'next', 'previous' or a number, left to right), list (what i | `actions/window_control.py#483`
`youtube_video` | action, query, save, region, url | Controls YouTube. Use for: playing videos, summarizing a video's content, getting video info, or showing trending videos. | `actions/youtube_video.py#474`

### TOOL_DECLARATIONS (9)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`close_camera` |  | Closes the live camera view shown on screen. Call when the user says (in ANY language): close camera, stop camera, turn off camera, that's creepy, etc. | `main.py#433`
`manage_monitor` | action, topic | Add, remove, or list background monitoring topics. JARVIS checks these topics once a day and alerts the user when there is a new development. Use 'add' when the user says 'monitor X', 'track X', 'follow X'. Use 'remove' when the u | `main.py#442`
`recall_memory` | query | Look up a fact you have stored about the user but which is NOT in the memory block of your system prompt. The prompt lists the keys it did not have room for under '[ALSO REMEMBERED]' — if the user asks about anything named there,  | `main.py#518`
`save_memory` | category, replaces, key, value | Save an important personal fact about the user to long-term memory. Call this silently whenever the user STATES something about themselves or their life worth remembering: name, age, city, job, preferences, hobbies, relationships, | `main.py#481`
`screen_process` | angle, text | Captures the screen or webcam image and lets you analyze it. MUST be called when user asks what is on screen, what you see, look at camera, analyze my screen, etc. You have NO visual ability without this tool. After the image is c | `main.py#414`
`session_status` |  | Read the latest local actions, progress, failures and unsaved task count in this voice session. Use for 'what have you done so far?' or 'ab tak kya kiya?'. This never retries an action. For a specific background job use its own st | `main.py#387`
`shutdown_jarvis` |  | Shuts the assistant's program down completely - it closes at once. Only when the user explicitly asks to quit, close, exit or turn off the assistant itself ('shut down', 'close Jarvis', 'exit'), in any language. NOT for thanks, 't | `main.py#467`
`system_status` |  | Returns real-time system metrics: CPU usage, RAM, GPU load, CPU temperature, uptime, and process count. Use when the user asks about computer performance, temperature, memory, or resource usage. | `main.py#402`
`undo` | action | Reverse the last change YOU made to this computer — a file you moved, renamed, created or wrote, or a setting you changed such as volume, brightness, dark mode or WiFi. Call this whenever the user says undo, revert, take it back,  | `main.py#546`

## OpenUltron

### AgentRegistry.register (24)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`advisors` | AdvisorsAgent | Three-step executor ↔ advisor ↔ executor loop. See module docstring. | `src/ultron/agents/hybrid/advisors.py#109`
`archon` | ArchonAgent | Layered (generator → ranker → fuser) inference-time search. | `src/ultron/agents/hybrid/archon.py#452`
`baseline_cloud` | BaselineCloudAgent | Cloud-only baseline used as a reference in the n=100 ablation. Configurable knobs via ``cfg``: - ``cloud_max_tokens`` (int, default 4096 / 16384 for reasoning models): max_tokens per GAIA call and per turn of the SWE agent loop. D | `src/ultron/agents/hybrid/baseline_cloud.py#41`
`baseline_local` | BaselineLocalAgent | Local-only baseline. ``cloud_*`` fields are ignored. Configurable knobs via ``cfg``: - ``local_max_tokens`` (int, default 4096): max_tokens per GAIA call and per turn of the SWE agent loop. - ``local_temperature`` (float, default  | `src/ultron/agents/hybrid/baseline_local.py#32`
`claude_code` | ClaudeCodeAgent | Agent that wraps the Claude Agent SDK via a Node.js subprocess. Spawns a Node.js process running ``index.mjs`` which imports ``@anthropic-ai/claude-agent-sdk`` and streams agentic responses. Results are communicated back via senti | `src/ultron/agents/claude_code.py#45`
`conductor` | ConductorAgent | Plan-then-execute static DAG over a worker pool. See module docstring. | `src/ultron/agents/hybrid/conductor.py#753`
`deep_research` | DeepResearchAgent | Multi-hop research agent with native function calling and citations. | `src/ultron/agents/deep_research.py#159`
`mini_swe_agent` | MiniSWEAgent | Single-model bash-loop agent for SWE-bench-shaped tasks. Configurable knobs via ``cfg``: - ``backbone`` (str, default ``"cloud"``): ``"cloud"`` or ``"local"``. - ``max_turns`` (int, default 30): hard cap on tool turns. - ``bash_ti | `src/ultron/agents/hybrid/mini_swe_agent.py#1542`
`minions` | MinionsAgent | HazyResearch Minions supervisor/worker protocol. See module docstring. | `src/ultron/agents/hybrid/minions.py#450`
`monitor_operative` | MonitorOperativeAgent | Long-horizon agent with configurable memory, compression, retrieval, and decomposition strategies. The four strategy axes control how the agent manages information across turns and sessions: - ``memory_extraction``: How findings a | `src/ultron/agents/monitor_operative.py#85`
`morning_digest` | MorningDigestAgent | Pre-compute a daily digest from configured data sources. | `src/ultron/agents/morning_digest.py#42`
`native_openhands` | NativeOpenHandsAgent | Native CodeAct agent -- generates and executes Python code. | `src/ultron/agents/native_openhands.py#58`
`native_react` | NativeReActAgent | ReAct agent: Thought -> Action -> Observation loop. | `src/ultron/agents/native_react.py#132`
`opencode` | OpenCodeAgent | Agent that delegates coding tasks to a local ``opencode`` server. The ``engine`` is used to wire opencode at an OpenAI-compatible provider so inference runs on Ultron's selected local model. ``agent`` selects opencode's built-in a | `src/ultron/agents/opencode.py#152`
`openhands` | OpenHandsAgent | Agent that wraps the real openhands-sdk package. This is a thin adapter that delegates to the ``openhands-sdk`` library for AI-driven software development tasks. Requires ``openhands-sdk`` to be installed. | `src/ultron/agents/openhands.py#19`
`operative` | OperativeAgent | Persistent autonomous agent with built-in state management. The Operative agent extends the standard tool-calling loop with: 1. **Session loading** — restores conversation history from previous ticks. 2. **State recall** — retriev | `src/ultron/agents/operative.py#25`
`orchestrator` | OrchestratorAgent | Multi-turn agent that routes between tools and the LLM. Implements a tool-calling loop: 1. Send messages with tool definitions to the engine. 2. If the response contains tool_calls, execute them and loop. 3. If no tool_calls, retu | `src/ultron/agents/orchestrator.py#65`
`proactive` | ProactiveAgent | Autonomous agent that handles routine tasks based on learned user behavior. | `src/ultron/agents/proactive_agent.py#295`
`rlm` | RLMAgent | Recursive Language Model agent using a persistent REPL. The agent generates Python code that runs in a sandboxed REPL with access to ``llm_query()`` / ``llm_batch()`` for recursive sub-LM calls. Context is stored as a REPL variabl | `src/ultron/agents/rlm.py#134`
`simple` | SimpleAgent | Single-turn agent: query -> model -> response. No tool calling. | `src/ultron/agents/simple.py#12`
`skillorchestra` | SkillOrchestraAgent | Inference-time skill-aware router. See module docstring. | `src/ultron/agents/hybrid/skillorchestra.py#203`
`skillorchestra` | SkillOrchestraAgent | Inference-time skill-aware orchestrator. See module docstring. | `src/ultron/agents/hybrid/skillorchestra/agent.py#54`
`toolorchestra` | ToolOrchestraAgent | Multi-turn dispatcher over a mixed worker pool. Two modes (see module docstring): ``method_cfg.orchestrator_mode`` is ``"prompted"`` (default, cloud-as-orchestrator) or ``"rl"`` (paper-faithful, drives ``nvidia/Orchestrator-8B`` o | `src/ultron/agents/hybrid/toolorchestra.py#1115`
`ultron` | UltronAgent |  | `src/ultron/agents/ultron.py#16`

### ChannelRegistry.register (30)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`bluebubbles` | BlueBubblesChannel | BlueBubbles (iMessage bridge) channel adapter. Parameters ---------- url: BlueBubbles server URL. Falls back to ``BLUEBUBBLES_URL`` env var. password: BlueBubbles server password. Falls back to ``BLUEBUBBLES_PASSWORD`` env var. bu | `src/ultron/channels/bluebubbles.py#21`
`discord` | DiscordChannel | Native Discord channel adapter using the Discord REST API. Parameters ---------- bot_token: Discord bot token. Falls back to ``DISCORD_BOT_TOKEN`` env var. bus: Optional event bus for publishing channel events. | `src/ultron/channels/discord_channel.py#24`
`email` | EmailChannel | Email channel adapter using stdlib ``smtplib`` and ``imaplib``. Parameters ---------- smtp_host: SMTP server hostname. smtp_port: SMTP server port (default 587 for STARTTLS). imap_host: IMAP server hostname for incoming messages.  | `src/ultron/channels/email_channel.py#25`
`feishu` | FeishuChannel | Feishu (Lark) channel adapter. Parameters ---------- app_id: Feishu App ID. Falls back to ``FEISHU_APP_ID`` env var. app_secret: Feishu App Secret. Falls back to ``FEISHU_APP_SECRET`` env var. bus: Optional event bus for publishin | `src/ultron/channels/feishu.py#22`
`gmail` | GmailChannel | Native Gmail channel adapter using the Gmail API with OAuth2. Parameters ---------- credentials_path: Path to the OAuth2 ``credentials.json`` file. Falls back to ``GMAIL_CREDENTIALS_PATH`` env var. token_path: Path to the stored O | `src/ultron/channels/gmail.py#25`
`google_chat` | GoogleChatChannel | Google Chat webhook channel adapter (send-only). Parameters ---------- webhook_url: Google Chat incoming webhook URL. Falls back to ``GOOGLE_CHAT_WEBHOOK_URL`` env var. bus: Optional event bus for publishing channel events. | `src/ultron/channels/google_chat.py#21`
`irc` | IRCChannel | IRC channel adapter using stdlib socket (send-only). Parameters ---------- server: IRC server hostname. Falls back to ``IRC_SERVER`` env var. port: IRC server port (default 6667). Falls back to ``IRC_PORT`` env var. nick: IRC nick | `src/ultron/channels/irc_channel.py#23`
`line` | LineChannel | LINE messaging channel adapter. Uses the LINE Messaging API via ``line-bot-sdk``. Parameters ---------- channel_access_token: LINE channel access token. Falls back to ``LINE_CHANNEL_ACCESS_TOKEN`` env var. channel_secret: LINE cha | `src/ultron/channels/line_channel.py#21`
`mastodon` | MastodonChannel | Mastodon messaging channel adapter. Uses the Mastodon API via ``Mastodon.py``. Parameters ---------- api_base_url: Mastodon instance URL (e.g. ``https://mastodon.social``). Falls back to ``MASTODON_API_BASE_URL`` env var. access_t | `src/ultron/channels/mastodon_channel.py#21`
`matrix` | MatrixChannel | Matrix homeserver channel adapter. Parameters ---------- homeserver: Matrix homeserver URL. Falls back to ``MATRIX_HOMESERVER`` env var. access_token: Matrix access token. Falls back to ``MATRIX_ACCESS_TOKEN`` env var. bus: Option | `src/ultron/channels/matrix_channel.py#21`
`mattermost` | MattermostChannel | Mattermost channel adapter using the REST API. Parameters ---------- url: Mattermost server URL. Falls back to ``MATTERMOST_URL`` env var. token: Mattermost personal access token or bot token. Falls back to ``MATTERMOST_TOKEN`` en | `src/ultron/channels/mattermost.py#21`
`messenger` | MessengerChannel | Facebook Messenger channel adapter. Uses the Messenger Platform Send API via ``pymessenger``. Parameters ---------- access_token: Facebook page access token. Falls back to ``MESSENGER_ACCESS_TOKEN`` env var. bus: Optional event bu | `src/ultron/channels/messenger_channel.py#21`
`nostr` | NostrChannel | Nostr decentralized messaging channel adapter. Uses the Nostr protocol via ``pynostr``. Parameters ---------- private_key: Nostr private key (hex or nsec format). Falls back to ``NOSTR_PRIVATE_KEY`` env var. relays: Comma-separate | `src/ultron/channels/nostr_channel.py#21`
`reddit` | RedditChannel | Reddit messaging channel adapter. Uses the Reddit API via ``praw`` (Python Reddit API Wrapper). Parameters ---------- client_id: Reddit app client ID. Falls back to ``REDDIT_CLIENT_ID`` env var. client_secret: Reddit app client se | `src/ultron/channels/reddit_channel.py#21`
`rocketchat` | RocketChatChannel | Rocket.Chat messaging channel adapter. Uses the Rocket.Chat REST API via ``rocketchat_API``. Parameters ---------- url: Rocket.Chat server URL. Falls back to ``ROCKETCHAT_URL`` env var. user: Rocket.Chat username. Falls back to `` | `src/ultron/channels/rocketchat_channel.py#21`
`sendblue` | SendBlueChannel | SendBlue iMessage/SMS channel adapter. Parameters ---------- api_key_id: SendBlue API key ID. Falls back to ``SENDBLUE_API_KEY_ID`` env var. api_secret_key: SendBlue API secret key. Falls back to ``SENDBLUE_API_SECRET_KEY`` env va | `src/ultron/channels/sendblue.py#30`
`signal` | SignalChannel | Signal channel adapter via signal-cli REST API (send-only). Parameters ---------- api_url: Base URL of the signal-cli REST API. Falls back to ``SIGNAL_API_URL`` env var. phone_number: Sender phone number registered with signal-cli | `src/ultron/channels/signal_channel.py#21`
`slack` | SlackChannel | Native Slack channel adapter using the Slack Web API. Parameters ---------- bot_token: Slack Bot User OAuth Token. Falls back to ``SLACK_BOT_TOKEN`` env var. app_token: Slack App-Level Token for Socket Mode. Falls back to ``SLACK_ | `src/ultron/channels/slack.py#23`
`teams` | TeamsChannel | Microsoft Teams channel adapter using the Bot Framework REST API. Parameters ---------- app_id: Microsoft App ID. Falls back to ``TEAMS_APP_ID`` env var. app_password: Microsoft App Password. Falls back to ``TEAMS_APP_PASSWORD`` e | `src/ultron/channels/teams.py#21`
`telegram` | TelegramChannel | Native Telegram channel adapter using the Bot API. Parameters ---------- bot_token: Telegram Bot API token. Falls back to ``TELEGRAM_BOT_TOKEN`` env var. allowed_chat_ids: Comma-separated list of chat IDs allowed to interact. pars | `src/ultron/channels/telegram.py#25`
`twilio` | TwilioSMSChannel | Send and receive SMS via Twilio. Sending uses the Twilio REST API. Receiving is handled by the ``/webhooks/twilio`` FastAPI endpoint which calls registered handlers. | `src/ultron/channels/twilio_sms.py#30`
`twitch` | TwitchChannel | Twitch chat messaging channel adapter. Uses the Twitch IRC/EventSub API via ``twitchio``. Parameters ---------- access_token: Twitch OAuth access token. Falls back to ``TWITCH_ACCESS_TOKEN`` env var. client_id: Twitch application  | `src/ultron/channels/twitch_channel.py#21`
`twitter` | TwitterChannel | Native Twitter/X channel adapter using the v2 API. Parameters ---------- bearer_token: Bearer token for read endpoints. Falls back to ``TWITTER_BEARER_TOKEN`` env var. api_key / api_secret: OAuth 1.0a consumer credentials. Fall ba | `src/ultron/channels/twitter_channel.py#108`
`viber` | ViberChannel | Viber messaging channel adapter. Uses the Viber Bot API via ``viberbot``. Parameters ---------- auth_token: Viber bot auth token. Falls back to ``VIBER_AUTH_TOKEN`` env var. name: Bot display name. Falls back to ``VIBER_BOT_NAME`` | `src/ultron/channels/viber_channel.py#21`
`webchat` | WebChatChannel | In-memory webchat channel for testing and embedded web UIs. Messages are stored in an internal list and can be retrieved via :meth:`get_messages`. No external dependencies are required. Parameters ---------- bus: Optional event bu | `src/ultron/channels/webchat.py#21`
`webhook` | WebhookChannel | Generic outbound webhook channel (send-only). Parameters ---------- url: Target webhook URL. secret: Optional shared secret sent in the ``X-Webhook-Secret`` header. method: HTTP method (default ``POST``). bus: Optional event bus f | `src/ultron/channels/webhook.py#20`
`whatsapp` | WhatsAppChannel | WhatsApp Cloud API channel adapter (send-only). Parameters ---------- access_token: WhatsApp Cloud API access token. Falls back to ``WHATSAPP_ACCESS_TOKEN`` env var. phone_number_id: WhatsApp phone number ID. Falls back to ``WHATS | `src/ultron/channels/whatsapp.py#21`
`whatsapp_baileys` | WhatsAppBaileysChannel | Bidirectional WhatsApp channel using the Baileys protocol. Communicates with a Node.js bridge subprocess over JSON-line stdio. Parameters ---------- auth_dir: Directory for Baileys auth state persistence. Defaults to ``~/.openjarv | `src/ultron/channels/whatsapp_baileys.py#47`
`xmpp` | XMPPChannel | XMPP (Jabber) messaging channel adapter. Uses the XMPP protocol via ``slixmpp``. Parameters ---------- jid: XMPP JID (e.g. ``bot@example.com``). Falls back to ``XMPP_JID`` env var. password: XMPP account password. Falls back to `` | `src/ultron/channels/xmpp_channel.py#21`
`zulip` | ZulipChannel | Zulip messaging channel adapter. Uses the Zulip API via the official ``zulip`` Python package. Parameters ---------- email: Zulip bot email address. Falls back to ``ZULIP_EMAIL`` env var. api_key: Zulip bot API key. Falls back to  | `src/ultron/channels/zulip_channel.py#21`

### CompressionRegistry.register (4)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`model_summarization` | ModelSummarization | LLM-based summarization using configured engine/model. | `src/ultron/sessions/compression.py#63`
`rule_based_precompression` | RuleBasedPrecompression | No LLM call. Strip boilerplate, truncate long outputs, collapse dupes. | `src/ultron/sessions/compression.py#39`
`session_consolidation` | SessionConsolidation | Summarize oldest N% of turns, keep recent (100-N)%. | `src/ultron/sessions/compression.py#20`
`tiered_summaries` | TieredSummaries | Progressive compression: L0 (full) -> L1 (paragraph) -> L2 (one-line). | `src/ultron/sessions/compression.py#72`

### ConnectorRegistry.register (27)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`apple_calendar` | AppleCalendarConnector | Connector that reads events from the macOS Calendar SQLite database. Parameters ---------- db_path: Path to ``Calendar.sqlitedb``. Defaults to the system location. days_ahead: How many days into the future to fetch (default: 7). d | `src/ultron/connectors/apple_calendar.py#180`
`apple_contacts` | AppleContactsConnector | Connector that reads contacts from the macOS Contacts SQLite database. Parameters ---------- db_path: Path to ``AddressBook-v22.abcddb``. Defaults to ``~/Library/Application Support/AddressBook/AddressBook-v22.abcddb``. | `src/ultron/connectors/apple_contacts.py#165`
`apple_health` | AppleHealthConnector | Sync health data from Apple Health (local files only). | `src/ultron/connectors/apple_health.py#75`
`apple_music` | AppleMusicConnector | Read tracks from the local Music.app library via AppleScript. Only works on macOS where ``osascript`` is available and Music.app is installed (ships with the OS). | `src/ultron/connectors/apple_music.py#123`
`apple_notes` | AppleNotesConnector | Connector that reads notes from the macOS Notes SQLite database. Parameters ---------- db_path: Path to ``NoteStore.sqlite``. Defaults to ``~/Library/Group Containers/group.com.apple.notes/NoteStore.sqlite``. | `src/ultron/connectors/apple_notes.py#112`
`dropbox` | DropboxConnector | Connector that syncs files from Dropbox via the REST API v2. Authentication is handled through Dropbox OAuth 2.0. Tokens are stored locally in a JSON credentials file. Parameters ---------- credentials_path: Path to the JSON file  | `src/ultron/connectors/dropbox.py#140`
`gcalendar` | GCalendarConnector | Connector that syncs events from Google Calendar via the REST API v3. Authentication is handled through Google OAuth 2.0. Tokens are stored locally in a JSON credentials file. Parameters ---------- credentials_path: Path to the JS | `src/ultron/connectors/gcalendar.py#234`
`gcontacts` | GContactsConnector | Connector that syncs contacts from Google Contacts via the People API v1. Authentication is handled through Google OAuth 2.0. Tokens are stored locally in a JSON credentials file. Parameters ---------- credentials_path: Path to th | `src/ultron/connectors/gcontacts.py#138`
`gdrive` | GDriveConnector | Connector that syncs files from Google Drive via the REST API v3. Authentication is handled through Google OAuth 2.0. Tokens are stored locally in a JSON credentials file. Parameters ---------- credentials_path: Path to the JSON f | `src/ultron/connectors/gdrive.py#121`
`github_notifications` | GitHubNotificationsConnector | Sync unread notifications from GitHub. | `src/ultron/connectors/github_notifications.py#41`
`gmail` | GmailConnector | Connector that syncs emails from Gmail via the REST API. Authentication is handled through Google OAuth 2.0. Tokens are stored locally in a JSON credentials file. Parameters ---------- credentials_path: Path to the JSON file where | `src/ultron/connectors/gmail.py#367`
`gmail_imap` | GmailIMAPConnector | Gmail connector using IMAP + app password. No OAuth needed — just an email address and app password. | `src/ultron/connectors/gmail_imap.py#139`
`google_tasks` | GoogleTasksConnector | Sync tasks from Google Tasks. | `src/ultron/connectors/google_tasks.py#39`
`granola` | GranolaConnector | Connector that syncs meeting notes from Granola via the public REST API. Authentication uses an API key created in the Granola desktop app (Settings → API, requires Business or Enterprise plan). The key is stored locally in a JSON | `src/ultron/connectors/granola.py#208`
`hackernews` | HackerNewsConnector | Fetch the current top stories from Hacker News. | `src/ultron/connectors/hackernews.py#35`
`imap` | IMAPConnector | Generic IMAP connector for any email provider. | `src/ultron/connectors/imap.py#194`
`imessage` | IMessageConnector | Connector that reads messages from the macOS Messages SQLite database. Parameters ---------- db_path: Path to ``chat.db``. Defaults to ``~/Library/Messages/chat.db``. | `src/ultron/connectors/imessage.py#67`
`news_rss` | NewsRSSConnector | Aggregate headlines from configured RSS/Atom feeds. | `src/ultron/connectors/news_rss.py#290`
`notion` | NotionConnector | Connector that syncs pages from Notion via the REST API. Authentication uses a Notion internal integration token. Users create an integration at https://www.notion.so/my-integrations and paste the generated secret token. Parameter | `src/ultron/connectors/notion.py#346`
`obsidian` | ObsidianConnector | Connector that reads a local Obsidian (or plain Markdown) vault. Parameters ---------- vault_path: Absolute path to the vault root directory. An empty string means "not yet configured" — :meth:`is_connected` will return ``False``. | `src/ultron/connectors/obsidian.py#95`
`oura` | OuraConnector | Sync sleep, readiness, and activity data from Oura Ring. | `src/ultron/connectors/oura.py#39`
`outlook` | OutlookConnector | Outlook connector using IMAP + app password. | `src/ultron/connectors/outlook.py#24`
`slack` | SlackConnector | Connector that syncs channel message history from Slack via the Web API. Authentication is handled through Slack OAuth 2.0. Tokens are stored locally in a JSON credentials file. Parameters ---------- credentials_path: Path to the  | `src/ultron/connectors/slack_connector.py#277`
`spotify` | SpotifyConnector | Sync recently played tracks from Spotify. | `src/ultron/connectors/spotify.py#39`
`strava` | StravaConnector | Sync recent activities from Strava. | `src/ultron/connectors/strava.py#57`
`weather` | WeatherConnector | Fetch current weather and short-term forecast from OpenWeatherMap. | `src/ultron/connectors/weather.py#114`
`whatsapp` | WhatsAppConnector | Read WhatsApp message history from exported .txt files. WhatsApp allows exporting individual chats as plain-text files via *Chat → More → Export Chat*. Point this connector at the directory containing those files (one file per cha | `src/ultron/connectors/whatsapp.py#72`

### Desktop (38)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`add_calendar_event` | title, start, minutes | Add an event to the user's Google Calendar (opens it pre-filled; the user clicks Save). 'start' is local 'YYYY-MM-DD HH:MM'. | `src/ultron/server/assistant_tools.py#116`
`app_usage` | day | How long the user used each app on their Windows PC (minutes per app) and which app is open now. | `src/ultron/server/ultron_brain.py#252`
`browser_click` | text | Click a button or link on the current page by its visible text. | `src/ultron/server/browser_control.py#71`
`browser_devtools` |  | Open the browser developer tools (F12) for the current page. | `src/ultron/server/browser_control.py#111`
`browser_key` | key | Press a key in the page, e.g. Enter, Tab, Escape, PageDown, PageUp, ArrowDown. | `src/ultron/server/browser_control.py#99`
`browser_open` | url | Open a URL in Ultron's OWN separate browser window (not signed in to the user's accounts). Only when the user says 'your browser'/'Ultron browser', or for DevTools (F12). For the user's own browser (Edge, 'my browser', a page alre | `src/ultron/server/browser_control.py#47`
`browser_read` |  | Read the current page in Ultron's browser: title, URL, visible text and the clickable buttons/links. | `src/ultron/server/browser_control.py#63`
`browser_type` | field, text, press_enter | Type text into a field on the current page, found by its label or placeholder; optionally press Enter after. | `src/ultron/server/browser_control.py#83`
`calendar_events` | day, days | The user's Google Calendar events for a day ('today', 'tomorrow' or YYYY-MM-DD). | `src/ultron/server/assistant_tools.py#111`
`cancel_reminder` | id_or_text | Cancel a reminder by its id or words. | `src/ultron/server/assistant_tools.py#105`
`check_email` | limit | List the user's latest unread Gmail messages (sender, subject, date, preview). | `src/ultron/server/ultron_brain.py#212`
`clean_temp_files` |  | Free disk space by deleting temporary files older than a day (shows the size and asks the user to confirm first). | `src/ultron/server/pc_control.py#114`
`close_app` | name | Close a running app by name (asks the user to confirm first; unsaved work may be lost). | `src/ultron/server/pc_control.py#102`
`draft_email` | to, subject, body | Prepare an email for the user to approve. This does NOT send it; the user must confirm afterwards. For 'to' use the real address the user gave, or exactly 'me' when the user wants it sent to themself. Never invent an address. | `src/ultron/server/ultron_brain.py#280`
`find_files` | name, kind, folder | Find files in the user's Desktop/Documents/Downloads/Pictures/Videos/Music, newest first. name = words in the file name (may be empty), kind = extension like pdf/jpg/docx, folder = e.g. Downloads. | `src/ultron/server/assistant_tools.py#148`
`forget` | fact | Delete a remembered fact the user asked you to forget. | `src/ultron/server/assistant_tools.py#91`
`get_weather` | location | Live current weather and today/tomorrow forecast for a city or place. Omit location to use the saved home city. | `src/ultron/server/ultron_brain.py#228`
`list_reminders` |  | List upcoming reminders. | `src/ultron/server/assistant_tools.py#104`
`lock_pc` |  | Lock the PC now. | `src/ultron/server/assistant_tools.py#171`
`media_control` | action, level | Control music/video and volume: play_pause, next, previous, stop, mute, volume_up, volume_down, or set_volume with level 0-100. play_pause also pauses or resumes a video with sound in the user's browser (YouTube, a Facebook reel); | `src/ultron/server/assistant_tools.py#138`
`morning_brief` | city | Everything for a morning brief: weather, unread mail, today's calendar, reminders and top news. | `src/ultron/server/assistant_tools.py#123`
`move_file` | number, to_folder | Move a file from the last find_files result into Desktop/Documents/Downloads/Pictures/Videos/Music (asks the user first). | `src/ultron/server/assistant_tools.py#160`
`open_app` | name | Open/launch an app on the user's PC by name (e.g. Chrome, Edge, Notepad, VS Code, Spotify, Calculator, File Explorer, Settings). | `src/ultron/server/pc_control.py#66`
`open_file` | number | Open a file from the last find_files result by its number. | `src/ultron/server/assistant_tools.py#154`
`open_website` | url_or_search | Open a website in the USER'S OWN everyday browser (Edge/Chrome, where they are signed in), or search Google when given plain words. To read or click on that page afterwards, use desktop_elements and desktop_click with app 'Edge' ( | `src/ultron/server/pc_control.py#78`
`power` | action | Sleep, restart or shut down the PC (asks the user first). Turning it off is 'shut down', never 'sleep'. | `src/ultron/server/assistant_tools.py#172`
`read_clipboard` |  | Read the text the user copied (only when they ask about what they copied). | `src/ultron/server/assistant_tools.py#167`
`read_screen` | question | Look at the user's screen (local vision model, private) and answer a question about it. | `src/ultron/server/assistant_tools.py#133`
`recall` |  | List everything the user asked you to remember. | `src/ultron/server/assistant_tools.py#97`
`remember` | fact | Save a fact the user explicitly asked you to remember (e.g. 'remember I live in Pune'). | `src/ultron/server/assistant_tools.py#85`
`self_dev` | action, request | Change Ultron's own code (experimental). action=start with the feature the user wants in Ultron itself: plans it, reads it out. action=go only when the user just approved that plan. action=status for progress of coding or self tes | `src/ultron/server/self_dev.py#48`
`sentinel_mode` | on | Switch Ultron's look between the humanoid 3D hologram (Sentinel mode; also called humanoid, human version, hologram, avatar) and the usual orb. on=true shows the humanoid, on=false the orb. | `src/ultron/server/sentinel_mode.py#17`
`set_brightness` | level | Set screen brightness 0-100. | `src/ultron/server/assistant_tools.py#147`
`set_reminder` | text, at, in_minutes | Set a reminder/alarm. Give 'at' as local 'YYYY-MM-DD HH:MM' OR 'in_minutes'. | `src/ultron/server/assistant_tools.py#98`
`set_startup_app` | name, enabled | Enable or disable an app starting with Windows (asks the user to confirm first). | `src/ultron/server/pc_control.py#130`
`startup_apps` |  | List apps that start automatically with Windows and whether each is enabled. | `src/ultron/server/pc_control.py#122`
`system_status` |  | Current CPU, RAM and disk usage plus the apps using the most memory/CPU. | `src/ultron/server/pc_control.py#94`
`web_search` | query | Search the web for current information (news, prices, facts, events). Returns titles, links and snippets. | `src/ultron/server/ultron_brain.py#268`

### Desktop (conditional) (7)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`desktop_click` | id, name, app, double, right | Really click (with the mouse) an item in a desktop app window: its number from desktop_elements (id, preferred: exact) or its visible name. | `src/ultron/server/desktop_control.py#47`
`desktop_drag` | source, target, source_nth, target_nth, app | Drag with the real mouse from one thing in a window to another. | `src/ultron/server/desktop_control.py#121`
`desktop_elements` | app | List the buttons, links, menus, fields and section headings visible in a desktop app window (any app, incl. the browser's own prompts), numbered in page order. Use before desktop_click. The numbers are only ids: 'the first result/ | `src/ultron/server/desktop_control.py#29`
`desktop_keys` | keys, app | Press a real key or shortcut in a desktop app, e.g. 'f12', 'ctrl+s', 'ctrl+shift+i', 'enter', 'alt+tab'. | `src/ultron/server/desktop_control.py#163`
`desktop_point` | target, app, double, right, nth | Last resort, by sight: when what you need isn't in desktop_elements (an icon without a name, a picture, something only visible) or clicks there do nothing, describe it and Ultron looks at the window and clicks it. | `src/ultron/server/desktop_control.py#65`
`desktop_scroll` | direction, steps, over, nth, app | Turn the mouse wheel over a window, or over some text in it (e.g. a side list). | `src/ultron/server/desktop_control.py#91`
`desktop_type` | text, id, field, app | Type text with the real keyboard into a field (its number from desktop_elements as id, or its name) or the focused field of a desktop app. | `src/ultron/server/desktop_control.py#145`

### EngineRegistry.register (6)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`afm` | AppleFMEngine | Apple Foundation Models, driven in-process via ``apple_fm_sdk``. | `src/ultron/engine/apple_fm.py#172`
`cloud` | CloudEngine | Cloud inference via OpenAI, Anthropic, Google, MiniMax, DeepSeek, and Atlas Cloud SDKs. | `src/ultron/engine/cloud.py#412`
`gemma_cpp` | GemmaCppEngine | gemma.cpp backend via pygemma pybind11 bindings (in-process, CPU). | `src/ultron/engine/gemma_cpp.py#25`
`litellm` | LiteLLMEngine | Inference via LiteLLM — routes to any supported provider. LiteLLM normalizes all providers (OpenAI, Anthropic, Google, DeepSeek, Groq, Together, Fireworks, OpenRouter, Mistral, Cohere, xAI, Perplexity, etc.) to OpenAI-format input | `src/ultron/engine/litellm.py#17`
`nim` | NIMEngine | NVIDIA NIM inference engine. Supports local and remote NIM deployments with OpenAI-compatible API. Requires NIM_API_KEY or NVIDIA_API_KEY for NVIDIA-hosted NIM endpoints; optional for self-hosted. | `src/ultron/engine/nim.py#33`
`ollama` | OllamaEngine | Ollama backend via its native HTTP API. | `src/ultron/engine/ollama.py#116`

### FactStoreRegistry.register (1)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`local` | LocalFactStore | Append-only JSONL fact store on the local filesystem. Facts are kept human-readable (one JSON object per line) so they can be inspected or edited by hand. Writes are atomic (temp file + rename) and guarded by a lock, so concurrent | `src/ultron/memory/store.py#217`

### LearningRegistry.register (7)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`ace` | _ACELearningPolicy | Wrapper to register :class:`ACEAgentOptimizer` in LearningRegistry. | `src/ultron/learning/agents/ace_optimizer.py#231`
`dspy` | _DSPyLearningPolicy | Wrapper to register DSPyAgentOptimizer in the LearningRegistry. | `src/ultron/learning/agents/dspy_optimizer.py#211`
`gepa` | _GEPALearningPolicy | Wrapper to register GEPAAgentOptimizer in the LearningRegistry. | `src/ultron/learning/agents/gepa_optimizer.py#314`
`grpo` | _GRPOLearningPolicy | Wrapper to register GRPOTrainer in the LearningRegistry. | `src/ultron/learning/intelligence/grpo_trainer.py#359`
`orchestrator_grpo` | OrchestratorGRPOPolicy | Wrapper that registers the GRPO trainer as a learning policy. | `src/ultron/learning/intelligence/orchestrator/grpo_trainer.py#469`
`orchestrator_sft` | OrchestratorSFTPolicy | Wrapper that registers the SFT trainer as a learning policy. | `src/ultron/learning/intelligence/orchestrator/sft_trainer.py#391`
`sft` | _SFTLearningPolicy | Wrapper to register SFTTrainer in the LearningRegistry. | `src/ultron/learning/intelligence/sft_trainer.py#133`

### MemoryRegistry.register (8)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`bm25` | BM25Memory | In-memory BM25 (Okapi) retrieval backend. Uses the ``rank_bm25`` library to score documents against a query using the classic BM25 probabilistic ranking function. All data lives in memory — there is no persistence across restarts. | `src/ultron/tools/storage/bm25.py#22`
`colbert` | ColBERTMemory | In-memory ColBERTv2 late interaction retrieval backend. Encodes queries and documents into token-level embeddings using a ColBERT checkpoint, then scores via MaxSim (for each query token, take the maximum cosine similarity across  | `src/ultron/tools/storage/colbert_backend.py#41`
`dense` | DenseMemory | In-memory dense retrieval via cosine similarity. The embedder is lazy: it is created on first :meth:`store` or :meth:`retrieve` call, so instantiating :class:`DenseMemory` does not require Ollama to be running. Parameters -------- | `src/ultron/tools/storage/dense.py#540`
`faiss` | FAISSMemory | Dense retrieval backend powered by FAISS. Stores document embeddings in a ``faiss.IndexFlatIP`` index (inner-product, which equals cosine similarity when vectors are L2-normalised before insertion/search). | `src/ultron/tools/storage/faiss_backend.py#30`
`hybrid` | HybridMemory | Fuses a sparse and a dense retriever via RRF. Stores documents in both sub-backends and merges retrieval results using Reciprocal Rank Fusion. | `src/ultron/tools/storage/hybrid.py#71`
`knowledge` | KnowledgeStore | Source-aware SQLite/FTS5 knowledge store for Deep Research. Stores document chunks with rich provenance metadata and supports filtered BM25 retrieval by source, doc_type, author, and timestamp. | `src/ultron/connectors/store.py#150`
`knowledge_graph` | KnowledgeGraphMemory | SQLite-backed knowledge graph implementing MemoryBackend ABC. Provides standard store/retrieve/delete/clear operations plus graph-specific operations: add_entity(), add_relation(), query_pattern(), neighbors(). | `src/ultron/tools/storage/knowledge_graph.py#48`
`sqlite` | SQLiteMemory | Full-text search memory backend using SQLite FTS5. Uses the built-in ``sqlite3`` module — no extra dependencies. | `src/ultron/tools/storage/sqlite.py#29`

### SpeechRegistry.register (3)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`deepgram` | DeepgramSpeechBackend | Cloud speech-to-text using Deepgram API. | `src/ultron/speech/deepgram.py#19`
`faster-whisper` | FasterWhisperBackend | Local speech-to-text using Faster-Whisper (CTranslate2). | `src/ultron/speech/faster_whisper.py#42`
`openai` | OpenAIWhisperBackend | Cloud speech-to-text using OpenAI Whisper API. | `src/ultron/speech/openai_whisper.py#19`

### TTSRegistry.register (4)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`cartesia` | CartesiaTTSBackend | Cartesia TTS backend — fast, high-quality synthesis. | `src/ultron/speech/cartesia_tts.py#66`
`elevenlabs` | ElevenLabsTTSBackend | ElevenLabs TTS backend — premium multilingual synthesis. | `src/ultron/speech/elevenlabs_tts.py#131`
`kokoro` | KokoroTTSBackend | Kokoro TTS — local open-source voice synthesis, multilingual. | `src/ultron/speech/kokoro_tts.py#112`
`openai_tts` | OpenAITTSBackend | OpenAI TTS backend — cloud synthesis. | `src/ultron/speech/openai_tts.py#42`

### ToolRegistry.register (65)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`agent_kill` | AgentKillTool | Kill (stop) a spawned agent by its ID. | `src/ultron/tools/agent_tools.py#268`
`agent_list` | AgentListTool | List all spawned agents and their current status. | `src/ultron/tools/agent_tools.py#216`
`agent_send` | AgentSendTool | Send a message to a previously spawned agent. | `src/ultron/tools/agent_tools.py#129`
`agent_spawn` | AgentSpawnTool | Spawn a new agent instance and optionally send it an initial query. | `src/ultron/tools/agent_tools.py#36`
`apply_patch` | ApplyPatchTool | Apply a unified diff patch to a file. | `src/ultron/tools/apply_patch.py#192`
`audio_transcribe` | AudioTranscribeTool | Transcribe audio files using OpenAI Whisper or a local provider. | `src/ultron/tools/audio_tool.py#18`
`browser_axtree` | BrowserAXTreeTool | Extract the accessibility tree from the current browser page. | `src/ultron/tools/browser_axtree.py#27`
`browser_click` | BrowserClickTool | Click an element on the page. | `src/ultron/tools/browser.py#154`
`browser_extract` | BrowserExtractTool | Extract content from the current page. | `src/ultron/tools/browser.py#562`
`browser_navigate` | BrowserNavigateTool | Navigate to a URL in the browser. | `src/ultron/tools/browser.py#56`
`browser_screenshot` | BrowserScreenshotTool | Take a screenshot of the current page. | `src/ultron/tools/browser.py#482`
`browser_type` | BrowserTypeTool | Type text into a form field. | `src/ultron/tools/browser.py#391`
`calculator` | CalculatorTool | Safe math calculator using AST-based evaluation. | `src/ultron/tools/calculator.py#115`
`calendar_search` | CalendarSearchTool | Search event titles in the local Apple Calendar database. | `src/ultron/tools/apple_calendar.py#45`
`calendar_upcoming` | CalendarUpcomingTool | Return upcoming events from the local Apple Calendar database. | `src/ultron/tools/apple_calendar.py#14`
`cancel_scheduled_task` | CancelScheduledTaskTool | Cancel a scheduled task. | `src/ultron/scheduler/tools.py#285`
`channel_list` | ChannelListTool | MCP-exposed tool: list available channels. | `src/ultron/tools/channel_tools.py#94`
`channel_send` | ChannelSendTool | MCP-exposed tool: send a message via a channel backend. | `src/ultron/tools/channel_tools.py#18`
`channel_status` | ChannelStatusTool | MCP-exposed tool: check channel connection status. | `src/ultron/tools/channel_tools.py#143`
`check_permission` | CheckPermissionTool | Look up whether the user has a remembered decision for a permission key. | `src/ultron/tools/proactive_tools.py#67`
`code_interpreter` | CodeInterpreterTool | Execute Python code after AST validation, in a hardened subprocess. | `src/ultron/tools/code_interpreter.py#127`
`code_interpreter_docker` | DockerCodeInterpreterTool | Execute Python code in a disposable Docker container. | `src/ultron/tools/code_interpreter_docker.py#13`
`db_query` | DatabaseQueryTool | Execute SQL queries against SQLite or PostgreSQL databases. | `src/ultron/tools/db_query.py#96`
`digest_collect` | DigestCollectTool | Collect recent data from multiple connectors for digest synthesis. | `src/ultron/tools/digest_collect.py#424`
`docker_shell_exec` | DockerShellExecTool | Execute a shell command inside the active TB v2.1 task container. | `src/ultron/tools/docker_shell_exec.py#55`
`execute_pending_actions` | ExecutePendingActionsTool | Execute all approved (or trivial) actions and return a summary. | `src/ultron/tools/proactive_tools.py#342`
`file_read` | FileReadTool | Read file contents with optional directory restrictions. | `src/ultron/tools/file_read.py#18`
`file_write` | FileWriteTool | Write content to files with optional directory restrictions. | `src/ultron/tools/file_write.py#18`
`fx_macro_data` | FXMacroDataTool | Look up official macroeconomic releases, release calendars and FX rates. | `src/ultron/tools/fx_macro.py#279`
`get_pending_actions` | GetPendingActionsTool | Return all pending (not yet decided) actions as a JSON list. | `src/ultron/tools/proactive_tools.py#206`
`get_weather` | WeatherTool | Fetch current or forecast weather for a dynamic location. | `src/ultron/tools/weather.py#83`
`git_commit` | GitCommitTool | Stage files and create a git commit. | `src/ultron/tools/git_tool.py#250`
`git_diff` | GitDiffTool | Show changes in the working tree or staging area. | `src/ultron/tools/git_tool.py#169`
`git_log` | GitLogTool | Show the commit history of a git repository. | `src/ultron/tools/git_tool.py#338`
`git_status` | GitStatusTool | Show the working tree status of a git repository. | `src/ultron/tools/git_tool.py#111`
`http_request` | HttpRequestTool | Make HTTP requests to external APIs with SSRF protection. | `src/ultron/tools/http_request.py#34`
`image_generate` | ImageGenerateTool | Generate images from text descriptions via OpenAI DALL-E. | `src/ultron/tools/image_tool.py#16`
`kg_add_entity` | KGAddEntityTool | Add an entity to the knowledge graph. | `src/ultron/tools/knowledge_tools.py#14`
`kg_add_relation` | KGAddRelationTool | Add a relation between two entities in the knowledge graph. | `src/ultron/tools/knowledge_tools.py#83`
`kg_neighbors` | KGNeighborsTool | Find neighboring entities in the knowledge graph. | `src/ultron/tools/knowledge_tools.py#222`
`kg_query` | KGQueryTool | Query the knowledge graph by entity/relation type patterns. | `src/ultron/tools/knowledge_tools.py#150`
`knowledge_search` | KnowledgeSearchTool | Search the knowledge store using filtered BM25 retrieval. Results include source attribution so agents can cite provenance. When a ``TwoStageRetriever`` is supplied it is used in place of the store's direct ``retrieve`` method, en | `src/ultron/tools/knowledge_search.py#22`
`knowledge_sql` | KnowledgeSQLTool | Run read-only SQL against the knowledge store for aggregation queries. | `src/ultron/tools/knowledge_sql.py#43`
`list_scheduled_tasks` | ListScheduledTasksTool | List all scheduled tasks. | `src/ultron/scheduler/tools.py#114`
`llm` | LLMTool | Delegate a sub-query to an inference engine for generation. | `src/ultron/tools/llm_tool.py#14`
`memory_index` | MemoryIndexTool | MCP-exposed tool: index a file or directory into memory. | `src/ultron/tools/storage_tools.py#224`
`memory_manage` | MemoryManageTool | Manage persistent agent memory (MEMORY.md). | `src/ultron/tools/memory_manage.py#15`
`memory_retrieve` | MemoryRetrieveTool | MCP-exposed tool: retrieve from memory backend. | `src/ultron/tools/storage_tools.py#82`
`memory_search` | MemorySearchTool | MCP-exposed tool: search memory with agent-friendly formatting. | `src/ultron/tools/storage_tools.py#150`
`memory_store` | MemoryStoreTool | MCP-exposed tool: store content into memory backend. | `src/ultron/tools/storage_tools.py#19`
`pause_scheduled_task` | PauseScheduledTaskTool | Pause a scheduled task. | `src/ultron/scheduler/tools.py#165`
`pdf_extract` | PDFExtractTool | Extract text content from PDF files using pdfplumber. | `src/ultron/tools/pdf_tool.py#51`
`queue_action` | QueueActionTool | Queue a proposed action for user approval or immediate execution. | `src/ultron/tools/proactive_tools.py#118`
`record_decision` | RecordDecisionTool | Record a user approval or denial for a queued action. | `src/ultron/tools/proactive_tools.py#252`
`repl` | ReplTool | Persistent Python REPL with session management. Parameters ---------- timeout: Maximum execution time in seconds per call. max_output: Maximum characters of captured output. max_sessions: Maximum concurrent sessions (LRU eviction) | `src/ultron/tools/repl.py#141`
`resume_scheduled_task` | ResumeScheduledTaskTool | Resume a paused scheduled task. | `src/ultron/scheduler/tools.py#225`
`retrieval` | RetrievalTool | Search the memory backend and return formatted context. | `src/ultron/tools/retrieval.py#15`
`scan_chunks` | ScanChunksTool | Semantic grep — feeds chunks to the LM to find information BM25 misses. | `src/ultron/tools/scan_chunks.py#23`
`schedule_task` | ScheduleTaskTool | Schedule a new task for future or recurring execution. | `src/ultron/scheduler/tools.py#14`
`shell_exec` | ShellExecTool | Execute shell commands with a sanitised environment. | `src/ultron/tools/shell_exec.py#52`
`skill_manage` | SkillManageTool | Manage agent-authored procedural skills. | `src/ultron/tools/skill_manage.py#15`
`text_to_speech` | TextToSpeechTool | Synthesize text into spoken audio using a TTS backend. | `src/ultron/tools/text_to_speech.py#17`
`think` | ThinkTool | Reasoning scratchpad that echoes input for chain-of-thought. | `src/ultron/tools/think.py#13`
`user_profile_manage` | UserProfileManageTool | Manage persistent user profile (USER.md). | `src/ultron/tools/user_profile_manage.py#15`
`web_search` | WebSearchTool | Search the web via You.com or Tavily, falling back to DuckDuckGo. | `src/ultron/tools/web_search.py#96`

### skill (20)

Name | Parameters, class or ordered steps | Purpose | Source
---|---|---|---
`backup-files` | shell_exec > shell_exec > think | Create a timestamped backup archive of specified files or directory | `src/ultron/skills/data/backup-files.toml#1`
`calendar-prep` | think > memory_search > think | Prepare briefing materials for upcoming calendar events | `src/ultron/skills/data/calendar-prep.toml#1`
`code-lint` | file_read > think > think | Read a source file, analyze it for code quality issues, and report findings | `src/ultron/skills/data/code-lint.toml#1`
`code-test-gen` | file_read > think > code_interpreter > think | Read a source file and generate unit tests for its functions and classes | `src/ultron/skills/data/code-test-gen.toml#1`
`compare-docs` | file_read > file_read > think > think | Compare two documents and summarize their differences | `src/ultron/skills/data/compare-docs.toml#1`
`daily-digest` | memory_search > think > think | Create a daily digest summarizing stored information and recent activity | `src/ultron/skills/data/daily-digest.toml#1`
`data-analyze` | file_read > think > think > think | Analyze a data file and generate statistical insights and visualizations | `src/ultron/skills/data/data-analyze.toml#1`
`dependency-audit` | file_read > think > web_search > think | Check project dependencies for known vulnerabilities and outdated packages | `src/ultron/skills/data/dependency-audit.toml#1`
`email-draft` | think > think > think | Draft a professional email response based on context and intent | `src/ultron/skills/data/email-draft.toml#1`
`file-deduplicator` | shell_exec > think > think | Find and report duplicate files in a directory by comparing checksums | `src/ultron/skills/data/file-deduplicator.toml#1`
`file-organizer` | shell_exec > think > shell_exec > think | Organize files in a directory by type (images, documents, code, etc.) | `src/ultron/skills/data/file-organizer.toml#1`
`knowledge-extract` | file_read > think > memory_store | Extract structured knowledge from a document and store in memory | `src/ultron/skills/data/knowledge-extract.toml#1`
`meeting-notes` | file_read > think > think | Generate structured meeting notes from a transcript or raw notes | `src/ultron/skills/data/meeting-notes.toml#1`
`pdf-summarize` | pdf_extract > think > think | Extract text from a PDF document and generate a structured summary | `src/ultron/skills/data/pdf-summarize.toml#1`
`search-and-index` | shell_exec > think > memory_index > memory_search | Search for documents matching a query and index them into memory for future retrieval | `src/ultron/skills/data/search-and-index.toml#1`
`security-scan` | file_read > think > think | Scan source code for common security vulnerabilities and report findings | `src/ultron/skills/data/security-scan.toml#1`
`todo-from-notes` | file_read > think > think | Extract actionable todo items from unstructured notes | `src/ultron/skills/data/todo-from-notes.toml#1`
`topic-research` | memory_search > web_search > think > memory_store | Research a topic using web search, check memory for prior knowledge, and synthesize findings | `src/ultron/skills/data/topic-research.toml#1`
`translate-doc` | file_read > think > llm_call > think | Translate a document from one language to another while preserving formatting | `src/ultron/skills/data/translate-doc.toml#1`
`web-summarize` | http_request > think > think | Fetch a web page and summarize its content into key points | `src/ultron/skills/data/web-summarize.toml#1`
