# Review of deep_analysis.md

[Original analysis](deep_analysis.md) · [Baseline report](README.md) · [Source explorer](Explorer.html)

This supplement records findings from comparing the supplied document with the local code. The original document is preserved. The source review covered selected claims and implementation paths. It did not measure biometric reliability, graphics performance, live account behavior or end-to-end privacy.

## Corrections that change engineering decisions

| Claim | What the code supports |
|---|---|
| AuraOS confirms ownership by combining face and voice | core/voice_id.py:608 defines ownership_verdict. The direct calls found are in tests/test_voice_id.py. The actual ownership branch at plugins/voice_id.py:153–170 reports recent observations and explicitly returns verified=False. Face Lock and the optional speaker filter have separate roles. Never treat that status report as authorization. |
| AuraOS needs a new mechanism for labeling untrusted content | core/outcome.py:204 already defines untrusted(), and unwrap() at 252 serves human-facing output. Examples include actions/web_search.py:785, actions/browser_control.py:1540, actions/file_processor.py:1117, plugins/gmail.py:139, plugins/mcp_bridge.py:82 and core/tasks/web.py:189. The remaining question is coverage across every consumer. |
| OpenUltron protects every outgoing path | In src/ultron/server/ultron_brain.py:1158–1171, _run_tool redacts the returned string. ultron_safety.py:332–338 separately redacts logged arguments and results. This establishes the behavior of these paths. It does not establish coverage of every client, model prompt, attachment or framework agent. Redaction removes sensitive content. Untrusted markers tell the model how to interpret content. |
| 59 active AuraOS plugins, 33 core and 26 extra | Recounting literal PLUGIN dictionaries gives **29 core and 30 extra**. The 59 names agree with the catalog. core/plugin_loader.py:91,124 checks enablement. memory/config_manager.py:483 defaults to enabled. Local settings and successful imports determine availability. |
| 73 JarvisUI methods emit signals | ui.py contains 74 direct method definitions including the constructor. 34 contain a direct .emit() call. gui/window.py declares 37 signals. These count different things. Helpers can delegate indirectly. Use the documented player interface on workers. |
| OpenUltron has 32 registered channels and 806 tests | There are 30 literal ChannelRegistry decorators in src/. channels/imessage_daemon.py and slack_daemon.py supply additional daemon entry points. There are 806 files under tests/ including fixtures and support files, and 8,625 Python test_ definitions there. The repository contains 14 workflow files. These figures do not measure passing tests. |
| Spoken confirmation lasts 15 seconds | In server/ultron_brain.py the pending question lasts 120 seconds. With voice ID active, _unverified_spoken_reply checks a one-use owner match tied to the specific draft within 15 seconds. voice_id.py uses a configurable threshold with a default of 0.3. |
| AuraOS Calendar requires authorization | Correction to the baseline report. plugins/calendar.py:59–84 stores events locally. plugins/gmail.py:83–171 uses authenticated IMAP and SMTP over TLS. Dependency comments alone do not describe either plugin's actual behavior. |

## Details worth carrying forward

### AuraOS

- **Phone mirroring has two paths.** plugins/android_control.py:358 tries core/android_bridge.py:start_scrcpy, which passes a maximum frame rate of 60. The fallback gui/phone_mirror.py:184 polls screenshots through ADB. A frame-rate cap is not a performance measurement.
- **Audio capture can change source.** plugins/system_audio_copilot.py uses _pick_wasapi_loopback, _pick_capture_device and _audio_loop. The Windows path optionally imports pyaudiowpatch. Auto mode can use the microphone. Show the actual active source when interpreting transcripts.
- **Model ordering depends on the request.** core/gemini.py:168–184 puts LIVE first in the built-in FAST and SMART ladders. SEARCH needs grounding metadata and uses REST. Provider preferences and recorded audio can change routing at lines 817–846. The code establishes the intended order, not current provider quotas.
- **The visual response has a timing layer.** core/viseme.py:206–247 separates VisemeStream.feed_text from frames. core/windows_prefix.py:172 and core/live_session.py handle early input. plugins/live_operator.py separately supplies a read-only publishing preflight. A successful preflight does not upload a project.
- **Study and recall operate on different schedules.** plugins/ai_professor.py:79 implements SM-2 flashcard scheduling. plugins/laptop_rewind.py:27,94–107 limits the timeline to 1,500 rows. That retention limit does not govern chat history or saved project facts.
- **Windows storage and lifecycle.** core/secretstore.py selects user-scoped DPAPI on Windows. main.py:4059–4061 prewarms the app catalog and memory index. _exit_process at 4297 runs exit handlers before immediate process termination. When debugging missing saves, check when background writes finish.

### OpenUltron

- **Three distinct desktop surfaces.** The Python tray widget, the web HUD and the Rust Tauri shell have different startup paths. frontend/src/lib/neuralOrb.ts:349,443 defines a 230-node web and 96,000 default grains with WebGL2 requirements. frontend/public/sentinel/index.html provides a separate Three.js appearance. frontend/src-tauri/src/lib.rs contains tray and Ollama lifecycle code. Running the Windows launcher alone does not prove that the Tauri shell is active.
- **Speech has both network and local paths.** src/ultron/ultron_voice.py combines Edge speech with comb filtering, delayed doubling and ring modulation. ultron_desktop.py:542–559 contains local speech paths using eSpeak or Windows SAPI.
- **Android can do work without the PC.** In android/src-tauri/gen/android/app/src/main/java/com/ultron/phone, BrainPlugin.kt pins Gemma 4 E2B IT at 2,481,831,936 bytes, checks the download digest, tracks GPU failures and uses Android Keystore. CommandPlugin.kt separates direct actions from network lookup. Lessons.kt matches recorded actions to visible controls. PilotService.kt handles physical interruption. These are separate capabilities with different offline requirements.

## Revised priorities for AuraOS

1. Reuse outcome.untrusted and test that markers survive model-facing paths. Independently evaluate sensitive-data filtering at model and logging boundaries using synthetic fixtures.
2. Display the actual audio source, mirror backend and provider in diagnostics. These fallback paths can change behavior without changing the user's command.
3. Keep speaker and face observations separate from approval decisions. Preserve the explicit unverified result in user-facing summaries.
4. Use the Android command and lesson separation as a design reference if independent mobile operation becomes a goal. Keep the existing desktop-controlled ADB workflow available.

The original document's broad file total uses a different apparent scope. The explorer remains a snapshot of 336 AuraOS project files and 2,446 OpenUltron files, excluding generated environments, private settings and runtime data. This review did not inspect private configuration, signing keys or personal captures, or verify packaged extension freshness.
