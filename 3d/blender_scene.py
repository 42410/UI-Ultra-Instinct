#!/usr/bin/env python3
"""Procedural Blender blockout renderer for ToonVid 3D scenes.
Run: blender -b --python 3d/blender_scene.py -- --story stories/scene3d.json --out out/scene3d.mp4
"""
import bpy, sys, json, os, argparse
from mathutils import Vector

def get_args():
    argv = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--story", required=True); p.add_argument("--out", required=True)
    return p.parse_args(argv)

def mat(name, rgb, metal=0.0):
    m=bpy.data.materials.new(name); m.diffuse_color=(*rgb,1); m.use_nodes=True
    bs=m.node_tree.nodes.get("Principled BSDF")
    bs.inputs["Base Color"].default_value=(*rgb,1); bs.inputs["Metallic"].default_value=metal
    bs.inputs["Roughness"].default_value=.7
    return m

def cube(name, loc, scale, material):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc); o=bpy.context.object; o.name=name
    o.dimensions=scale; bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.data.materials.append(material)
    bevel=o.modifiers.new("rounded_edges","BEVEL"); bevel.width=.07; bevel.segments=3
    o.modifiers.new("weighted_normals","WEIGHTED_NORMAL")
    return o

def ball(name, loc, scale, material):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, location=loc)
    o=bpy.context.object; o.name=name; o.scale=scale; o.data.materials.append(material)
    bpy.ops.object.shade_smooth(); return o

def visible(o, start, end):
    o.hide_render=True; o.keyframe_insert(data_path="hide_render", frame=max(1,start-1))
    o.hide_render=False; o.keyframe_insert(data_path="hide_render", frame=start)
    o.keyframe_insert(data_path="hide_render", frame=end)
    o.hide_render=True; o.keyframe_insert(data_path="hide_render", frame=end+1)

def color(value):
    h=value.lstrip("#"); return tuple(int(h[i:i+2],16)/255 for i in (0,2,4))

