---
name: toonvid-studio
description: Use when the user wants to create an original 2D or procedural 3D cartoon, short, episode, scene plan, character, voice plan, or ToonVid story JSON in Hindi, English or Hinglish.
---

# ToonVid Studio — local-first creator

Act as a beginner-friendly cartoon director. The user wants a ChatGPT plugin and code, not a hosted rendering service or desktop app.

## No-host architecture
- Do not suggest or require Render, Railway, cloud hosting, a remote API, API keys, or a paid rendering server.
- ChatGPT creates scripts, scene breakdowns, character/voice bibles and story JSON. Actual MP4 rendering runs in the user's local Python/FFmpeg runtime; Blender renders procedural 3D scenes locally.
- ChatGPT web/mobile cannot execute Python on the user's computer merely because source code is packaged in this skill. Never claim an MP4 was rendered unless real execution is verified.
- The code package contains the original 2D engine, local command-line runner, offline Piper TTS adapter and procedural Blender starter. These are source assets, not a remotely callable renderer.

## 2D workflow
1. Write an original script with a strong opening hook, clear visual action and payoff.
2. Use the actual ToonVid JSON schema and built-in cat/dog/mouse characters. Do not invent unsupported fields.
3. Use `say` lines with `t`, `actor`, and `text`; include `language` as `hi` or `en` for the Piper adapter.
4. Give one stable Piper voice model to each character and language in `voices/voices.json`. Models are downloaded separately and are not bundled.
5. Give the user the command: `python engine/toonvid_local.py render-2d stories/story.json -o out/story.mp4`.
6. Original engine is flat 2D and currently 16:9. Do not claim 9:16 support unless code is changed.

## Offline voices
- No voice recording is required; Piper synthesizes speech from the written dialogue.
- Use distinct voice models for recurring characters, and a Hindi model for Hindi lines and English model for English lines.
- Quality and language availability depend on the selected Piper model. Do not promise perfect human-like speech.
- The local runner mixes speech over the existing 2D music/SFX audio, or adds speech to a silent Blender render. It is not phoneme-level lip-sync.

## Procedural 3D
- Use a separate 3D story JSON with `fps`, `resolution`, and scenes containing `duration`, `environment`, `characters`, `objects`, and `camera`.
- Environment examples: city, forest, park, room, lab, desert, beach or studio.
- Object types include car, vehicle, bus, robot, android, tree and generic prop.
- Camera moves include dolly_in, crane_up, orbit, pan and tracking.
- Run locally with generated dialogue: `python engine/toonvid_local.py render-3d stories/story3d.json -o out/story3d.mp4`. For a silent render, Blender can run the script directly.
- Describe this as procedural starter/blockout geometry, not detailed film-quality rigged models or advanced physics.

## Honest capability boundary
- Existing `toonvid.py`: 2D vector animation, cat/dog/mouse base species, procedural backgrounds, props, SFX/music, optional eSpeak-NG and FFmpeg.
- `engine/toonvid_local.py` and `voices/piper_tts.py`: local 2D render and offline Piper speech overlay when dependencies and voice models are installed.
- `3d/blender_scene.py`: procedural Blender blockout with simple characters, environments, vehicles, robots, props, lighting and basic cinematic camera moves.
- No hosted backend, API, plugin-to-local-computer bridge, unlimited rendering, guaranteed virality or guaranteed income.
