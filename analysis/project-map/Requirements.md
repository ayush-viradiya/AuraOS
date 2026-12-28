# Dependency map

These are manifest requirements. They do not describe packages installed on this computer.

## AuraOS · requirements.txt

- `PyQt6>=6.6,<7`
- `sounddevice>=0.4,<1`
- `numpy>=1.24,<3`
- `google-genai>=2.8.0,<3`
- `httpx>=0.27,<1`
- `requests>=2.31,<3`
- `certifi>=2024.2.2`
- `beautifulsoup4>=4.12,<5`
- `playwright>=1.40,<2`
- `yt-dlp`
- `pyautogui`
- `pyperclip`
- `pillow>=10,<13`
- `opencv-python>=4.8,<5`
- `mss>=9,<11`
- `psutil>=5.9,<8`
- `send2trash`
- `python-pptx`
- `fastapi>=0.110,<1`
- `uvicorn[standard]>=0.27,<1`
- `cryptography>=42,<50`
- `python-multipart>=0.0.9,<1`
- `qrcode[pil]>=7,<9`
- `google-api-python-client`
- `google-auth-oauthlib`
- `tinytuya`
- `paho-mqtt`
- `openpyxl`
- `youtube-transcript-api`
- `pygetwindow`
- `comtypes;   sys_platform == "win32"`
- `pycaw;      sys_platform == "win32"`
- `win10toast; sys_platform == "win32"`
- `pywin32;    sys_platform == "win32"`
- `wmi;        sys_platform == "win32"`
- `pywinauto;  sys_platform == "win32"`
- `ddgs>=9,<10`
- `pdfplumber`
- `pypdf`
- `python-docx`
- `nvidia-ml-py`
- `sgp4`
- `babel>=2.14,<3`
- `av>=12`

## OpenUltron · Base

`aiohttp>=3.14.4`, `click>=8`, `croniter>=2.0`, `datasets>=5.0.1`, `ddgs>=9.11.4`, `httpx>=0.27`, `filelock>=4.2.1`, `fsspec>=2026.6.0`, `lxml>=6.1.0`, `multidict>=6.9.1`, `openai>=1.30`, `nvidia-ml-py>=12.560.30`, `posthog>=3.0`, `psutil>=5.9`, `python-telegram-bot>=22.8`, `rich>=13`, `pygments>=2.20.0`, `requests>=2.33.0`, `urllib3>=2.8.0`, `tomlkit>=0.12`, `tzdata>=2025.3`, `websockets>=15.0.1`

## OpenUltron · dev

`maturin>=1.12.6`, `pytest>=8`, `pytest-asyncio>=0.24`, `pytest-cov>=5`, `pytest-xdist>=3`, `respx>=0.22`, `ruff>=0.4`, `pre-commit>=3.0`

## OpenUltron · inference-mlx

`mlx-lm>=0.31.1; sys_platform == 'darwin'`

## OpenUltron · inference-vllm

`vllm>=0.32.0`

## OpenUltron · inference-cloud

`openai>=1.30`, `anthropic>=0.30`

## OpenUltron · inference-google

`google-genai>=1.0`

## OpenUltron · inference-litellm

`litellm==1.109.1`

## OpenUltron · inference-gemma

`pygemma>=0.1.3`

## OpenUltron · tools-search

`tavily-python>=0.3`, `ddgs>=9.11.4`

## OpenUltron · memory-faiss

`faiss-cpu>=1.7`, `sentence-transformers>=2.2`, `numpy>=1.24`

## OpenUltron · memory-colbert

`colbert-ai>=0.2`, `torch>=2.0`

## OpenUltron · memory-pdf

`pdfplumber>=0.10`

## OpenUltron · memory-bm25

`rank-bm25>=0.2.2`

## OpenUltron · server

`fastapi>=0.110`, `uvicorn>=0.30`, `pydantic>=2.0`, `python-multipart>=0.0.9`

## OpenUltron · desktop

`fastapi>=0.110`, `uvicorn>=0.30`, `pydantic>=2.0`, `python-multipart>=0.0.9`, `faster-whisper>=1.0`, `av>=11,<19`, `onnxruntime<1.24; sys_platform == 'darwin' and platform_machine == 'x86_64'`, `numpy>=1.24`, `sounddevice>=0.5`, `soundfile>=0.12`

## OpenUltron · voice

`kokoro>=0.9`, `soundfile>=0.12`, `sounddevice>=0.5`, `numpy>=1.24`

## OpenUltron · openhands

`openhands-sdk>=1.0; python_version >= '3.12'`

## OpenUltron · afm

`apple-fm-sdk>=0.2.1; sys_platform == 'darwin'`

