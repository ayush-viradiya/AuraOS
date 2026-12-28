"""Guided owner setup. Store only features after every requested phrase passes."""
import time

import numpy as np

from core import speaker_model, voice_id as vid

PHRASES = (
    "Jarvis, aaj mujhe apne project par thoda kaam karna hai.",
    "Please open the notes I was working on yesterday.",
    "Mujhe batao ki aaj kaun se tasks abhi baaki hain.",
    "Give me a quick summary of the changes in this project.",
    "Ek minute ruko, pehle mujhe ye file check karni hai.",
    "Show me the next three steps in the right order.",
    "Mere laptop ki battery aur system health check karo.",
    "Can you explain this in simple words with an example?",
    "Is list mein sabse zaroori kaam upar rakh do.",
    "Let's review the final version before saving this document.",
)


def capture(stream, prompt, notify):
    """Wait for a quiet gap, then one utterance ending with a real pause."""
    blocks = []
    ready = False
    speaking = False
    # 256 ms per read. Use an audio clock so idle waits are bounded on all devices.
    for _ in range(80):
        if time.monotonic() - prompt["started"] > 24:
            break
        block, overflow = stream.read(4096)
        if overflow:
            return None, "Microphone overflow. Please retry."
        if vid.PLAYBACK.is_set():
            if ready:
                return None, "Jarvis is speaking. Wait until playback finishes."
            blocks.clear()
            continue
        blocks.append(block.ravel().copy())
        if not speaking:
            blocks = blocks[-4:]
        x = np.concatenate(blocks)
        if len(blocks) < 3:
            continue
        info = speaker_model.analyze(x, "vad")
        if not ready:
            if info["speech_ms"] == 0 or info["tail_ms"] >= 512:
                ready = True
                blocks.clear()
                notify(prompt["line"])
            continue
        if not speaking and info["speech_ms"] >= 224:
            speaking = True
            notify("Listening... Pause at the end of the sentence.")
        if speaking and info["tail_ms"] >= 704:
            info = speaker_model.analyze(x, "enroll")
            if "vector" not in info:
                return None, "Need more clear speech. Speak normally for 3 to 5 seconds."
            clip = x[info["start"]:info["end"]]
            vp = vid.extract_voiceprint(clip)
            if vp is None:
                return None, "Speech was too quiet or unclear."
            vp["speaker_vector"] = info["vector"]
            return vp, ""
        if len(blocks) >= 32:
            return None, "No clear end. Pause after one sentence and stop any background audio."
    return None, "No clear sentence detected. Check your microphone and wait for Speak now."


def collect(name, role, goal, notes, notify, *, wait_ready=None):
    import sounddevice as sd
    from core import audio_devices
    from memory.config_manager import get_input_device

    if not 3 <= goal <= len(PHRASES):
        raise ValueError("Choose 3 to 10 samples")
    if not vid.registry_healthy():
        raise ValueError("The voice registry needs repair. Existing profiles were preserved.")
    speaker_model.prepare()
    device = audio_devices.resolve(get_input_device(), "input")
    accepted = []
    notify("Pause videos and ask others to stay quiet. Speak only after the prompt.")
    for _ in range(goal * 3):
        number = len(accepted) + 1
        if wait_ready:
            wait_ready()
        else:
            time.sleep(1.5)
        notify(f"Ready for {number}/{goal}. Wait for a quiet moment...")
        with sd.InputStream(device=device, samplerate=vid.SAMPLE_RATE, channels=1,
                            dtype="float32", blocksize=4096) as stream:
            sample, error = capture(stream, {
                "started": time.monotonic(),
                "line": f"Speak now ({number}/{goal}) — {PHRASES[number - 1]}",
            }, notify)
        if sample is not None and accepted:
            vectors = [v["speaker_vector"] for v in accepted]
            score = vid._cos(sample["speaker_vector"], np.mean(vectors, axis=0))
            if score < .46 or any(vid._cos(sample["speaker_vector"], v) > .9999 for v in vectors):
                error = "Different voice or duplicate clip. Repeat the line alone."
                sample = None
        if sample is None:
            notify(f"Skipped. {error} Accepted {len(accepted)}/{goal}.")
            continue
        accepted.append(sample)
        notify(f"Accepted {len(accepted)}/{goal}.")
        if len(accepted) == goal:
            return vid.save_speaker_profile(name, role, accepted, notes)
    raise ValueError("Too few consistent samples. No profile was replaced.")
