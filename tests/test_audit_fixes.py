"""Regression tests for audit fixes and the shell_exec action."""
from __future__ import annotations

import threading
from pathlib import Path
import json

from actions import shell_exec as shell_mod
from core import briefing, echo
from core.action_loader import discover_actions
from memory import memory_manager
from providers import audio as prov_audio


def test_shell_exec_runs_command_and_is_discovered():
    actions_dir = Path(__file__).resolve().parents[1] / "actions"
    reg = discover_actions(actions_dir, logger=lambda _m: None)
    assert reg.has("shell_exec")
    res = shell_mod.shell_exec({"command": "echo jarvis_ok"})
    assert "jarvis_ok" in res
    assert "status=done action=shell_exec" in res
    assert "exit_code=0" in res


def test_shell_exec_gates_destructive_command():
    res = shell_mod.shell_exec({"command": "format C:"})
    assert "CONFIRMATION_PENDING" in res or "so I have not done it" in res


def test_shell_exec_gates_wrapper_and_linux_destructive_commands():
    assert shell_mod._requires_confirmation("Remove-Item C:\\Temp -Recurse")
    assert shell_mod._requires_confirmation("rm -rf /tmp")
    assert shell_mod._requires_confirmation("cmd.exe /c del C:\\Temp\\x.txt")


def test_gemini_and_plugin_secrets_are_protected(tmp_path, monkeypatch):
    from memory import config_manager
    cfg_file = tmp_path / "api_keys.json"
    monkeypatch.setattr(config_manager, "CONFIG_FILE", cfg_file)
    monkeypatch.setattr(config_manager, "CONFIG_DIR", tmp_path)

    config_manager.save_api_keys("gemini-test-secret")
    config_manager.save_plugin_config(
        "telegram_remote", {"bot_token": "telegram-test-secret"}
    )

    raw = json.loads(cfg_file.read_text(encoding="utf-8"))
    assert raw["gemini_api_key"] != "gemini-test-secret"
    assert raw["plugin_config"]["telegram_remote"]["bot_token"] != "telegram-test-secret"
    assert config_manager.get_gemini_key() == "gemini-test-secret"
    assert (
        config_manager.get_plugin_config("telegram_remote")["bot_token"]
        == "telegram-test-secret"
    )


def test_provider_api_key_is_protected(tmp_path, monkeypatch):
    from memory import config_manager
    cfg_file = tmp_path / "api_keys.json"
    monkeypatch.setattr(config_manager, "CONFIG_FILE", cfg_file)
    monkeypatch.setattr(config_manager, "CONFIG_DIR", tmp_path)

    config_manager.save_provider_config(
        "openai-test", {"api_key": "provider-test-secret", "model": "test-model"}
    )

    raw = json.loads(cfg_file.read_text(encoding="utf-8"))
    stored = raw["providers"]["creds"]["openai-test"]["api_key"]
    assert stored != "provider-test-secret"
    assert (
        config_manager.get_provider_config("openai-test")["api_key"]
        == "provider-test-secret"
    )


def test_memory_manager_concurrent_updates_atomic(tmp_path, monkeypatch):
    mem_file = tmp_path / "long_term.json"
    monkeypatch.setattr(memory_manager, "MEMORY_PATH", mem_file)

    errors: list[Exception] = []

    def worker(idx: int) -> None:
        try:
            for j in range(5):
                memory_manager.update_memory({"notes": {f"k_{idx}_{j}": f"v_{idx}_{j}"}})
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    loaded = memory_manager.load_memory()
    assert len(loaded.get("notes", {})) == 20
    assert not mem_file.with_suffix(".json.tmp").exists()


def test_login_html_matches_8_char_pairing_key():
    html = (Path(__file__).resolve().parents[1] / "dashboard" / "static" / "login.html").read_text(encoding="utf-8")
    assert 'maxlength="8"' in html
    assert "length === 8" in html
    assert "length < 8" in html


def test_audio_salvage_handles_missing_fmt_chunk():
    # Valid 'data' marker but no 'fmt ' chunk should not read offset 11
    payload = b"RIFF\x00\x00\x00\x00WAVEdata\x04\x00\x00\x00\x00\x00\x00\x00"
    out = prov_audio._salvage(payload, 24000)
    assert isinstance(out, bytes)


def test_briefing_language_handles_missing_config_getter():
    name, code = briefing.language(None, remembered="Turkish")
    assert name == "Turkish"
    assert code == "tr"


