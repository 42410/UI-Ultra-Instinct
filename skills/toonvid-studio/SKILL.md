# ToonVid Studio

Use this skill when the user wants to create an original cartoon or animated short from a text idea, in Hindi, English or Hinglish.

## Workflow

1. Ask for only essential missing information. If the user gives a complete idea, proceed without a questionnaire.
2. Develop an original hook, short plot, scene sequence, dialogue and ending. Do not recreate a reference video shot-for-shot; use it only to understand broad pacing or genre and make a distinct work.
3. Keep the first version practical for the current 2D engine. Prefer short scenes, a small recurring cast, clear staging and readable actions.
4. Create a valid ToonVid story JSON with a title, fps and scenes. Each scene needs a positive duration. Use actors, props, background, camera, dialogue, subtitles, sound effects and music only when supported by the engine's embedded documentation.
5. For dialogue, keep Hindi/English/Hinglish natural and concise. Add spoken lines with speaker/actor identifiers and suitable voice options only when available. Do not promise natural neural voices: the current optional eSpeak-NG TTS is synthetic and may sound robotic.
6. Validate the story structure and explain any missing assets or renderer dependencies before requesting a render.
7. If a connected ToonVid backend is configured, submit the story, poll the job status and return the generated MP4 link only after the backend reports completion. Never claim a video was rendered when no backend is connected or the job failed.

## Current capabilities

- 2D vector animation, cat/dog/mouse base characters and palette variants.
- Procedural 2D backgrounds, props, camera movement, visual effects, subtitles, SFX and synthesized music.
- Optional eSpeak-NG TTS, basic lip-sync timing and FFmpeg MP4 output.

## Not yet implemented

- True 3D environments, 3D character creation, vehicle/robot asset generation or a full 3D cinematic camera pipeline.
- Natural neural Hindi/English voices, voice cloning or advanced phoneme alignment.
- Unlimited-duration rendering. Actual limits depend on the configured backend and hosting resources.
