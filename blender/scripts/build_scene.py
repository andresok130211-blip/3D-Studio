import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone

import bpy
from mathutils import Vector


def arguments():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default="output")
    parser.add_argument("--name", default="my-3d-project")
    return parser.parse_args(argv)


def material(name, color, metallic=0.0, roughness=0.45):
    mat = bpy.data.materials.new(name=name)
    mat.diffuse_color = (*color, 1.0)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
    return mat


def aim(obj, point):
    obj.rotation_euler = (Vector(point) - obj.location).to_track_quat("-Z", "Y").to_euler()


def add_area_light(name, location, power, size, color, target=(0, 0, 0.3)):
    bpy.ops.object.light_add(type="AREA", location=location)
    light = bpy.context.object
    light.name = name
    light.data.energy = power
    light.data.shape = "DISK"
    light.data.size = size
    light.data.color = color
    aim(light, target)
    return light


def build_starter_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    floor_mat = material("Studio | graphite", (0.025, 0.034, 0.052), 0.28, 0.3)
    hero_mat = material("Hero | satin titanium", (0.32, 0.48, 0.62), 0.72, 0.22)
    accent_mat = material("Accent | warm copper", (0.8, 0.27, 0.09), 0.62, 0.24)
    pedestal_mat = material("Pedestal | dark anodized metal", (0.055, 0.075, 0.10), 0.78, 0.25)

    bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, -0.72))
    floor = bpy.context.object
    floor.name = "Studio Ground"
    floor.data.materials.append(floor_mat)

    # A refined, editable hero object with a subtle pedestal and orbit accent.
    bpy.ops.mesh.primitive_cylinder_add(vertices=128, radius=1.08, depth=0.18, location=(0, 0, -0.58))
    pedestal = bpy.context.object
    pedestal.name = "Display Pedestal"
    pedestal.data.materials.append(pedestal_mat)
    bevel = pedestal.modifiers.new("Machined edge highlights", "BEVEL")
    bevel.width = 0.055
    bevel.segments = 4
    pedestal.modifiers.new("Weighted corner normals", "WEIGHTED_NORMAL")

    bpy.ops.mesh.primitive_uv_sphere_add(segments=128, ring_count=80, radius=1, location=(0, 0, 0.48))
    hero = bpy.context.object
    hero.name = "Hero Object"
    hero.data.materials.append(hero_mat)
    for polygon in hero.data.polygons:
        polygon.use_smooth = True

    bpy.ops.mesh.primitive_torus_add(
        major_radius=1.30, minor_radius=0.045, major_segments=160,
        minor_segments=24, location=(0, 0, 0.48), rotation=(0.45, 0.25, 0.2)
    )
    ring = bpy.context.object
    ring.name = "Copper Orbit"
    ring.data.materials.append(accent_mat)
    for polygon in ring.data.polygons:
        polygon.use_smooth = True

    bpy.ops.object.camera_add(location=(4.8, -7.2, 4.1))
    camera = bpy.context.object
    camera.name = "Presentation Camera"
    camera.data.lens = 52
    aim(camera, (0, 0, 0.28))
    scene = bpy.context.scene
    scene.camera = camera

    add_area_light("Key | large softbox", (1.5, -4.0, 6.0), 1700, 5.0, (0.78, 0.88, 1.0))
    add_area_light("Fill | cool", (-4.0, -1.0, 2.8), 1100, 4.0, (0.45, 0.65, 1.0))
    add_area_light("Rim | warm", (2.5, 3.0, 4.5), 2100, 3.0, (1.0, 0.55, 0.3))
    add_area_light("Top | broad reflection", (-1.0, 2.0, 6.5), 900, 4.5, (0.8, 0.9, 1.0))

    scene.render.engine = "BLENDER_EEVEE_NEXT" if bpy.app.version >= (4, 2, 0) else "BLENDER_EEVEE"
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1440
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.film_transparent = False
    scene.world.color = (0.018, 0.022, 0.032)
    scene.view_settings.view_transform = "AgX"
    scene.render.filepath = "//preview.png"
    scene.camera.data.dof.use_dof = False

    if hasattr(scene, "eevee"):
        scene.eevee.taa_render_samples = 128
        if hasattr(scene.eevee, "use_gtao"):
            scene.eevee.use_gtao = True
            scene.eevee.gtao_distance = 3
            scene.eevee.gtao_factor = 1.25

    bpy.ops.object.select_all(action="DESELECT")
    hero.select_set(True)
    bpy.context.view_layer.objects.active = hero
    return scene


def run_export(operator, filepath, **kwargs):
    if not operator.poll():
        raise RuntimeError("Exporter is unavailable in this Blender build: " + str(operator))
    result = operator(filepath=filepath, **kwargs)
    if "FINISHED" not in result:
        raise RuntimeError("Export did not finish: " + str(operator))
    if not os.path.isfile(filepath) or os.path.getsize(filepath) == 0:
        raise RuntimeError("Exporter created no file: " + filepath)


def export_obj(filepath):
    if hasattr(bpy.ops.wm, "obj_export"):
        run_export(bpy.ops.wm.obj_export, filepath, export_selected_objects=False)
    elif hasattr(bpy.ops.export_scene, "obj"):
        run_export(bpy.ops.export_scene.obj, filepath, use_selection=False)
    else:
        raise RuntimeError("No OBJ exporter is available")