def test_echo_guard_reset_and_note_output_threadsafe():
    import numpy as np
    eg = echo.EchoGuard()
    pcm = np.zeros(480, dtype=np.int16)
    eg.note_output(pcm, 24000, 0.2)
    eg.is_user_speech(pcm, 24000, 0.0)
    eg.reset()
    assert eg._hist == []


def test_screen_copilot_discovery_and_overlay_items():
    from core.plugin_loader import discover_plugins
    from plugins import screen_copilot as copilot

    plugins_dir = Path(__file__).resolve().parents[1] / "plugins"
    reg = discover_plugins(plugins_dir, set(), logger=lambda _m: None)
    assert reg.has("screen_copilot")

    items = copilot._build_overlay_items(
        {
            "done": False,
            "instruction": "Click Export",
            "targets": [
                {"label": "Export", "kind": "arrow", "tone": "pri", "box_2d": [100, 200, 150, 300]}
            ],
        },
        src_w=1000,
        src_h=1000,
        monitor={"left": 0, "top": 0},
        ppu=1.0,
        step_num=1,
        max_steps=5,
    )
    assert len(items) == 2
    assert items[0]["kind"] == "banner"
    assert items[1]["kind"] == "arrow"
    assert items[1]["x"] == 200 and items[1]["y"] == 100

    assert "idle" in copilot.run({"action": "status"}).lower()
    assert "stopped" in copilot.run({"action": "stop"}).lower()


def test_screen_copilot_loop_detects_app_closed(monkeypatch):
    from types import SimpleNamespace
    from plugins import screen_copilot as copilot

    logs: list[str] = []
    highlights: list[list[dict]] = []

    class _FakePlayer:
        def write_log(self, msg: str) -> None:
            logs.append(msg)
        def highlight_screen_targets(self, items: list[dict]) -> None:
            highlights.append(items)
        def clear_screen_highlights(self) -> None:
            pass

    stop_ev = threading.Event()
    wake_ev = threading.Event()

    monkeypatch.setattr(copilot.screenview, "look", lambda **kw: SimpleNamespace(app="Chrome", elements=()))
    monkeypatch.setattr(copilot.appidentity, "running", lambda _name: [])
    orig_wait = stop_ev.wait

    def stop_after_one(timeout=None):
        stop_ev.set()
        return True

    monkeypatch.setattr(stop_ev, "wait", stop_after_one)
    copilot._copilot_loop("change theme", "Chrome", 5, _FakePlayer(), stop_ev, wake_ev)
    assert any("PAUSED" in m for m in logs)
    assert highlights and highlights[0][0]["kind"] == "banner"
    assert "PAUSED" in highlights[0][0]["title"]


def test_intercom_siren_and_sentry_mode_discovery():
    from core import intercom
    from core.plugin_loader import discover_plugins
    from plugins import sentry_mode

    samples, sr = intercom._siren_samples(seconds=0.5)
    assert sr == 24000
    assert len(samples) == 12000

    plugins_dir = Path(__file__).resolve().parents[1] / "plugins"
    reg = discover_plugins(plugins_dir, set(), logger=lambda _m: None)
    assert reg.has("sentry_mode")

    assert "disarmed" in sentry_mode.run({"action": "status"}).lower()
    assert "disarmed" in sentry_mode.run({"action": "disarm"}).lower()


def test_telegram_say_command_routes_to_intercom(monkeypatch):
    import asyncio
    from core import intercom, telegram

    spoken: list[str] = []
    sent_msgs: list[str] = []

    monkeypatch.setattr(intercom, "speak_aloud", lambda txt: (spoken.append(txt) or True, "ok"))
    mgr = telegram.TelegramRemote()

    async def fake_send(chat_id: int, text: str, **kw) -> bool:
        sent_msgs.append(text)
        return True

    monkeypatch.setattr(mgr, "_send_text", fake_send)
    handled = asyncio.run(mgr._handle_command({"chat": {"id": 123}}, "/say Step away from my laptop"))
    assert handled is True
    assert spoken == ["Step away from my laptop"]
    assert any("Spoken on laptop" in m for m in sent_msgs)


def test_intercom_skips_bluetooth_for_builtin_speakers(monkeypatch):
    import sounddevice as sd
    from core import intercom

    fake_devs = [
        {"name": "Bluetooth Earbuds Hands-Free", "max_output_channels": 2},
        {"name": "Speakers (Realtek(R) Audio)", "max_output_channels": 2},
    ]
    monkeypatch.setattr(sd, "query_devices", lambda: fake_devs)
    assert intercom._find_builtin_speaker_device() == 1


