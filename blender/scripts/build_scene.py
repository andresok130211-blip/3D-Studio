import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from model_factory import build_model
from ai_task_runner import run_ai_task
from scene_introspection import build_scene_report
from node_graph_introspection import build_node_graph_report


def arguments():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default="output")
    parser.add_argument("--name", default="my-3d-project")
    parser.add_argument("--prompt", default="premium technology product")
    parser.add_argument("--style", default="realistic")
    parser.add_argument("--quality", choices=("draft", "high", "ultra"), default="high")
    parser.add_argument("--project-mode", choices=("template", "native"), default="template")
    parser.add_argument("--operations-json", default="{}")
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


def object_bounds(objects):
    bpy.context.view_layer.update()
    points = [
        obj.matrix_world @ Vector(corner)
        for obj in objects if obj.type in {"MESH", "CURVE", "FONT"}
        for corner in obj.bound_box
    ]
    if not points:
        raise RuntimeError("The procedural model contains no mesh geometry")
    minimum = Vector((
        min(point.x for point in points),
        min(point.y for point in points),
        min(point.z for point in points),
    ))
    maximum = Vector((
        max(point.x for point in points),
        max(point.y for point in points),
        max(point.z for point in points),
    ))
    return minimum, maximum


def build_starter_scene(prompt, style, quality):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    floor_mat = material("Studio | graphite", (0.025, 0.034, 0.052), 0.28, 0.3)
    pedestal_mat = material("Pedestal | dark anodized metal", (0.055, 0.075, 0.10), 0.78, 0.25)

    bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, -0.72))
    floor = bpy.context.object
    floor.name = "Studio Ground"
    floor.data.materials.append(floor_mat)

    model_kind, _model_materials = build_model(prompt, style)
    scene = bpy.context.scene
    scene["model_type"] = model_kind
    scene["project_kind"] = "environment_scene" if model_kind.endswith("_scene") else "single_asset"
    scene["hierarchy_root"] = "Scene Root | " + model_kind
    model_objects = [obj for obj in bpy.context.scene.objects if obj.type == "MESH" and obj != floor]
    minimum, maximum = object_bounds(model_objects)

    # Ground every generated object family on a correctly sized presentation plinth.
    vertical_shift = -0.455 - minimum.z
    for obj in model_objects:
        obj.location.z += vertical_shift
    bpy.context.view_layer.update()
    minimum, maximum = object_bounds(model_objects)
    size = maximum - minimum
    center = (minimum + maximum) * 0.5

    bpy.ops.mesh.primitive_cube_add(
        size=1,
        location=(center.x, center.y, -0.61)
    )
    pedestal = bpy.context.object
    pedestal.name = "Model Display Plinth"
    pedestal.dimensions = (max(1.8, size.x + 0.65), max(1.8, size.y + 0.65), 0.22)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    pedestal.data.materials.append(pedestal_mat)
    if hasattr(pedestal.data, "use_auto_smooth"):
        pedestal.data.use_auto_smooth = True
    bevel = pedestal.modifiers.new("Machined edge highlights", "BEVEL")
    bevel.width = 0.055
    bevel.segments = 4
    pedestal.modifiers.new("Weighted corner normals", "WEIGHTED_NORMAL")

    # Fit the presentation camera to the actual generated model dimensions.
    maximum_dimension = max(size.x, size.y, size.z, 1.0)
    camera_distance = maximum_dimension * 2.45 + 1.5
    bpy.ops.object.camera_add(location=center + Vector((camera_distance * 0.72, -camera_distance, camera_distance * 0.55)))
    camera = bpy.context.object
    camera.name = "Presentation Camera"
    camera.data.lens = 50
    aim(camera, center)
    scene = bpy.context.scene
    scene["model_center"] = [center.x, center.y, center.z]
    scene["model_size"] = [size.x, size.y, size.z]
    scene["camera_distance"] = camera_distance
    scene.camera = camera

    # Scale the studio rig with the generated object so large assets remain lit evenly.
    light_scale = max(maximum_dimension / 4.0, 0.7)
    light_power = light_scale * light_scale
    add_area_light("Key | large softbox", center + Vector((1.5, -4.0, 6.0)) * light_scale, 1700 * light_power, 5.0 * light_scale, (0.78, 0.88, 1.0), center)
    add_area_light("Fill | cool", center + Vector((-4.0, -1.0, 2.8)) * light_scale, 1100 * light_power, 4.0 * light_scale, (0.45, 0.65, 1.0), center)
    add_area_light("Rim | warm", center + Vector((2.5, 3.0, 4.5)) * light_scale, 2100 * light_power, 3.0 * light_scale, (1.0, 0.55, 0.3), center)
    add_area_light("Top | broad reflection", center + Vector((-1.0, 2.0, 6.5)) * light_scale, 900 * light_power, 4.5 * light_scale, (0.8, 0.9, 1.0), center)

    scene.render.engine = "BLENDER_EEVEE_NEXT" if bpy.app.version >= (4, 2, 0) else "BLENDER_EEVEE"
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1440
    scene.render.resolution_percentage = {"draft": 60, "high": 85, "ultra": 100}[quality]
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.film_transparent = False
    scene.world.color = (0.018, 0.022, 0.032)
    scene.view_settings.view_transform = "AgX"
    scene.render.filepath = "//preview.png"
    scene.camera.data.dof.use_dof = False

    if hasattr(scene, "eevee"):
        scene.eevee.taa_render_samples = {"draft": 24, "high": 64, "ultra": 128}[quality]
        if hasattr(scene.eevee, "use_gtao"):
            scene.eevee.use_gtao = True
            scene.eevee.gtao_distance = 3
            scene.eevee.gtao_factor = 1.25

    bpy.ops.object.select_all(action="DESELECT")
    model_objects[0].select_set(True)
    bpy.context.view_layer.objects.active = model_objects[0]
    return scene, model_kind