## OpenUltron · gpu-metrics

`pynvml>=12.0`

## OpenUltron · energy-amd

`amdsmi>=6.1`

## OpenUltron · energy-apple

`zeus-apple-silicon>=1.1.0; sys_platform == 'darwin'`

## OpenUltron · energy-all

`pynvml>=12.0`, `amdsmi>=6.1`, `zeus-apple-silicon>=1.1.0; sys_platform == 'darwin'`

## OpenUltron · orchestrator-training

`torch>=2.0`, `transformers>=4.40`

## OpenUltron · learning-dspy

`dspy>=3.5.0`

## OpenUltron · learning-gepa

`gepa>=0.1`

## OpenUltron · channel-telegram

`python-telegram-bot>=21.0`

## OpenUltron · channel-discord

`discord.py>=2.3`

## OpenUltron · channel-slack

`slack-sdk>=3.27`

## OpenUltron · channel-line

`line-bot-sdk>=3.0`

## OpenUltron · channel-viber

`viberbot>=1.0`

## OpenUltron · channel-messenger

`pymessenger>=0.0.7`

## OpenUltron · channel-reddit

`praw>=7.0`

## OpenUltron · channel-mastodon

`Mastodon.py>=1.8`

## OpenUltron · channel-xmpp

`slixmpp>=1.8`

## OpenUltron · channel-rocketchat

`rocketchat-API>=1.30`

## OpenUltron · channel-zulip

`zulip>=0.9`

## OpenUltron · channel-twitter

`httpx>=0.27`

## OpenUltron · channel-twitch

`twitchio>=2.6`

## OpenUltron · channel-nostr

`pynostr>=0.6`

## OpenUltron · channel-twilio

`twilio>=9.0`

## OpenUltron · channel-gmail

`google-api-python-client>=2.0`, `google-auth-oauthlib>=1.0`, `google-auth-httplib2>=0.2`

## OpenUltron · browser

`playwright>=1.40`, `uiautomation>=2.0.20; sys_platform == 'win32'`

## OpenUltron · ultron-desktop

`pystray>=0.19`, `pillow>=10.0`, `openwakeword>=0.6`, `edge-tts>=7.0`, `icalendar>=6.0`, `recurring-ical-events>=3.0`

## OpenUltron · media

`openai>=1.30`

## OpenUltron · mining-pearl-vllm

`docker>=7.0`, `httpx>=0.27`

## OpenUltron · pdf

`pdfplumber>=0.10`

## OpenUltron · scheduler

`croniter>=2.0`

## OpenUltron · security-signing

`cryptography>=43`

## OpenUltron · sandbox-wasm

`wasmtime>=25`

## OpenUltron · sandbox-docker

`docker>=7.0`

## OpenUltron · dashboard

`textual>=0.80`

## OpenUltron · speech

`faster-whisper>=1.0`, `av>=11,<19`, `onnxruntime<1.24; sys_platform == 'darwin' and platform_machine == 'x86_64'`, `numpy>=1.24`, `sounddevice>=0.5`, `soundfile>=0.12`

## OpenUltron · speech-deepgram

`deepgram-sdk>=3.0`

## OpenUltron · eval-wandb

`wandb>=0.17`

## OpenUltron · eval-sheets

`gspread>=6.0`, `google-auth>=2.0`

## OpenUltron · mining-pearl-cpu



## OpenUltron · framework-comparison

`polars>=1.0`

## OpenUltron · docs

`mkdocs>=1.6`, `mkdocs-material>=9.5`, `mkdocstrings[python]>=0.25`, `mkdocs-gen-files>=0.5`, `mkdocs-literate-nav>=0.6`

## frontend/package.json · engines

`node >=22.22`, `npm >=11.19.0 <12`

## frontend/package.json · dependencies

`@base-ui/react ^1.9.0`, `@fontsource-variable/geist ^5.3.0`, `@tailwindcss/vite ^4.3.5`, `@tauri-apps/api ^2.12.4`, `@tauri-apps/plugin-autostart ^2`, `@tauri-apps/plugin-dialog ^2.8.4`, `@tauri-apps/plugin-global-shortcut ^2`, `@tauri-apps/plugin-notification ^2`, `@tauri-apps/plugin-process ^2`, `@tauri-apps/plugin-shell ^2`, `@tauri-apps/plugin-updater ^2`, `class-variance-authority ^0.7.1`, `clsx ^2.1.1`, `katex ^0.19.1`, `lucide-react ^1.70.0`, `motion ^13.4.4`, `posthog-js ^1.447.3`, `react ^19.3.1`, `react-dom ^19.3.1`, `react-markdown ^10.1.0`, `react-router ^8.5.1`, `recharts ^3.10.1`, `rehype-highlight ^7.0.2`, `rehype-katex ^7.0.1`, `remark-gfm ^4.0.1`, `remark-math ^6.0.0`, `sonner ^2.0.8`, `tailwind-merge ^3.7.0`, `tailwindcss ^4.3.3`, `tw-animate-css ^1.4.0`, `zustand ^5.1.0`

