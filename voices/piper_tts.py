#!/usr/bin/env python3
"""Offline Piper TTS adapter. Models remain on the user's own computer."""
from __future__ import annotations
import json, shutil, subprocess
from pathlib import Path

def load_config(path):
    if not path.is_file():
        raise FileNotFoundError(f"Create {path} from voices.example.json and set local model paths.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data.get("voices"), dict):
        raise ValueError("Voice config needs a 'voices' object.")
    return data

def choose_model(config, actor, language):
    voices = config["voices"]
    entry = voices.get(f"{actor}:{language}") or voices.get(actor) or voices.get(language) or voices.get("default")
    if isinstance(entry, dict):
        entry = entry.get(language) or entry.get("model")
    if not entry:
        raise ValueError(f"No voice model configured for actor={actor}, language={language}.")
    model = Path(entry).expanduser().resolve()
    if not model.is_file():
        raise FileNotFoundError(f"Piper model is missing: {model}")
    return model

def synthesize(text, model, output, executable="piper"):
    exe = shutil.which(executable)
    if not exe:
        raise RuntimeError("Piper is not installed. Run: python -m pip install piper-tts")
    output.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run([exe, "--model", str(model), "--output_file", str(output)],
                          input=text, text=True, capture_output=True)
    if proc.returncode or not output.is_file() or output.stat().st_size < 100:
        raise RuntimeError((proc.stderr or proc.stdout or "Piper synthesis failed")[-3000:])

def generate_story_audio(story, config_path, out_dir, executable="piper"):
    config = load_config(config_path)
    tracks, elapsed = [], 0.0
    for si, scene in enumerate(story.get("scenes", [])):
        for li, line in enumerate(scene.get("say", [])):
            actor = str(line.get("actor", "narrator"))
            lang = str(line.get("language", line.get("lang", "en"))).lower()
            lang = "hi" if lang.startswith("hi") or lang == "hinglish" else "en"
            model = choose_model(config, actor, lang)
            wav = out_dir / f"scene_{si:03d}_line_{li:03d}.wav"
            synthesize(str(line.get("text", "")), model, wav, executable)
            tracks.append({"file": str(wav), "start": elapsed + float(line.get("t", 0)),
                           "actor": actor, "language": lang})
        elapsed += float(scene.get("duration", 0))
    return tracks
