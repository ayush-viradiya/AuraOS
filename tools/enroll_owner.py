"""Run from the project root with python -m tools.enroll_owner while Jarvis is closed."""
from core import voice_enrollment, voice_id


def main():
    print("Local owner voice setup. Close Jarvis first. Press Ctrl+C to cancel.")
    print("Six clear samples are required. Only a completed setup replaces the owner profile.")
    current = next((s for s in voice_id.list_speakers() if s["role"] == "owner"), {})
    try:
        voice_enrollment.collect(
            current.get("name") or "Owner", "owner", 6, current.get("notes", ""),
            lambda msg: print(msg, flush=True),
            wait_ready=lambda: input("Press Enter when ready for the next sentence... "))
        if voice_id.filter_mode() != "neural":
            raise RuntimeError("Could not verify the saved speaker profile.")
        print("Owner filter enabled. You can now run python main.py.")
        return 0
    except (KeyboardInterrupt, EOFError):
        print("\nSetup cancelled.")
    except Exception as exc:
        print(f"Setup stopped. {exc}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
