# ToonVid procedural 3D starter

This Blender script creates a stylized procedural blockout: simple character bodies/faces, city/forest/room sets, vehicles, robots, props, lighting and animated camera moves. It is a starter scene generator, not a library of finished rigged film-quality models.

Run with generated dialogue:
python engine/toonvid_local.py render-3d stories/story3d.json -o out/story3d.mp4

Run Blender directly for a silent render:
blender -b --python 3d/blender_scene.py -- --story stories/story3d.json --out out/story3d.mp4

Story shape:
{
  "fps": 24, "resolution": [1280, 720],
  "scenes": [{
    "duration": 5, "environment": "city",
    "characters": [{"id":"hero","x":0,"y":0,"color":"#e7a45b"}],
    "objects": [{"type":"car","x":3,"y":0,"color":"#2f80c9"},{"type":"robot","x":-3,"y":0}],
    "camera": {"move":"dolly_in","lens":42}
  }]
}

Environment values include city, forest, park, room, lab, desert, beach and studio. Camera moves include dolly_in, crane_up, orbit, pan and tracking.