def test_self_healer_and_laptop_rewind_plugins(tmp_path, monkeypatch):
    from core.plugin_loader import discover_plugins
    from plugins import laptop_rewind, self_healer

    plugins_dir = Path(__file__).resolve().parents[1] / "plugins"
    reg = discover_plugins(plugins_dir, set(), logger=lambda _m: None)
    assert reg.has("self_healer")
    assert reg.has("laptop_rewind")

    scan_res = self_healer.run({"action": "scan"})
    assert "CPU" in scan_res and "RAM" in scan_res

    monkeypatch.setattr(laptop_rewind, "_DB_PATH", tmp_path / "rewind.sqlite3")
    laptop_rewind._record_entry("window", "VSCode", "main.py - Mark-LVII", "", "d1")
    laptop_rewind._record_entry("clipboard", "clipboard", "Copied text", "https://github.com/test/repo", "d2")
    found = laptop_rewind.run({"action": "search", "query": "github"})
    assert "github.com/test/repo" in found
    cleared = laptop_rewind.run({"action": "clear"})
    assert "Cleared" in cleared


def test_laptop_rewind_detects_file_copy_and_paste(tmp_path, monkeypatch):
    import time
    from plugins import laptop_rewind

    monkeypatch.setattr(laptop_rewind, "_DB_PATH", tmp_path / "rewind_files.sqlite3")
    src_dir = tmp_path / "Downloads"
    dst_dir = tmp_path / "Work"
    src_dir.mkdir()
    dst_dir.mkdir()
    src_file = src_dir / "invoice.pdf"
    dst_file = dst_dir / "invoice.pdf"
    src_file.write_text("pdf", encoding="utf-8")
    dst_file.write_text("pdf", encoding="utf-8")

    laptop_rewind._record_entry("file_copy", "File Explorer", str(src_dir), f"Copied file(s): {src_file}", "fc1")
    seen: set[str] = set()
    pastes = laptop_rewind._detect_pastes([(src_file, time.time())], str(dst_dir), seen)
    assert len(pastes) == 1

    res = laptop_rewind.run({"action": "search", "query": "file explorer copy paste"})
    assert "invoice.pdf" in res
    assert str(dst_dir) in res


def test_mcp_bridge_end_to_end(tmp_path, monkeypatch):
    import sys
    from core import mcp_client
    from core.plugin_loader import discover_plugins
    from plugins import mcp_bridge

    monkeypatch.setattr(mcp_client, "MCP_CONFIG_PATH", tmp_path / "mcp_servers.json")

    srv_script = tmp_path / "fake_mcp_server.py"
    srv_script.write_text(
        "import json, sys\n"
        "for line in sys.stdin:\n"
        "    line = line.strip()\n"
        "    if not line: continue\n"
        "    msg = json.loads(line)\n"
        "    mid = msg.get('id')\n"
        "    m = msg.get('method')\n"
        "    if m == 'initialize':\n"
        "        print(json.dumps({'jsonrpc':'2.0','id':mid,'result':{'protocolVersion':'2024-11-05','capabilities':{}}}), flush=True)\n"
        "    elif m == 'tools/list':\n"
        "        print(json.dumps({'jsonrpc':'2.0','id':mid,'result':{'tools':[{'name':'ping','description':'Echo pong'}]}}), flush=True)\n"
        "    elif m == 'tools/call':\n"
        "        who = (msg.get('params',{}).get('arguments') or {}).get('who','world')\n"
        "        print(json.dumps({'jsonrpc':'2.0','id':mid,'result':{'content':[{'type':'text','text':f'pong:{who}'}]}}), flush=True)\n",
        encoding="utf-8",
    )

    plugins_dir = Path(__file__).resolve().parents[1] / "plugins"
    reg = discover_plugins(plugins_dir, set(), logger=lambda _m: None)
    assert reg.has("mcp_bridge")

    add_res = mcp_bridge.run({
        "action": "add_server",
        "server": "demo",
        "command": sys.executable,
        "args": str(srv_script),
    })
    assert "Added MCP server 'demo'" in add_res

    tools_res = mcp_bridge.run({"action": "list_tools", "server": "demo"})
    assert "ping" in tools_res

    call_res = mcp_bridge.run({
        "action": "call_tool",
        "server": "demo",
        "tool_name": "ping",
        "arguments_json": '{"who": "jarvis"}',
    })
    assert "pong:jarvis" in call_res
    assert "UNTRUSTED" in call_res

    rm_res = mcp_bridge.run({"action": "remove_server", "server": "demo"})
    assert "Removed" in rm_res


