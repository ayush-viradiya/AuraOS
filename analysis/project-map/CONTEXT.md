# AuraOS project context

Read this with the root AGENTS.md when continuing the AuraOS versus OpenUltron comparison. Ayush owns AuraOS. OpenUltron is a separate reference project by Nitish based on OpenJarvis. No port or rewrite was requested.

- Snapshot on 26 December 2026. AuraOS base c32e337 with 45 modified and 112 selected new files. OpenUltron f7d3dc4. Check git status in both roots and current source before making decisions. Neither repository was reset or committed.
- [Engineering review](README.md), [searchable file and function index](Explorer.html), [all registration groups and skill sequences](Catalog.md), [directory inventory](Folders.md), [dependencies](Requirements.md).
- AuraOS runtime lives in main.py, ui.py, gui/window.py, providers/engine_pipeline.py and core/live_session.py. Preserve the Qt signal boundary, worker execution, core.gemini fallback behavior and config_manager ownership. The live mode and configurable pipeline expose different capabilities.
- 90 declared names comprise 9 inline, 22 action and 59 plugin entries. For background research use core/tasks/. For bounded recoverable plans see core/mission_control.py and mission_plan.py. For reusable recipes see plugins/teach_demo.py. For plugin proposals see plugins/skill_lab.py. Memory spans memory/, hybrid_memory.py and project_memory.py.
- OpenUltron uses launcher.py → ultron_desktop.py → server/ultron_brain.py → optional server/pilot_mode.py under D:/OpenUltron/src/ultron. The desktop tool set is distinct from 65 framework tool registrations, 20 TOML skills and workflow orchestration. Android includes native Kotlin plugins and on-device inference. AuraOS uses ADB and a phone dashboard.
- Baseline conclusions are static. No production assistant was launched and no behavioral benchmark was run. The strongest differences are AuraOS live steering and task recovery versus OpenUltron independent mobile operation and framework breadth.
- For machine lookup the Explorer embeds JSON in script#snapshot. Each symbol tuple is [start line, qualified name, parameter names or kind, doc excerpt, syntactic calls, end line]. Each item is [registration type, name, line, arguments or implementation, excerpt]. Paths are relative to each project. SHA-256 identifies the indexed bytes. No credentials or runtime memory are needed for lookup.

## Supplementary review

Read [Review.md](Review.md) alongside the user-supplied [deep_analysis.md](deep_analysis.md). The plugin tiers are 29 core and 30 extra. Voice ownership reports recent observations with verified=False. Existing outcome.untrusted wrappers and sensitive-data redaction serve different purposes. Calendar is local. The scrcpy path caps output at 60 fps and has an ADB fallback. OpenUltron separates a 120-second pending draft from 15-second voice match freshness.