def build_native_scene(operations_json, quality):
    """Start from Blender's normal editable startup scene, then apply native bpy operations."""
    bpy.ops.wm.read_factory_settings(use_empty=False)
    scene = bpy.context.scene
    try:
        operation_spec = json.loads(operations_json or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError("Invalid operations JSON: " + str(exc))
    task_result = run_ai_task({
        "task_id": "native-scene-build",
        "operations": operation_spec,
        "acceptance": operation_spec.get("acceptance", {}),
        "allow_destructive": operation_spec.get("allow_destructive", False),
        "approved_effects": operation_spec.get("approved_effects", []),
    })
    operation_results = task_result["execution"]["results"]

    geometry = [obj for obj in scene.objects if obj.type in {"MESH", "CURVE", "FONT"}]
    if not geometry:
        raise RuntimeError("Native scene has no geometry. Keep the startup cube or add a mesh with add_primitive.")
    minimum, maximum = object_bounds(geometry)
    center = (minimum + maximum) * 0.5
    size = maximum - minimum
    maximum_dimension = max(size.x, size.y, size.z, 1.0)
    camera_distance = maximum_dimension * 2.7 + 2.0

    camera = scene.camera
    if camera is None:
        bpy.ops.object.camera_add()
        camera = bpy.context.object
        camera.name = "Scene Camera"
    camera.location = center + Vector((camera_distance * 0.72, -camera_distance, camera_distance * 0.58))
    aim(camera, center)
    camera.data.lens = 50
    scene.camera = camera

    if not any(obj.type == "LIGHT" for obj in scene.objects):
        add_area_light("Studio Key Light", center + Vector((2, -4, 6)) * max(maximum_dimension / 4, 1), 1800, max(4, maximum_dimension), (1.0, 0.92, 0.82), center)

    scene.render.engine = "BLENDER_EEVEE_NEXT" if bpy.app.version >= (4, 2, 0) else "BLENDER_EEVEE"
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1440
    scene.render.resolution_percentage = {"draft": 60, "high": 85, "ultra": 100}[quality]
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"
    scene["project_kind"] = "native_scene"
    scene["model_type"] = "native_scene"
    scene["hierarchy_root"] = "Scene Root | native_scene"
    scene["model_center"] = [center.x, center.y, center.z]
    scene["model_size"] = [size.x, size.y, size.z]
    scene["camera_distance"] = camera_distance
    scene["operation_count"] = len(operation_results)

    root = bpy.data.objects.new("Scene Root | native_scene", None)
    scene.collection.objects.link(root)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = max(maximum_dimension * 0.08, 0.25)
    for obj in list(scene.objects):
        if obj != root:
            world_matrix = obj.matrix_world.copy()
            obj.parent = root
            obj.matrix_world = world_matrix

    bpy.ops.object.select_all(action="DESELECT")
    for obj in geometry:
        if obj.name in scene.objects:
            obj.select_set(True)
    if geometry:
        bpy.context.view_layer.objects.active = geometry[0]
    print("NATIVE BLENDER OPERATIONS APPLIED:", json.dumps(operation_results))
    return scene, "native_scene"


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


def export_all(scene, out_dir, name, prompt, model_kind, style, quality):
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

    center = Vector(scene["model_center"])
    camera_distance = float(scene["camera_distance"])
    render_view(
        scene, camera, base + "_preview.png",
        center + Vector((camera_distance * 0.72, -camera_distance, camera_distance * 0.55)),
        center, (1920, 1440)
    )
    render_view(
        scene, camera, base + "_front.png",
        center + Vector((0, -camera_distance * 1.15, camera_distance * 0.10)),
        center, (1280, 960)
    )
    render_view(
        scene, camera, base + "_side.png",
        center + Vector((camera_distance * 1.15, 0, camera_distance * 0.10)),
        center, (1280, 960)
    )

    # Environment layouts benefit from a plan view in addition to the hero,
    # front and side previews used for all projects.
    preview_views = ["hero", "front", "side"]
    if scene.get("project_kind") == "environment_scene":
        render_view(
            scene, camera, base + "_top.png",
            center + Vector((0, 0, camera_distance * 1.25)),
            center, (1280, 960)
        )
        preview_views.append("top")

    required = [base + ext for ext in (
        ".blend", ".glb", ".gltf", ".fbx", ".obj", ".stl",
        "_preview.png", "_front.png", "_side.png"
    )]
    if scene.get("project_kind") == "environment_scene":
        required.append(base + "_top.png")
    missing = [path for path in required if not os.path.isfile(path) or os.path.getsize(path) == 0]
    if missing:
        raise RuntimeError("Export validation failed; missing or empty files: " + ", ".join(missing))

    mesh_objects = [obj for obj in scene.objects if obj.type == "MESH"]
    ai_scene_report = build_scene_report()
    stats = {
        "objects_total": len(scene.objects),
        "mesh_objects": len(mesh_objects),
        "vertices": sum(len(obj.data.vertices) for obj in mesh_objects),
        "polygons": sum(len(obj.data.polygons) for obj in mesh_objects),
        "triangles": sum(len(poly.vertices) - 2 for obj in mesh_objects for poly in obj.data.polygons),
    }
    metadata = {
        "project": name,
        "prompt": prompt,
        "model_type": model_kind,
        "project_kind": scene.get("project_kind", "environment_scene" if model_kind.endswith("_scene") else "single_asset"),
        "hierarchy_root": scene.get("hierarchy_root", "Scene Root | " + model_kind),
        "operation_count": int(scene.get("operation_count", 0)),
        "style": style,
        "quality": quality,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "blender_version": bpy.app.version_string,
        "formats": ["blend", "glb", "gltf", "fbx", "obj", "stl", "png"],
        "render_engine": scene.render.engine,
        "preview_resolution": [1920, 1440],
        "preview_views": preview_views,
        "model_dimensions": {
            "x": round(float(scene["model_size"][0]), 4),
            "y": round(float(scene["model_size"][1]), 4),
            "z": round(float(scene["model_size"][2]), 4),
            "units": "Blender units"
        },
        "model_statistics": stats,
        "ai_scene_report": ai_scene_report,
        "ai_node_graph_report": build_node_graph_report(),
        "ai_task_result": json.loads(scene.get("ai_task_result_json", "{}")),
        "files": {os.path.basename(path): os.path.getsize(path) for path in required},
        "note": "Native mode applies explicit editable Blender bpy operations to the standard Blender startup scene. Template mode uses deterministic procedural geometry."
    }
    with open(base + "_metadata.json", "w", encoding="utf-8") as handle:
        json.dump(metadata, handle, indent=2)


def main():
    args = arguments()
    safe_name = re.sub(r"[^A-Za-z0-9_-]", "", args.name) or "3d-project"
    if args.project_mode == "native":
        scene, model_kind = build_native_scene(args.operations_json, args.quality)
    else:
        scene, model_kind = build_starter_scene(args.prompt, args.style, args.quality)
    export_all(scene, os.path.abspath(args.output_dir), safe_name, args.prompt, model_kind, args.style, args.quality)


if __name__ == "__main__":
    main()
