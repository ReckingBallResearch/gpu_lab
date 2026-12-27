"""MCP servers to add with a click. Each was tried with the lab at the version named; nothing is fetched or run until somebody
adds it.

Some work in a program that's open on this computer, which both sides have to share. Those say `shared`, so the models take
turns, and have a step the lab takes `before` each turn, to start clean, and `after` it, to keep what was made."""

from __future__ import annotations

BLENDER_BEFORE = '''
import bpy
scene = bpy.context.scene
if not scene.get("gpulab") and (bpy.data.filepath or bpy.data.is_dirty):
    raise RuntimeError("Blender has work of yours open. Save it and choose File, New, so the lab doesn't clear it")
bpy.ops.wm.read_homefile(use_empty=True, load_ui=False)
bpy.context.scene["gpulab"] = True
result = {"ready": True}
'''
"""An empty scene, but never in place of somebody's own: the lab marks the scenes it made."""

BLENDER_AFTER = '''
import bpy
from math import radians
from mathutils import Vector
scene, folder, made = bpy.context.scene, "{folder}", []
scene["gpulab"] = True
if bpy.context.object and bpy.context.object.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.wm.save_as_mainfile(filepath=folder + "/scene.blend", copy=True)
bpy.context.view_layer.update()
seen = bpy.context.evaluated_depsgraph_get()
shown = [o.evaluated_get(seen) for o in scene.objects if o.visible_get() and not o.hide_render and o.type in ("MESH", "CURVE", "SURFACE", "META", "FONT")]
points = []
for o in shown:
    if o.type == "MESH":
        points += [o.matrix_world @ Vector(c) for c in o.bound_box]
    else:  # a curve's box is of what steers it, not of what's drawn
        points += [o.matrix_world @ v.co for v in o.to_mesh().vertices][::7]
        o.to_mesh_clear()
if points:
    was = (scene.camera, scene.world, scene.render.filepath, scene.render.resolution_x, scene.render.resolution_y,
           scene.render.resolution_percentage, scene.render.image_settings.file_format, scene.render.engine, scene.eevee.taa_render_samples)
    camera = bpy.data.objects.new("GPU Lab camera", bpy.data.cameras.new("GPU Lab camera"))
    camera.rotation_euler = (radians(65), 0, radians(35))
    camera.data.lens, camera.data.clip_end = 60, 100000
    scene.collection.objects.link(camera)
    made.append(camera)
    if not any(o.type == "LIGHT" for o in scene.objects):
        sun = bpy.data.objects.new("GPU Lab sun", bpy.data.lights.new("GPU Lab sun", "SUN"))
        sun.data.energy, sun.rotation_euler = 2.5, (radians(45), radians(10), radians(60))
        scene.collection.objects.link(sun)
        made.append(sun)
    if scene.world is None:
        scene.world = bpy.data.worlds.new("GPU Lab sky")
        scene.world.color = (0.55, 0.57, 0.58)
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 960, 720, 100
    bpy.context.view_layer.update()
    place, _ = camera.camera_fit_coords(bpy.context.evaluated_depsgraph_get(), [n for p in points for n in p])
    middle = sum(points, Vector()) / len(points)
    back = camera.rotation_euler.to_matrix() @ Vector((0, 0, 1))
    camera.location = place + back * (place - middle).length * 0.1
    scene.camera = camera
    scene.render.engine, scene.eevee.taa_render_samples = "BLENDER_EEVEE", 16
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = folder + "/picture.png"
    try:
        bpy.ops.render.render(write_still=True)
    finally:
        (scene.camera, scene.world, scene.render.filepath, scene.render.resolution_x, scene.render.resolution_y,
         scene.render.resolution_percentage, scene.render.image_settings.file_format, scene.render.engine, scene.eevee.taa_render_samples) = was
        for o in made:
            bpy.data.objects.remove(o)
result = {"objects": len(shown)}
'''
"""Keep the scene as the model left it, then take its picture: from the same side for every model, close enough to fill it."""

STARTERS = [
    {"id": "files", "name": "Files", "about": "Read, write and sort files in an empty folder of each side's own", "needs": "Node.js",
     "from": "github.com/modelcontextprotocol/servers", "command": ["npx", "-y", "@modelcontextprotocol/server-filesystem@2.6.0", "{folder}"],
     "on": ["read_text_file", "read_multiple_files", "write_file", "edit_file", "create_directory", "list_directory",
            "directory_tree", "move_file", "search_files", "get_file_info"]},
    {"id": "browser", "name": "Browser", "needs": "Node.js and Google Chrome",
     "about": "Look things up and fill things in on the web, in a clean browser for each side. This computer's own pages and your home "
              "network's usual addresses are blocked",
     "from": "github.com/microsoft/playwright-mcp",
     "command": ["npx", "-y", "@playwright/mcp@0.0.88", "--config", "{lab}/browser.json", "--output-dir", "{folder}"],
     "on": ["browser_navigate", "browser_navigate_back", "browser_snapshot", "browser_find", "browser_click", "browser_type",
            "browser_press_key", "browser_select_option", "browser_fill_form", "browser_wait_for", "browser_tabs"]},
    {"id": "blender", "name": "Blender", "needs": "Blender 5.1 or newer, open with its MCP add-on, and uv and Git",
     "about": "Build in the Blender that's open. The models take turns, each in an empty scene, and every scene is kept with a "
              "picture of it. They do it by writing Python that runs in Blender as you, with nothing holding it back",
     "from": "blender.org/lab/mcp-server", "shared": True,
     "command": ["uvx", "--from", "blender-mcp @ git+https://projects.blender.org/lab/blender_mcp.git@2cea8d566dde07fbac28a61d698909d69724e853"
                 "#subdirectory=mcp", "blender-mcp"],
     "on": ["execute_blender_code", "get_objects_summary", "get_object_detail_summary", "get_python_api_docs", "search_api_docs"],
     "before": {"tool": "execute_blender_code", "arguments": {"code": BLENDER_BEFORE}},
     "after": {"tool": "execute_blender_code", "arguments": {"code": BLENDER_AFTER}}},
]
