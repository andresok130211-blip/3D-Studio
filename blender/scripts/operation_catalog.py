"""Machine-discoverable contract for the Blender scene operation API.

This catalog is intentionally descriptive: scene_api.apply_operations remains the
authoritative executor and performs runtime validation against the live Blender scene.
"""
from copy import deepcopy

CATALOG_VERSION = "1.0"
OPERATIONS = {
    "assign_ai_ids": {"required": [], "optional": [], "effect": "metadata", "summary": "Assign persistent UUIDs to legacy scene objects that do not yet have an AI object ID."},
    "clear_scene": {"required": [], "optional": [], "effect": "destructive", "summary": "Remove scene objects."},
    "add_primitive": {"required": ["primitive"], "optional": ["name", "location", "rotation_deg", "scale"], "effect": "create", "summary": "Create a native Blender primitive mesh."},
    "add_mesh": {"required": ["vertices", "faces"], "optional": ["name", "location"], "effect": "create", "summary": "Create a mesh from explicit vertices and polygon index lists."},
    "mesh_edit": {"required": ["object", "action"], "optional": ["indices", "amount", "segments", "profile", "depth", "offset", "use_even_offset", "use_face_split", "plane_co", "plane_no", "distance", "clear_inner", "clear_outer", "use_pairs", "use_cyclic", "use_merge", "merge_factor", "twist_offset", "cuts", "use_only_quads", "use_grid_fill", "use_single_edge", "use_verts", "expected_mesh_fingerprint"], "effect": "topology", "summary": "Edit native mesh topology with bevel, inset, extrusion, dissolve, edge-loop bridging, edge subdivision, edge dissolve, plane bisect, and face-normal repair."},
    "set_mesh_vertices": {"required": ["object", "vertices"], "optional": [], "effect": "geometry", "summary": "Set selected mesh vertex coordinates by index."},
    "add_curve": {"required": ["points"], "optional": ["name", "bevel_depth"], "effect": "create", "summary": "Create a poly curve."},
    "transform": {"required": ["object"], "optional": ["location", "rotation_deg", "scale"], "effect": "transform", "summary": "Set object transform components."},
    "rename": {"required": ["object", "new_name"], "optional": [], "effect": "metadata", "summary": "Rename an object."},
    "set_dimensions": {"required": ["object", "dimensions"], "optional": [], "effect": "transform", "summary": "Set object dimensions."},
    "set_visibility": {"required": ["object", "visible"], "optional": [], "effect": "visibility", "summary": "Set viewport and render visibility."},
    "set_parent": {"required": ["object"], "optional": ["parent"], "effect": "hierarchy", "summary": "Set or clear parent while preserving world transform."},
    "assign_material_faces": {"required": ["object", "name", "faces"], "optional": ["color", "metallic", "roughness", "expected_mesh_fingerprint"], "effect": "materials", "summary": "Assign a material to specified mesh faces."},
    "duplicate": {"required": ["object"], "optional": ["new_name", "offset"], "effect": "create", "summary": "Duplicate an object."},
    "delete": {"required": ["object"], "optional": [], "effect": "destructive", "summary": "Delete an object."},
    "join": {"required": ["objects"], "optional": ["name"], "effect": "destructive", "summary": "Join objects into one mesh/object."},
    "add_modifier": {"required": ["object", "modifier"], "optional": ["name", "settings"], "effect": "geometry", "summary": "Add a native Blender modifier."},
    "apply_modifier": {"required": ["object", "name"], "optional": [], "effect": "destructive", "summary": "Apply a modifier and bake its result."},
    "create_collection": {"required": ["name"], "optional": [], "effect": "hierarchy", "summary": "Create a collection."},
    "move_to_collection": {"required": ["object", "collection"], "optional": [], "effect": "hierarchy", "summary": "Move an object to a collection."},
    "set_origin": {"required": ["object"], "optional": ["mode"], "effect": "transform", "summary": "Set an object's origin."},
    "import_model": {"required": ["path"], "optional": ["format"], "effect": "external_io", "summary": "Import a supported 3D model file."},
    "node_graph_edit": {"required": ["owner_kind", "owner_name", "operations"], "optional": ["tree_type", "approved_effects"], "effect": "materials", "summary": "Create/remove nodes and links, set node properties and input defaults, and add, configure, rename, or approval-gated remove Geometry Nodes interface sockets."},
    "set_material": {"required": ["object", "name"], "optional": ["color", "metallic", "roughness"], "effect": "materials", "summary": "Set the primary material on an object."},
    "add_text": {"required": ["text"], "optional": ["name", "location", "size", "extrude"], "effect": "create", "summary": "Create editable text geometry."},
    "add_light": {"required": [], "optional": ["type", "name", "location", "energy", "size"], "effect": "create", "summary": "Create a native Blender light."},
    "add_camera": {"required": [], "optional": ["name", "location", "target"], "effect": "create", "summary": "Create and aim a camera."},
    "keyframe": {"required": ["object", "frame"], "optional": ["location", "rotation_deg", "scale"], "effect": "animation", "summary": "Insert transform keyframes."},
    "uv_smart_project": {"required": ["object"], "optional": ["island_margin"], "effect": "uv", "summary": "Generate UVs with Smart UV Project."},
    "shade_smooth": {"required": ["object"], "optional": [], "effect": "shading", "summary": "Enable smooth polygon shading."},
    "set_render": {"required": [], "optional": ["engine", "resolution_x", "resolution_y", "percentage", "samples"], "effect": "render_settings", "summary": "Configure render engine and output quality."},
    "set_units": {"required": [], "optional": ["system", "scale_length"], "effect": "scene_settings", "summary": "Set scene measurement units."},
}

def get_operation_catalog():
    """Return a detached, JSON-serializable catalog for agent tool discovery."""
    return {
        "schema_version": CATALOG_VERSION,
        "kind": "blender_operation_catalog",
        "executor": "scene_api.apply_operations",
        "operations": deepcopy(OPERATIONS),
        "batch_contract": {
            "input": {"operations": [{"op": "operation_name", "...": "operation arguments"}]},
            "execution": "Sequential; each operation runs against the live Blender scene. Task envelopes may opt into atomic checkpoint mode when the project is saved.",
            "failure": "Raises at the first invalid or failed operation. In atomic mode, restores the saved .blend checkpoint after operation or acceptance failure; external side effects are not rolled back.",
            "preflight": "Agents should inspect the scene, validate required arguments, and request confirmation before destructive edits or external file imports.",
            "verification": "Call scene_introspection.build_scene_report after execution and compare the result with task acceptance criteria.",
        },
    }

def validate_operation_batch(spec):
    """Static preflight for operation names and required keys; no scene mutation."""
    if not isinstance(spec, dict) or not isinstance(spec.get("operations"), list):
        raise ValueError("Expected an object with an operations array")
    errors = []
    for index, operation in enumerate(spec["operations"]):
        if not isinstance(operation, dict):
            errors.append({"index": index, "error": "Operation must be an object"})
            continue
        name = operation.get("op")
        descriptor = OPERATIONS.get(name)
        if descriptor is None:
            errors.append({"index": index, "error": "Unknown operation", "op": name})
            continue
        missing = [key for key in descriptor["required"] if key not in operation]
        if missing:
            errors.append({"index": index, "error": "Missing required arguments", "missing": missing})
    return {"valid": not errors, "operation_count": len(spec["operations"]), "errors": errors}
