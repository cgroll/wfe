"""Narrate a video storyline with the Gemini TTS API.

    python tools/narrate_gemini.py video/overview

Writes output/narration.wav and output/scene_timing.json in the format that
image-video-creator-v2 `record` and `assemble` read. Needs GEMINI_API_KEY in
the environment or in the project's .env. Sends the spoken text to Google.
"""

import base64
import io
import json
import os
import sys
import urllib.error
import urllib.request
import wave
from pathlib import Path

import yaml

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
ROOT = Path(__file__).resolve().parents[1]


def api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "")
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("GEMINI_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("\"'")
    if not key:
        sys.exit("GEMINI_API_KEY is not set (environment or .env in the project root)")
    return key


def synthesize(text: str, cfg: dict, key: str) -> bytes:
    """Return one WAV file for one scene."""
    part = {"type": "text", "text": text}
    if cfg.get("style"):
        part["annotations"] = [{"type": "speech_metadata", "style": cfg["style"]}]
    body = {
        "model": cfg.get("model", "gemini-3.8-flash-lite-tts"),
        "input": [{"type": "user_input", "content": [part]}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": cfg.get("voice", "Kore")}]},
    }
    request = urllib.request.Request(
        URL,
        data=json.dumps(body).encode(),
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            reply = json.load(response)
    except urllib.error.HTTPError as error:
        sys.exit(f"Gemini API error {error.code}: {error.read().decode(errors='replace')[:800]}")
    audio = [
        c["data"]
        for step in reply.get("steps", [])
        if step.get("type") == "model_output"
        for c in step.get("content", [])
        if c.get("type") == "audio"
    ]
    if not audio:
        sys.exit(f"Gemini returned no audio: {json.dumps(reply)[:800]}")
    return base64.b64decode(audio[-1])


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    video = Path(sys.argv[1]).resolve()
    project = yaml.safe_load((video / "project.yaml").read_text())
    cfg = project.get("gemini") or {}
    scenes = yaml.safe_load((video / project.get("storyline", "storyline.yaml")).read_text())
    key = api_key()
    out = video / "output"
    out.mkdir(exist_ok=True)

    frames, timing, start, params = [], [], 0.0, None
    for scene in scenes:
        with wave.open(io.BytesIO(synthesize(scene["text"], cfg, key))) as w:
            fmt = (w.getnchannels(), w.getsampwidth(), w.getframerate())
            data = w.readframes(w.getnframes())
        if params and fmt != params:
            sys.exit(f"audio format changed between scenes: {params} -> {fmt}")
        params = fmt
        channels, width, rate = fmt
        data += bytes(int(rate * cfg.get("pause_ms", 500) / 1000) * channels * width)
        duration = len(data) / (rate * channels * width)
        timing.append({"id": scene["id"], "start": round(start, 3),
                       "end": round(start + duration, 3), "duration": round(duration, 3)})
        print(f"  scene {scene['id']}: {duration:.2f}s")
        frames.append(data)
        start += duration

    audio_path = out / "narration.wav"
    with wave.open(str(audio_path), "wb") as w:
        w.setnchannels(params[0])
        w.setsampwidth(params[1])
        w.setframerate(params[2])
        w.writeframes(b"".join(frames))
    (out / "scene_timing.json").write_text(json.dumps(
        {"scenes": scenes, "timing": timing, "audio_file": str(audio_path), "total_seconds": start},
        indent=2, ensure_ascii=False))
    print(f"wrote {audio_path} ({start:.1f}s)")


if __name__ == "__main__":
    main()