def main():
    a=get_args(); data=json.load(open(a.story,encoding="utf-8"))
    bpy.ops.object.select_all(action="SELECT"); bpy.ops.object.delete(use_global=False)
    sc=bpy.context.scene; fps=int(data.get("fps",24)); w,h=data.get("resolution",[1280,720])
    sc.render.engine="BLENDER_EEVEE_NEXT"; sc.render.resolution_x=w; sc.render.resolution_y=h
    sc.render.resolution_percentage=100; sc.render.fps=fps
    sc.render.image_settings.file_format="FFMPEG"; sc.render.ffmpeg.format="MPEG4"; sc.render.ffmpeg.codec="H264"
    ground=mat("ground",(.16,.22,.19)); building=mat("building",(.25,.34,.48))
    wood=mat("wood",(.27,.13,.06)); leaf=mat("leaf",(.08,.34,.15)); accent=mat("accent",(.95,.45,.16))
    white=mat("eye_white",(.98,.98,.94)); black=mat("eye_black",(.015,.015,.02))
    bpy.ops.object.light_add(type="AREA",location=(0,-7,12)); bpy.context.object.data.energy=1800
    bpy.ops.object.camera_add(location=(0,-18,9)); cam=bpy.context.object; sc.camera=cam; cam.data.lens=42
    target=bpy.data.objects.new("camera_target",None); sc.collection.objects.link(target); target.location=(0,0,1.4)
    track=cam.constraints.new(type="TRACK_TO"); track.target=target; track.track_axis="TRACK_NEGATIVE_Z"; track.up_axis="UP_Y"
    frame=1
    for scene in data.get("scenes",[]):
        start=frame; end=frame+max(1,round(float(scene.get("duration",4))*fps))-1
        env=scene.get("environment","studio")
        if isinstance(env,dict): env=env.get("kind","studio")
        g=cube(str(env)+"_floor",(0,0,-.35),(28,28,.7),ground); visible(g,start,end)
        if env in ("city","street","town","futuristic_city"):
            for i in range(9):
                height=2.5+(i%4)*1.0
                o=cube("city_building",( -11+i*2.8,7,height/2),(2.2,2.5,height),building); visible(o,start,end)
        elif env in ("forest","park","jungle"):
            for i in range(12):
                x=-10+(i%6)*4; y=3+(i//6)*3
                for o in (cube("tree_trunk",(x,y,.9),(.35,.35,1.8),wood),
                          ball("tree_crown",(x,y,2.2),(1.1,.9,1.2),leaf)): visible(o,start,end)
        elif env in ("room","lab","interior"):
            for i in range(3):
                o=cube("interior_wall",(0,-7+i*7,3),(22,.25,6),building); visible(o,start,end)
        for ch in scene.get("characters",[]):
            x,y,z=float(ch.get("x",0)),float(ch.get("y",0)),float(ch.get("z",0))
            fur=mat("character_"+str(ch.get("id","actor")),color(ch.get("color","#e7a45b")))
            body=ball("character_body",(x,y,z+1),(.65,.48,.9),fur)
            head=ball("character_head",(x,y,z+2),(.72,.65,.7),fur)
            visible(body,start,end); visible(head,start,end)
            for side in (-1,1):
                for eye in (ball("eye_white",(x+side*.24,y-.60,z+2.1),(.14,.07,.17),white),
                            ball("eye_pupil",(x+side*.24,y-.67,z+2.1),(.055,.035,.075),black)):
                    visible(eye,start,end)
            for f,lift in ((start,0),(start+6,.2),(start+12,0),(end,0)):
                body.location.z=z+1+lift; body.keyframe_insert(data_path="location",frame=f)
                head.location.z=z+2+lift; head.keyframe_insert(data_path="location",frame=f)
        for obj in scene.get("objects",[]):
            typ=str(obj.get("type","prop")).lower(); x,y,z=float(obj.get("x",0)),float(obj.get("y",0)),float(obj.get("z",0))
            m=mat("asset_"+typ,color(obj.get("color","#438ac7")), .2 if typ in ("robot","car","vehicle") else 0)
            built=[]
            if typ in ("car","vehicle","bus"):
                built=[cube("vehicle_body",(x,y,z+.65),(2.7,1.25,.75),m)]
                rubber=mat("rubber",(.02,.02,.025))
                for dx in (-.85,.85): built.append(ball("vehicle_wheel",(x+dx,y-.62,z+.28),(.35,.14,.35),rubber))
            elif typ in ("robot","android"):
                built=[cube("robot_torso",(x,y,z+1),(.95,.6,1.1),m),ball("robot_head",(x,y,z+1.85),(.58,.52,.52),m)]
                for dx in (-.7,.7): built.append(cube("robot_arm",(x+dx,y,z+.95),(.25,.3,.95),m))
            else: built=[cube(typ+"_prop",(x,y,z+.5),(1,.8,1),m)]
            for o in built: visible(o,start,end)
        shot=scene.get("camera",{}); base=shot.get("location",[0,-18,9]); move=shot.get("move","dolly_in")
        cam.location=Vector(base); cam.keyframe_insert(data_path="location",frame=start)
        if move in ("dolly_in","push_in"): cam.location=Vector((base[0],base[1]+4,base[2]-1))
        elif move in ("crane_up","rise"): cam.location=Vector((base[0],base[1],base[2]+3))
        elif move in ("orbit","arc"): cam.location=Vector((base[0]+4,base[1]+2,base[2]))
        elif move in ("pan","tracking"): cam.location=Vector((base[0]+3,base[1],base[2]))
        cam.keyframe_insert(data_path="location",frame=end)
        target.location=Vector(shot.get("target",[0,0,1.3]))
        target.keyframe_insert(data_path="location",frame=start); target.keyframe_insert(data_path="location",frame=end)
        cam.data.lens=float(shot.get("lens",42)); cam.data.keyframe_insert(data_path="lens",frame=start)
        frame=end+1
    if frame==1: raise SystemExit("story needs at least one scene")
    sc.frame_start=1; sc.frame_end=frame-1; sc.render.filepath=os.path.abspath(a.out); sc.frame_set(1)
    bpy.ops.render.render(animation=True)
    print("TOONVID_3D_RENDER_OK",os.path.abspath(a.out))

if __name__=="__main__": main()