## frontend/package.json · devDependencies

`@tauri-apps/cli ^2.12.4`, `@types/react ^19.3.0`, `@types/react-dom ^19.3.0`, `@vitejs/plugin-react ^6.3.0`, `typescript ~7.0.2`, `vite ^8.4.4`, `vite-plugin-pwa ^2.0.0`, `vitest ^5.1.0`

## android/src-tauri/Cargo.toml

tauri

## examples/cross_device_travel/Cargo.toml

serde, serde_json

## frontend/src-tauri/Cargo.toml

reqwest, serde, serde_json, tauri, tauri-plugin-autostart, tauri-plugin-dialog, tauri-plugin-global-shortcut, tauri-plugin-notification, tauri-plugin-process, tauri-plugin-shell, tauri-plugin-single-instance, tauri-plugin-updater, tokio, toml_edit

## rust/Cargo.toml

async-trait, ed25519-dalek, fnmatch-regex, futures, meval, once_cell, parking_lot, pyo3, rand, regex, reqwest, rig-core, rusqlite, schemars, serde, serde_json, sha2, thiserror, time, tokio, tokio-stream, toml, tracing, url, uuid

## rust/crates/ultron-a2a/Cargo.toml

openjarvis-core, serde, serde_json, uuid

## rust/crates/ultron-agents/Cargo.toml

async-trait, once_cell, openjarvis-core, openjarvis-engine, openjarvis-tools, parking_lot, regex, rig-core, serde, serde_json, sha2, thiserror, tokio, tracing

## rust/crates/ultron-core/Cargo.toml

once_cell, parking_lot, regex, serde, serde_json, thiserror, toml, tracing, uuid

## rust/crates/ultron-engine/Cargo.toml

async-trait, futures, once_cell, openjarvis-core, reqwest, rig-core, schemars, serde, serde_json, thiserror, tokio, tokio-stream, tracing

## rust/crates/ultron-learning/Cargo.toml

once_cell, openjarvis-core, openjarvis-traces, parking_lot, rand, regex, rusqlite, serde, serde_json, thiserror, tracing, uuid

## rust/crates/ultron-mcp/Cargo.toml

openjarvis-core, openjarvis-tools, serde, serde_json, thiserror, tokio, tracing

## rust/crates/ultron-python/Cargo.toml

once_cell, openjarvis-a2a, openjarvis-agents, openjarvis-core, openjarvis-engine, openjarvis-learning, openjarvis-mcp, openjarvis-recipes, openjarvis-scheduler, openjarvis-security, openjarvis-sessions, openjarvis-skills, openjarvis-telemetry, openjarvis-templates, openjarvis-tools, openjarvis-traces, openjarvis-workflow, parking_lot, pyo3, serde, serde_json, tokio

## rust/crates/ultron-recipes/Cargo.toml

openjarvis-core, serde, serde_json, toml

## rust/crates/ultron-scheduler/Cargo.toml

openjarvis-core, rusqlite, serde, serde_json, time, uuid

## rust/crates/ultron-security/Cargo.toml

async-trait, futures, once_cell, openjarvis-core, openjarvis-engine, parking_lot, regex, rusqlite, serde, serde_json, sha2, thiserror, tokio-stream, tracing, url

## rust/crates/ultron-sessions/Cargo.toml

openjarvis-core, rusqlite, serde, serde_json, uuid

## rust/crates/ultron-skills/Cargo.toml

ed25519-dalek, openjarvis-core, serde, serde_json, toml

## rust/crates/ultron-telemetry/Cargo.toml

async-trait, futures, openjarvis-core, openjarvis-engine, parking_lot, rusqlite, serde, serde_json, thiserror, tokio-stream, tracing

## rust/crates/ultron-templates/Cargo.toml

openjarvis-core, serde, serde_json, toml

## rust/crates/ultron-tools/Cargo.toml

meval, once_cell, openjarvis-core, openjarvis-engine, openjarvis-security, parking_lot, regex, reqwest, rig-core, rusqlite, schemars, serde, serde_json, sha2, thiserror, tokio, tracing, uuid

## rust/crates/ultron-traces/Cargo.toml

openjarvis-core, parking_lot, rusqlite, serde, serde_json, thiserror, tracing

## rust/crates/ultron-workflow/Cargo.toml

openjarvis-core, serde, serde_json, toml