def export_stl(filepath):
    view_layer = bpy.context.view_layer
    previous_active = view_layer.objects.active
    previous_selection = list(bpy.context.selected_objects)
    mesh_objects = [obj for obj in view_layer.objects if obj.type == "MESH"]
    try:
        bpy.ops.object.select_all(action="DESELECT")
        for obj in mesh_objects:
            obj.select_set(True)
        if mesh_objects:
            view_layer.objects.active = mesh_objects[0]

        try:
            result = bpy.ops.wm.stl_export(filepath=filepath, export_selected_objects=True)
            if "FINISHED" in result and os.path.isfile(filepath) and os.path.getsize(filepath) > 0:
                return
        except Exception as exc:
            print("Built-in STL exporter unavailable; trying bundled add-on:", exc)

        try:
            bpy.ops.preferences.addon_enable(module="io_mesh_stl")
        except Exception as exc:
            print("Could not enable io_mesh_stl add-on:", exc)

        try:
            result = bpy.ops.export_mesh.stl(filepath=filepath, use_selection=True)
            if "FINISHED" in result and os.path.isfile(filepath) and os.path.getsize(filepath) > 0:
                return
        except Exception as exc:
            print("Legacy STL exporter unavailable:", exc)

        raise RuntimeError("STL export failed: no available exporter created a non-empty mesh-only STL file.")
    finally:
        bpy.ops.object.select_all(action="DESELECT")
        for obj in previous_selection:
            if obj.name in view_layer.objects:
                obj.select_set(True)
        if previous_active and previous_active.name in view_layer.objects:
            view_layer.objects.active = previous_active


def render_view(scene, camera, filepath, location, target, resolution):
    old_location = camera.location.copy()
    old_rotation = camera.rotation_euler.copy()
    old_x, old_y = scene.render.resolution_x, scene.render.resolution_y
    try:
        camera.location = location
        aim(camera, target)
        scene.render.resolution_x, scene.render.resolution_y = resolution
        scene.render.filepath = filepath
        bpy.ops.render.render(write_still=True)
    finally:
        camera.location = old_location
        camera.rotation_euler = old_rotation
        scene.render.resolution_x, scene.render.resolution_y = old_x, old_y


def export_all(scene, out_dir, name):
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.join(out_dir, name)
    camera = scene.camera

    # Pack image resources so the native project remains portable.
    try:
        bpy.ops.file.pack_all()
    except Exception as exc:
        print("Resource packing skipped:", exc)

    bpy.ops.wm.save_as_mainfile(filepath=base + ".blend")
    run_export(bpy.ops.export_scene.gltf, base + ".glb", export_format="GLB")
    run_export(bpy.ops.export_scene.gltf, base + ".gltf", export_format="GLTF_SEPARATE")
    run_export(bpy.ops.export_scene.fbx, base + ".fbx", use_selection=False, path_mode="COPY")
    export_obj(base + ".obj")
    export_stl(base + ".stl")

    render_view(scene, camera, base + "_preview.png", (4.8, -7.2, 4.1), (0, 0, 0.28), (1920, 1440))
    render_view(scene, camera, base + "_front.png", (0, -8.5, 2.4), (0, 0, 0.35), (1280, 960))
    render_view(scene, camera, base + "_side.png", (8.5, 0, 2.4), (0, 0, 0.35), (1280, 960))

    required = [base + ext for ext in (
        ".blend", ".glb", ".gltf", ".fbx", ".obj", ".stl",
        "_preview.png", "_front.png", "_side.png"
    )]
    missing = [path for path in required if not os.path.isfile(path) or os.path.getsize(path) == 0]
    if missing:
        raise RuntimeError("Export validation failed; missing or empty files: " + ", ".join(missing))

    mesh_objects = [obj for obj in scene.objects if obj.type == "MESH"]
    stats = {
        "objects_total": len(scene.objects),
        "mesh_objects": len(mesh_objects),
        "vertices": sum(len(obj.data.vertices) for obj in mesh_objects),
        "polygons": sum(len(obj.data.polygons) for obj in mesh_objects),
        "triangles": sum(len(poly.vertices) - 2 for obj in mesh_objects for poly in obj.data.polygons),
    }
    metadata = {
        "project": name,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "blender_version": bpy.app.version_string,
        "formats": ["blend", "glb", "gltf", "fbx", "obj", "stl", "png"],
        "render_engine": scene.render.engine,
        "preview_resolution": [1920, 1440],
        "model_statistics": stats,
        "files": {os.path.basename(path): os.path.getsize(path) for path in required},
        "note": "Editable starter scene. Replace blender/scripts/build_scene.py to create a custom model or environment."
    }
    with open(base + "_metadata.json", "w", encoding="utf-8") as handle:
        json.dump(metadata, handle, indent=2)


def main():
    args = arguments()
    safe_name = re.sub(r"[^A-Za-z0-9_-]", "", args.name) or "3d-project"
    scene = build_starter_scene()
    export_all(scene, os.path.abspath(args.output_dir), safe_name)


if __name__ == "__main__":
    main()