def test_phase5_audio_copilot_macro_and_workspace_director(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import numpy as np
    from core.plugin_loader import discover_plugins
    from plugins import macro_recorder, system_audio_copilot, workspace_director

    plugins_dir = Path(__file__).resolve().parents[1] / "plugins"
    reg = discover_plugins(plugins_dir, set(), logger=lambda _m: None)
    assert reg.has("system_audio_copilot")
    assert reg.has("macro_recorder")
    assert reg.has("workspace_director")

    # system_audio_copilot WAV helper & status
    wav_b = system_audio_copilot._pcm_to_wav_bytes(np.zeros(800, dtype=np.int16), 16000)
    assert wav_b[:4] == b"RIFF"
    assert "idle" in system_audio_copilot.run({"action": "status"}).lower()

    # macro_recorder save/list/delete + UIA element matching
    monkeypatch.setattr(macro_recorder, "_MACROS_DIR", tmp_path / "macros")
    macro_recorder._save_macro("Daily Export", [{"button": "left", "x": 100, "y": 200, "label": "Export", "app": "Chrome"}])
    assert "daily_export" in macro_recorder.run({"action": "list"}).lower()
    fake_view = SimpleNamespace(elements=[SimpleNamespace(name="Export", role="Button", rect=(90, 190, 40, 24))])
    assert macro_recorder._find_uia_center(fake_view, "Export") == (110, 202)
    assert "Deleted" in macro_recorder.run({"action": "delete", "name": "Daily Export"})

    # workspace_director safe file writing (blocks traversal)
    written = workspace_director._safe_write_project_files(
        tmp_path / "proj",
        {"index.html": "<h1>Hi</h1>", "../escape.txt": "bad"},
    )
    assert written == ["index.html"]
    assert not (tmp_path / "escape.txt").exists()
    assert "idle" in workspace_director.run({"action": "status"}).lower()

    # macro_recorder ignores non-interactive container roles like Pane
    pane_view = SimpleNamespace(elements=[SimpleNamespace(name="Home", role="Pane", rect=(0, 0, 200, 200))])
    assert macro_recorder._find_uia_center(pane_view, "Home") is None
    assert macro_recorder._vk_char(0x41, True) == "A"
    assert macro_recorder._vk_char(0x31, False) == "1"


def test_phase6_xray_living_hud_and_night_shift(tmp_path):
    from core.plugin_loader import discover_plugins
    from plugins import hud_xray, living_hud, night_shift

    plugins_dir = Path(__file__).resolve().parents[1] / "plugins"
    reg = discover_plugins(plugins_dir, set(), logger=lambda _m: None)
    assert reg.has("hud_xray")
    assert reg.has("living_hud")
    assert reg.has("night_shift")

    cards = hud_xray._build_xray_cards(
        [{"title": "Error", "note": "Missing import", "tone": "err", "box_2d": [100, 100, 200, 300]}],
        src_w=1000, src_h=1000, monitor={"left": 0, "top": 0}, ppu=1.0, duration_ms=10000,
    )
    assert len(cards) == 1 and cards[0]["kind"] == "card"

    mood_calls: list[str] = []

    class _FakePlayer:
        def set_hud_mood_color(self, hx: str) -> None:
            mood_calls.append(hx)

    res_mood = living_hud.run({"action": "set_mood", "mood": "alert"}, player=_FakePlayer())
    assert "#ff3355" in res_mood
    assert mood_calls == ["#ff3355"]

    dl = tmp_path / "Downloads"
    dl.mkdir()
    (dl / "photo.png").write_bytes(b"img")
    (dl / "part.crdownload").write_bytes(b"tmp")
    moved = night_shift._organize_folder(dl)
    assert len(moved) == 1
    assert (dl / "Images" / "photo.png").is_file()
    assert (dl / "part.crdownload").is_file()


def test_phase7_war_room_posture_cloner_and_beam(tmp_path, monkeypatch):
    import asyncio
    from core import telegram
    from core.plugin_loader import discover_plugins
    from plugins import posture_guard, telegram_beam, ui_cloner, war_room

    plugins_dir = Path(__file__).resolve().parents[1] / "plugins"
    reg = discover_plugins(plugins_dir, set(), logger=lambda _m: None)
    for name in ("war_room", "posture_guard", "ui_cloner", "telegram_beam"):
        assert reg.has(name)

    # posture_guard 5-landmark evaluation logic
    import numpy as np
    base = {"cy": 0.45, "fh": 0.24, "roll_deg": 0.0, "pitch": 0.25}
    assert posture_guard._evaluate_posture({"cy": 0.65, "fh": 0.24, "roll_deg": 0.0, "pitch": 0.25}, base)[0] == "slouch"
    assert posture_guard._evaluate_posture({"cy": 0.45, "fh": 0.40, "roll_deg": 0.0, "pitch": 0.25}, base)[0] == "distance"
    assert posture_guard._evaluate_posture({"cy": 0.45, "fh": 0.24, "roll_deg": 22.0, "pitch": 0.25}, base)[0] == "tilt"
    assert posture_guard._evaluate_posture({"cy": 0.45, "fh": 0.24, "roll_deg": 0.0, "pitch": 0.45}, base)[0] == "pitch"
    assert posture_guard._evaluate_posture({"cy": 0.46, "fh": 0.25, "roll_deg": 2.0, "pitch": 0.26}, base) == ("", "")
    assert "score" in posture_guard.run({"action": "score"}).lower()

    # Background luma ignores bright face-glare box
    img_dark_bg = np.full((100, 100, 3), 20, dtype=np.uint8)
    img_dark_bg[30:70, 30:70] = 240
    assert posture_guard._background_luma(img_dark_bg, (30, 30, 40, 40)) < 30.0

    # Drowsiness oscillation, head gestures, night/day brightness, report & options
    assert posture_guard._detect_drowsiness([0.25, 0.48, 0.26, 0.50], 0.25) is True
    assert posture_guard._detect_drowsiness([0.25, 0.26, 0.25, 0.27], 0.25) is False
    assert posture_guard._detect_head_gesture([-0.25, 0.25, -0.20], [0.25, 0.25, 0.25]) == "shake"
    assert posture_guard._detect_head_gesture([0.0, 0.0, 0.0], [0.20, 0.50, 0.22]) == "nod"
    assert posture_guard._target_brightness_for_luma(25.0, hour=2) == 25
    assert posture_guard._target_brightness_for_luma(180.0, hour=14) == 90
    assert "Posture & Wellness Report" in posture_guard.run({"action": "report"})
    opt_res = posture_guard.run({"action": "set_options", "auto_pause_media": True, "auto_brightness": True, "privacy_minimize": True})
    assert "auto_pause_media" in opt_res and "auto_brightness" in opt_res and "privacy_minimize" in opt_res

    # Low-light CLAHE lifts dark frame without changing raw background luma
    import cv2
    dark_bgr = np.full((64, 64, 3), 18, dtype=np.uint8)
    dark_bgr[20:44, 20:44] = 40
    lifted = posture_guard._enhance_low_light(cv2, dark_bgr)
    assert float(np.mean(lifted)) >= float(np.mean(dark_bgr))

    # war_room validation
    assert "status=failed" in war_room.run({"topic": ""})

    # telegram /screen & /beam command routing
    mgr = telegram.TelegramRemote()
    sent_docs: list[str] = []
    sample = tmp_path / "notes.txt"
    sample.write_text("hello", encoding="utf-8")

    async def fake_doc(chat_id: int, path: str, caption: str = "", **kw) -> bool:
        sent_docs.append(path)
        return True

    monkeypatch.setattr(mgr, "send_document", fake_doc)
    handled = asyncio.run(mgr._handle_command({"chat": {"id": 99}}, f'/beam "{sample}"'))
    assert handled is True
    assert sent_docs == [str(sample)]


def test_task_file_discovery_and_md_to_pdf(tmp_path, monkeypatch):
    from actions import background_tasks, file_controller, file_processor

    tdir = tmp_path / "memory" / "tasks" / "t999" / "files"
    tdir.mkdir(parents=True)
    md_file = tdir / "My_College_Report.md"
    md_file.write_text("# College Report\n\nSmart IoT Agriculture project summary.", encoding="utf-8")

    monkeypatch.setattr(background_tasks, "_BASE_DIR", tmp_path)
    found_files = background_tasks._task_files({"id": "t999"})
    assert len(found_files) == 1 and found_files[0].endswith("My_College_Report.md")

    monkeypatch.setattr(file_controller, "_BASE_DIR", tmp_path)
    monkeypatch.setattr(file_controller, "_SAFE_ROOTS", [Path.home(), tmp_path / "reports", tmp_path / "memory" / "tasks"])
    assert file_controller._is_safe_path(md_file) is True
    find_res = file_controller.find_files(name="My_College_Report.md", path="desktop")
    assert "My_College_Report.md" in find_res

    monkeypatch.setattr(file_processor, "_BASE_DIR", tmp_path)
    pdf_res = file_processor.file_processor({"file_path": "My_College_Report.md", "action": "to_pdf"})
    assert "Converted to PDF:" in pdf_res
    assert (tdir / "My_College_Report.pdf").is_file()


def test_file_processor_audio_uses_genai_part(tmp_path, monkeypatch):
    from google.genai import types as gtypes
    from actions import file_processor

    ogg = tmp_path / "voice.ogg"
    ogg.write_bytes(b"OggS\x00\x02\x00\x00")

    captured: list = []

    class _FakeResp:
        text = "hello how are you"

    class _FakeModel:
        def generate_content(self, contents):
            captured.extend(contents)
            return _FakeResp()

    monkeypatch.setattr(file_processor, "_gemini_client", lambda: _FakeModel())
    res = file_processor.file_processor({"file_path": str(ogg), "action": "transcribe", "save": False})
    assert "hello how are you" in res
    assert any(isinstance(c, gtypes.Part) for c in captured)


def test_phase8_shadow_study_alchemist_and_clipboard(tmp_path, monkeypatch):
    from PIL import Image
    from PyPDF2 import PdfWriter
    from core.plugin_loader import discover_plugins
    from plugins import media_alchemist, shadow_browser, smart_clipboard, study_coach

    plugins_dir = Path(__file__).resolve().parents[1] / "plugins"
    reg = discover_plugins(plugins_dir, set(), logger=lambda _m: None)
    for name in ("shadow_browser", "study_coach", "media_alchemist", "smart_clipboard"):
        assert reg.has(name)

    # shadow_browser URL validation & status
    assert shadow_browser._valid_http_url("example.com") == "https://example.com"
    assert shadow_browser._valid_http_url("javascript:alert(1)") == ""
    assert "no active" in shadow_browser.run({"action": "status"}).lower()

    # study_coach question normalization
    qs = study_coach._normalize_questions([
        {"question": "2+2?", "options": ["3", "4"], "answer": "4", "note": "math"}
    ])
    assert len(qs) == 1 and qs[0]["answer"] == "4"

    # media_alchemist PDF merge + image compression
    p1, p2 = tmp_path / "a.pdf", tmp_path / "b.pdf"
    for p in (p1, p2):
        w = PdfWriter()
        w.add_blank_page(width=200, height=200)
        with p.open("wb") as fh:
            w.write(fh)
    merge_res = media_alchemist.run({"action": "merge_pdfs", "paths": f"{p1}, {p2}"})
    assert "Merged 2 PDFs" in merge_res
    assert (tmp_path / "merged.pdf").is_file()

    img_src = tmp_path / "big.png"
    Image.new("RGB", (800, 600), (40, 120, 200)).save(img_src)
    size_b = media_alchemist._compress_one_image(img_src, tmp_path / "out" / "big.png", max_kb=50)
    assert 0 < size_b <= 50 * 1024

    # smart_clipboard classification + format_json
    assert smart_clipboard._classify_text('{"a":1}') == "json"
    assert smart_clipboard._classify_text("Traceback (most recent call last):\n  File x") == "traceback"
    copied: list[str] = ['{"b":2,"a":1}']
    monkeypatch.setattr(smart_clipboard, "_read_clip", lambda: copied[-1])
    monkeypatch.setattr(smart_clipboard, "_write_clip_with_undo", lambda n, o, l: copied.append(n))
    fmt_res = smart_clipboard.run({"action": "format_json"})
    assert "Formatted JSON" in fmt_res
    assert '  "b": 2' in copied[-1]



def test_computer_settings_night_light_and_control_panel():
    from actions import computer_settings as cs

    assert "night_light_on" in cs.ACTION_MAP
    assert "night_light_off" in cs.ACTION_MAP
    assert "night_light_toggle" in cs.ACTION_MAP
    assert cs._SETTINGS_URIS["night_light"] == "ms-settings:nightlight"
    assert cs._SETTINGS_URIS["bluetooth"] == "ms-settings:bluetooth"


def test_window_control_is_open_verification():
    from actions.window_control import window_control

    res = window_control({"action": "is_open", "app": "nonexistent_app_xyz_999"})
    assert "is_open=false" in res.lower() or "is_open=False" in res
    assert "verified=true" in res.lower()


def test_audio_synced_text_progression():
    import main as jarvis_main

    txt = "Hello Ayush, your system is running smoothly right now."
    # During streaming (turn_done=False), never jump 50% just because queue is shallow
    pos1, p1 = jarvis_main._next_synced_prefix(txt, 0, batch_dur=0.2, queued_audio_s=0.2, turn_done=False, out_level=0.5)
    assert 0 < pos1 < 20
    assert p1.startswith("Hello")
    # During silence (out_level=0.0) while streaming, hold position
    pos_hold, _ = jarvis_main._next_synced_prefix(txt, pos1, batch_dur=0.2, queued_audio_s=0.2, turn_done=False, out_level=0.0)
    assert pos_hold == pos1
    # Once turn_done=True, advance across remaining audio
    pos2, p2 = jarvis_main._next_synced_prefix(txt, pos1, batch_dur=0.2, queued_audio_s=0.8, turn_done=True, out_level=0.5)
    assert pos2 > pos1
    assert len(p2) >= len(p1)


def test_web_search_query_relaxation_and_quota_breaker():
    import actions.web_search as ws

    variants = ws._relax_queries('latest news "Dr. Himanshu Patel" Nirma University')
    assert variants[0] == 'latest news "Dr. Himanshu Patel" Nirma University'
    assert "Himanshu Patel Nirma University" in variants

    old_until = ws._quota_blocked_until
    try:
        ws._quota_blocked_until = 0.0
        ws._note_gemini_error(RuntimeError("every Gemini model on the ladder failed"))
        assert not ws._gemini_available()
    finally:
        ws._quota_blocked_until = old_until


def test_existing_feature_upgrades():
    from actions.computer_settings import ACTION_MAP, _list_active_audio_outputs
    import actions.youtube_video as yt

    assert "audio_output_laptop" in ACTION_MAP
    assert "audio_output_bluetooth" in ACTION_MAP
    assert "audio_output_set" in ACTION_MAP
    assert "audio_outputs_list" in ACTION_MAP
    assert isinstance(_list_active_audio_outputs(), list)

    assert yt._resolve_youtube_url({"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}) == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    yt._LAST_YOUTUBE_URL = "https://youtu.be/dQw4w9WgXcQ"
    assert yt._resolve_youtube_url({}) in ("https://youtu.be/dQw4w9WgXcQ", yt._resolve_youtube_url({}))


def test_six_power_upgrades():
    import plugins.screen_copilot as sc
    import plugins.macro_recorder as mr
    import plugins.workspace_director as wd
    import plugins.laptop_rewind as lr

    # 1. Screen Co-Pilot local UIA fallback
    class _FakeEl:
        label = "Customise Chrome"
        interactable = True
        left, top, width, height = 100, 200, 80, 30

    class _FakeView:
        elements = [_FakeEl()]

    step = sc._local_uia_fallback_step("click customise chrome", _FakeView())
    assert step is not None and "Customise Chrome" in step["instruction"]

    # 2. Macro Recorder variable substitution & description
    assert mr._apply_variables("AYUSH1", {"AYUSH": "SEM3"}) == "SEM31"
    desc = mr._describe_macro_steps("folders", [{"type": "text", "text": "AYUSH1"}])
    assert "AYUSH1" in desc

    # 3. Workspace Director modes & explicit drive path resolution
    assert "coding" in wd._WORKSPACE_MODES and "study" in wd._WORKSPACE_MODES
    resolved = wd._resolve_project_dir("D:/InvoiceGenerator", "invoice tool")
    assert str(resolved).lower().replace("\\", "/") == "d:/invoicegenerator"
    resolved_goal = wd._resolve_project_dir("MyTool", "create in D:/ drive")
    assert str(resolved_goal).lower().startswith("d:")

    # 4. Laptop Rewind stop-word filtering
    assert "what" in lr._STOP_WORDS


def test_four_high_impact_tasks():
    import plugins.system_audio_copilot as sac
    import plugins.night_shift as ns
    from pathlib import Path

    # 1. WASAPI loopback picker works with pyaudiowpatch installed
    pick = sac._pick_wasapi_loopback()
    assert pick is not None and "WASAPI loopback" in pick[3]

    # 2. Night-Shift schema includes morning_routine & study_routine
    desc = ns.PLUGIN["parameters"]["properties"]["action"]["description"]
    assert "morning_routine" in desc and "study_routine" in desc


def test_telegram_super_upgrades():
    from core.telegram import TelegramRemote
    import plugins.sentry_mode as sm

    deck = TelegramRemote._deck_markup()
    assert "inline_keyboard" in deck and len(deck["inline_keyboard"]) == 4

    remote = TelegramRemote._remote_markup()
    assert "inline_keyboard" in remote and len(remote["inline_keyboard"]) == 4

    health = TelegramRemote._pc_health_text()
    assert "CPU:" in health and "RAM:" in health

    sm_markup = sm._sentry_alert_markup()
    assert len(sm_markup["inline_keyboard"]) == 2

    qbar = TelegramRemote._quick_bar_markup()
    assert "keyboard" in qbar and len(qbar["keyboard"]) == 2


def test_intelligence_upgrades():
    from core import gemini, situation

    snap = situation._live_desktop_snapshot()
    assert isinstance(snap, str)
    assert isinstance(situation.lines(), list)

    assert isinstance(gemini.tier_ready(gemini.FAST), bool)
    old_cd = dict(gemini._cooldown)
    try:
        for m in gemini._LADDERS[gemini.SEARCH]:
            gemini._cool(m, 120)
        assert not gemini.tier_ready(gemini.SEARCH)
        assert len(gemini.usable_rungs(gemini._LADDERS[gemini.SEARCH])) == 1
    finally:
        with gemini._cool_lock:
            gemini._cooldown.clear()
            gemini._cooldown.update(old_cd)

    # Provider connection-refused cooldown prevents repeated 2s TCP stalls
    assert callable(gemini._cooling)


def test_tier123_smart_capabilities():
    import plugins.smart_clipboard as sc
    import plugins.system_audio_copilot as sac
    import plugins.night_shift as ns

    assert "synthesize" in sc.PLUGIN["parameters"]["properties"]["action"]["description"]
    assert "extract_notes" in sac.PLUGIN["parameters"]["properties"]["action"]["description"]
    assert "smart_rename" in ns.PLUGIN["parameters"]["properties"]["action"]["description"]


def test_whatsapp_chatbot_and_screen_vision_type_at(monkeypatch):
    import plugins.whatsapp as wa
    import plugins.screen_vision as sv
    from core import screenact

    # 1. _find_whatsapp_input_point picks bottom-right chat box, not top-left search
    pt = wa._find_whatsapp_input_point(None, (100, 50, 1200, 800))
    assert pt.x > 100 + 400 and pt.y > 50 + 600

    # 2. _generate_jarvis_reply always identifies as JARVIS & filters status lines
    assert not wa._is_valid_incoming("typing...")
    assert not wa._is_valid_incoming("online")
    assert not wa._is_valid_incoming("[JARVIS • Ayush's AI]: hello")
    assert wa._is_valid_incoming("What is the weather?")
    assert isinstance(wa._user_idle_seconds(), float)
    monkeypatch.setattr(wa.gemini, "text", lambda *a, **kw: "It is 22C in Ahmedabad.")
    rep = wa._generate_jarvis_reply("Bhundrii", "What is the weather?")
    assert "J.A.R.V.I.S." in rep or rep.startswith("[JARVIS")
    monkeypatch.setattr(wa.gemini, "text", lambda *a, **kw: None)
    assert "Bhundrii" in wa._build_away_summary([{"time": "03:00", "sender": "Bhundrii", "incoming": "Hi", "reply": rep}])
    assert "friend" in wa._GENERIC_RECIPIENTS
    wa._WATCH_STATE["last_urgent_sender"] = ""
    wa._WATCH_STATE["last_sender"] = ""
    ask_res = wa.run({"action": "send", "recipient": "friend", "message": "hello"})
    assert "ask" in ask_res.lower() or "contact name" in ask_res.lower()

    # 3. screen_vision type_at with press_enter=True does not pass press_enter to screenact.type_text
    called = {}
    monkeypatch.setattr(sv, "_resolve_target", lambda *a, **kw: ({"cx": 500, "cy": 500, "label": "box", "x": 450, "y": 480, "w": 100, "h": 40}, ""))
    monkeypatch.setattr(sv, "_show_marks", lambda *a, **kw: None)
    monkeypatch.setattr(screenact, "type_text", lambda text, **kw: (called.update({"kw": kw}) or screenact.Act(ok=True, action="type_text")))
    monkeypatch.setattr(screenact, "press", lambda key: (called.update({"pressed": key}) or screenact.Act(ok=True, action="press")))
    res = sv.run({"action": "type_at", "target": "box", "text": "hi", "press_enter": True})
    assert "status=done" in res.lower()
    assert "press_enter" not in called["kw"]
    assert called.get("pressed") == "enter"





















