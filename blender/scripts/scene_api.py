"""General-purpose Blender scene operations for Cloud 3D Studio.

This module uses Blender's native bpy data model and operators. It is deliberately
not a catalogue of prebuilt models: it applies editable scene operations.
"""
import hmac
import math
import uuid
import bpy
import bmesh
from mathutils import Vector

MAX_OPERATIONS = 250
PRIMITIVES = {"CUBE", "UV_SPHERE", "ICO_SPHERE", "CYLINDER", "CONE", "TORUS", "PLANE"}
MODIFIERS = {
    "BEVEL": "BEVEL",
    "SUBSURF": "SUBSURF",
    "SOLIDIFY": "SOLIDIFY",
    "MIRROR": "MIRROR",
    "ARRAY": "ARRAY",
    "WEIGHTED_NORMAL": "WEIGHTED_NORMAL",
    "DECIMATE": "DECIMATE",
    "SMOOTH": "SMOOTH",
}
ALLOWED_ENGINES = {"BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "CYCLES"}


def _vec(value, default):
    if value is None:
        return tuple(default)
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError("3D vectors must contain exactly three numbers")
    result = tuple(float(v) for v in value)
    if not all(math.isfinite(v) for v in result):
        raise ValueError("Vector values must be finite")
    return result


def _ensure_ai_object_id(obj, force_new=False):
    """Attach a persistent UUID so agents can address objects across renames."""
    key = "_ai_object_id"
    current = obj.get(key)
    if force_new or not isinstance(current, str) or not current:
        current = str(uuid.uuid4())
        obj[key] = current
    return current


def _object(name):
    token = str(name)
    obj = bpy.data.objects.get(token)
    if obj is None:
        obj = next((candidate for candidate in bpy.data.objects
                    if candidate.get("_ai_object_id") == token), None)
    if obj is None:
        raise ValueError("Object not found by name or AI object ID: " + token)
    return obj


def _material(spec):
    name = str(spec.get("name", "Studio Material"))[:80]
    color = spec.get("color", [0.8, 0.8, 0.8, 1.0])
    if not isinstance(color, (list, tuple)) or len(color) not in (3, 4):
        raise ValueError("Material color must be RGB or RGBA")
    rgba = tuple(float(v) for v in color)
    if len(rgba) == 3:
        rgba += (1.0,)
    if any(v < 0 or v > 1 or not math.isfinite(v) for v in rgba):
        raise ValueError("Material color channels must be between 0 and 1")
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.diffuse_color = rgba
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    if shader:
        shader.inputs["Base Color"].default_value = rgba
        shader.inputs["Metallic"].default_value = max(0.0, min(1.0, float(spec.get("metallic", 0.0))))
        shader.inputs["Roughness"].default_value = max(0.0, min(1.0, float(spec.get("roughness", 0.4))))
    return mat


def _add_primitive(op):
    kind = str(op.get("primitive", "CUBE")).upper()
    if kind not in PRIMITIVES:
        raise ValueError("Unsupported primitive: " + kind)
    location = _vec(op.get("location"), (0, 0, 0))
    rotation = _vec(op.get("rotation"), (0, 0, 0))
    scale = _vec(op.get("scale"), (1, 1, 1))
    if kind == "CUBE":
        bpy.ops.mesh.primitive_cube_add(size=float(op.get("size", 2.0)), location=location, rotation=rotation)
    elif kind == "UV_SPHERE":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=int(op.get("segments", 32)), ring_count=int(op.get("rings", 16)), radius=float(op.get("radius", 1.0)), location=location, rotation=rotation)
    elif kind == "ICO_SPHERE":
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=int(op.get("subdivisions", 2)), radius=float(op.get("radius", 1.0)), location=location, rotation=rotation)
    elif kind == "CYLINDER":
        bpy.ops.mesh.primitive_cylinder_add(vertices=int(op.get("vertices", 32)), radius=float(op.get("radius", 1.0)), depth=float(op.get("depth", 2.0)), location=location, rotation=rotation)
    elif kind == "CONE":
        bpy.ops.mesh.primitive_cone_add(vertices=int(op.get("vertices", 32)), radius1=float(op.get("radius1", 1.0)), radius2=float(op.get("radius2", 0.0)), depth=float(op.get("depth", 2.0)), location=location, rotation=rotation)
    elif kind == "TORUS":
        bpy.ops.mesh.primitive_torus_add(major_segments=int(op.get("major_segments", 48)), minor_segments=int(op.get("minor_segments", 12)), major_radius=float(op.get("major_radius", 1.0)), minor_radius=float(op.get("minor_radius", 0.25)), location=location, rotation=rotation)
    else:
        bpy.ops.mesh.primitive_plane_add(size=float(op.get("size", 2.0)), location=location, rotation=rotation)
    obj = bpy.context.object
    obj.name = str(op.get("name", kind.title()))[:80]
    obj.scale = scale
    _ensure_ai_object_id(obj)
    return obj


def _mesh_edit(op):
    """Apply one explicit topology edit to a mesh using Blender's native BMesh API."""
    obj = _object(op.get("object"))
    if obj.type != "MESH":
        raise ValueError("Topology editing requires a mesh object")
    action = str(op.get("action", "")).lower()
    expected_fingerprint = op.get("expected_mesh_fingerprint")
    if expected_fingerprint is not None:
        if not isinstance(expected_fingerprint, str) or len(expected_fingerprint) != 64:
            raise ValueError("expected_mesh_fingerprint must be a SHA-256 hex string")
        from mesh_geometry_inspection import mesh_data_fingerprint
        actual_fingerprint = mesh_data_fingerprint(obj)
        if not hmac.compare_digest(expected_fingerprint.lower(), actual_fingerprint):
            raise ValueError("Mesh snapshot is stale; inspect the object again before topology editing")
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    try:
        if action == "bevel_edges":
            indices = op.get("indices", [])
            if not isinstance(indices, list) or not indices:
                raise ValueError("bevel_edges requires edge indices")
            edges = []
            for index in indices:
                index = int(index)
                if index < 0 or index >= len(bm.edges):
                    raise ValueError("Edge index out of range: " + str(index))
                edges.append(bm.edges[index])
            offset = float(op.get("amount", 0.1))
            segments = max(1, min(12, int(op.get("segments", 2))))
            if not math.isfinite(offset) or offset <= 0:
                raise ValueError("Bevel amount must be a positive finite number")
            result = bmesh.ops.bevel(bm, geom=edges, offset=offset, segments=segments,
                                     profile=max(0.01, min(0.99, float(op.get("profile", 0.5)))),
                                     affect="EDGES")
            changed = len(result.get("faces", []))
        elif action == "inset_faces":
            indices = op.get("indices", [])
            if not isinstance(indices, list) or not indices:
                raise ValueError("inset_faces requires face indices")
            faces = []
            for index in indices:
                index = int(index)
                if index < 0 or index >= len(bm.faces):
                    raise ValueError("Face index out of range: " + str(index))
                faces.append(bm.faces[index])
            thickness = float(op.get("amount", 0.1))
            if not math.isfinite(thickness) or thickness < 0:
                raise ValueError("Inset amount must be finite and non-negative")
            result = bmesh.ops.inset_region(
                bm, faces=faces, thickness=thickness,
                depth=float(op.get("depth", 0.0)),
                use_even_offset=bool(op.get("use_even_offset", True)),
            )
            changed = len(result.get("faces", []))
        elif action == "extrude_faces":
            indices = op.get("indices", [])
            if not isinstance(indices, list) or not indices:
                raise ValueError("extrude_faces requires face indices")
            faces = []
            for index in indices:
                index = int(index)
                if index < 0 or index >= len(bm.faces):
                    raise ValueError("Face index out of range: " + str(index))
                faces.append(bm.faces[index])
            result = bmesh.ops.extrude_face_region(bm, geom=faces)
            new_verts = [element for element in result.get("geom", []) if isinstance(element, bmesh.types.BMVert)]
            offset = Vector(_vec(op.get("offset"), (0, 0, 1)))
            if not all(math.isfinite(value) for value in offset):
                raise ValueError("Extrusion offset must be finite")
            if new_verts:
                bmesh.ops.translate(bm, verts=new_verts, vec=offset)
            changed = len(new_verts)
        elif action == "dissolve_vertices":
            indices = op.get("indices", [])
            if not isinstance(indices, list) or not indices:
                raise ValueError("dissolve_vertices requires vertex indices")
            verts = []
            for index in indices:
                index = int(index)
                if index < 0 or index >= len(bm.verts):
                    raise ValueError("Vertex index out of range: " + str(index))
                verts.append(bm.verts[index])
            result = bmesh.ops.dissolve_verts(bm, verts=verts, use_face_split=bool(op.get("use_face_split", False)))
            changed = len(verts)
        elif action == "bridge_edge_loops":
            indices = op.get("indices", [])
            if not isinstance(indices, list) or len(indices) < 4:
                raise ValueError("bridge_edge_loops requires edge indices from two or more boundary loops")
            edges = []
            for index in indices:
                index = int(index)
                if index < 0 or index >= len(bm.edges):
                    raise ValueError("Edge index out of range: " + str(index))
                edges.append(bm.edges[index])
            use_pairs = bool(op.get("use_pairs", False))
            use_cyclic = bool(op.get("use_cyclic", True))
            use_merge = bool(op.get("use_merge", False))
            merge_factor = float(op.get("merge_factor", 0.0))
            twist_offset = int(op.get("twist_offset", 0))
            if not math.isfinite(merge_factor) or not 0.0 <= merge_factor <= 1.0:
                raise ValueError("Bridge merge_factor must be between 0 and 1")
            if not -1000 <= twist_offset <= 1000:
                raise ValueError("Bridge twist_offset is outside the supported range")
            result = bmesh.ops.bridge_loops(
                bm, edges=edges, use_pairs=use_pairs, use_cyclic=use_cyclic,
                use_merge=use_merge, merge_factor=merge_factor,
                twist_offset=twist_offset,
            )
            changed = len(result.get("faces", []))
        elif action == "subdivide_edges":
            indices = op.get("indices", [])
            if not isinstance(indices, list) or not indices:
                raise ValueError("subdivide_edges requires edge indices")
            edges = []
            for index in indices:
                index = int(index)
                if index < 0 or index >= len(bm.edges):
                    raise ValueError("Edge index out of range: " + str(index))
                edges.append(bm.edges[index])
            cuts = int(op.get("cuts", 1))
            if cuts < 1 or cuts > 100:
                raise ValueError("subdivide_edges cuts must be between 1 and 100")
            result = bmesh.ops.subdivide_edges(
                bm, edges=edges, cuts=cuts,
                use_only_quads=bool(op.get("use_only_quads", False)),
                use_grid_fill=bool(op.get("use_grid_fill", False)),
                use_single_edge=bool(op.get("use_single_edge", False)),
            )
            changed = len(result.get("geom_inner", []))
        elif action == "dissolve_edges":
            indices = op.get("indices", [])
            if not isinstance(indices, list) or not indices:
                raise ValueError("dissolve_edges requires edge indices")
            edges = []
            for index in indices:
                index = int(index)
                if index < 0 or index >= len(bm.edges):
                    raise ValueError("Edge index out of range: " + str(index))
                edges.append(bm.edges[index])
            result = bmesh.ops.dissolve_edges(
                bm, edges=edges,
                use_verts=bool(op.get("use_verts", False)),
                use_face_split=bool(op.get("use_face_split", False)),
            )
            changed = len(result.get("region", [])) or len(edges)
        elif action == "bisect_plane":
            plane_co = Vector(_vec(op.get("plane_co"), (0, 0, 0)))
            plane_no = Vector(_vec(op.get("plane_no"), (0, 0, 1)))
            if plane_no.length <= 1e-8:
                raise ValueError("Bisect plane normal must be non-zero")
            distance = float(op.get("distance", 1e-5))
            if not math.isfinite(distance) or distance < 0:
                raise ValueError("Bisect distance must be finite and non-negative")
            geom = list(bm.verts) + list(bm.edges) + list(bm.faces)
            result = bmesh.ops.bisect_plane(
                bm, geom=geom, dist=distance, plane_co=plane_co,
                plane_no=plane_no.normalized(),
                clear_inner=bool(op.get("clear_inner", False)),
                clear_outer=bool(op.get("clear_outer", False)),
            )
            changed = len(result.get("geom_cut", []))
        elif action == "recalc_normals":
            indices = op.get("indices")
            if indices is None:
                faces = list(bm.faces)
            else:
                if not isinstance(indices, list) or not indices:
                    raise ValueError("recalc_normals indices must be a non-empty face index list")
                faces = []
                for index in indices:
                    index = int(index)
                    if index < 0 or index >= len(bm.faces):
                        raise ValueError("Face index out of range: " + str(index))
                    faces.append(bm.faces[index])
            bmesh.ops.recalc_face_normals(bm, faces=faces)
            changed = len(faces)
        elif action == "flip_normals":
            indices = op.get("indices")
            if indices is None:
                faces = list(bm.faces)
            else:
                if not isinstance(indices, list) or not indices:
                    raise ValueError("flip_normals indices must be a non-empty face index list")
                faces = []
                for index in indices:
                    index = int(index)
                    if index < 0 or index >= len(bm.faces):
                        raise ValueError("Face index out of range: " + str(index))
                    faces.append(bm.faces[index])
            bmesh.ops.reverse_faces(bm, faces=faces)
            changed = len(faces)
        else:
            raise ValueError("Unsupported mesh edit action: " + action)
        bm.normal_update()
        bm.to_mesh(obj.data)
        obj.data.update()
        from mesh_geometry_inspection import mesh_data_fingerprint
        return {"action": action, "changed_elements": changed,
                "vertices": len(obj.data.vertices), "edges": len(obj.data.edges),
                "faces": len(obj.data.polygons),
                "mesh_fingerprint": mesh_data_fingerprint(obj)}
    finally:
        bm.free()


def _apply_modifier(op):
    obj = _object(op.get("object"))
    if obj.type != "MESH":
        raise ValueError("Modifiers in this operation require a mesh object")
    kind = str(op.get("modifier", "BEVEL")).upper()
    if kind not in MODIFIERS:
        raise ValueError("Unsupported modifier: " + kind)
    modifier = obj.modifiers.new(str(op.get("name", kind.title()))[:80], MODIFIERS[kind])
    settings = op.get("settings", {})
    if not isinstance(settings, dict):
        raise ValueError("Modifier settings must be an object")
    allowed = {
        "BEVEL": {"width", "segments", "limit_method", "angle_limit"},
        "SUBSURF": {"levels", "render_levels", "subdivision_type"},
        "SOLIDIFY": {"thickness", "offset"},
        "MIRROR": {"use_axis", "use_clip", "use_mirror_merge"},
        "ARRAY": {"count", "relative_offset_displace", "use_relative_offset"},
        "WEIGHTED_NORMAL": {"keep_sharp", "weight"},
        "DECIMATE": {"ratio", "decimate_type"},
        "SMOOTH": {"factor", "iterations"},
    }[kind]
    for key, value in settings.items():
        if key not in allowed or not hasattr(modifier, key):
            raise ValueError("Unsupported setting for " + kind + ": " + str(key))
        setattr(modifier, key, value)
    return modifier


def apply_operations(spec):
    """Apply a bounded, explicit list of editable operations to the current scene."""
    if not isinstance(spec, dict):
        raise ValueError("Scene operations must be a JSON object")
    operations = spec.get("operations", [])
    if not isinstance(operations, list) or len(operations) > MAX_OPERATIONS:
        raise ValueError("operations must be a list with at most %d entries" % MAX_OPERATIONS)
    results = []
    for index, op in enumerate(operations):
        if not isinstance(op, dict):
            raise ValueError("Operation %d must be an object" % index)
        action = str(op.get("op", "")).lower()

        if action == "assign_ai_ids":
            assigned = 0
            for legacy_obj in bpy.data.objects:
                if not legacy_obj.get("_ai_object_id"):
                    _ensure_ai_object_id(legacy_obj)
                    assigned += 1
            results.append({"op": action, "assigned": assigned,
                            "total_objects": len(bpy.data.objects)})

        elif action == "clear_scene":
            bpy.ops.object.select_all(action="SELECT")
            bpy.ops.object.delete(use_global=False)
            results.append({"op": action, "objects_removed": True})

        elif action == "add_primitive":
            obj = _add_primitive(op)
            results.append({"op": action, "object": obj.name})

        elif action == "add_mesh":
            vertices = op.get("vertices", [])
            faces = op.get("faces", [])
            if not isinstance(vertices, list) or not isinstance(faces, list):
                raise ValueError("add_mesh requires vertices and faces arrays")
            if not vertices or len(vertices) > 50000 or len(faces) > 50000:
                raise ValueError("Custom mesh must contain 1-50000 vertices and faces")
            clean_vertices = [_vec(vertex, (0, 0, 0)) for vertex in vertices]
            clean_faces = []
            for face in faces:
                if not isinstance(face, (list, tuple)) or len(face) < 3:
                    raise ValueError("Each mesh face must contain at least three vertex indices")
                indices = [int(index) for index in face]
                if any(index < 0 or index >= len(clean_vertices) for index in indices):
                    raise ValueError("Custom mesh face contains an invalid vertex index")
                clean_faces.append(indices)
            mesh = bpy.data.meshes.new(str(op.get("name", "Custom Mesh"))[:80] + " | Mesh")
            mesh.from_pydata(clean_vertices, [], clean_faces)
            mesh.update()
            obj = bpy.data.objects.new(str(op.get("name", "Custom Mesh"))[:80], mesh)
            bpy.context.collection.objects.link(obj)
            obj.location = _vec(op.get("location"), (0, 0, 0))
            obj.rotation_euler = tuple(math.radians(v) for v in _vec(op.get("rotation_deg"), (0, 0, 0)))
            obj.scale = _vec(op.get("scale"), (1, 1, 1))
            _ensure_ai_object_id(obj)
            results.append({"op": action, "object": obj.name, "vertices": len(clean_vertices), "faces": len(clean_faces)})

        elif action == "set_mesh_vertices":
            obj = _object(op.get("object"))
            if obj.type != "MESH":
                raise ValueError("Vertex editing requires a mesh object")
            changes = op.get("vertices", [])
            if not isinstance(changes, list) or len(changes) > 50000:
                raise ValueError("Vertex changes must be a list of at most 50000 entries")
            for change in changes:
                index = int(change.get("index", -1))
                if index < 0 or index >= len(obj.data.vertices):
                    raise ValueError("Vertex index out of range: " + str(index))
                obj.data.vertices[index].co = _vec(change.get("co"), obj.data.vertices[index].co)
            obj.data.update()
            results.append({"op": action, "object": obj.name, "vertices_changed": len(changes)})

        elif action == "mesh_edit":
            report = _mesh_edit(op)
            results.append({"op": action, "object": op.get("object"), **report})

        elif action == "add_curve":
            points = op.get("points", [])
            if not isinstance(points, list) or len(points) < 2 or len(points) > 10000:
                raise ValueError("Curve requires between 2 and 10000 points")
            curve = bpy.data.curves.new(str(op.get("name", "Path"))[:80] + " | Curve", "CURVE")
            curve.dimensions = "3D"
            curve.bevel_depth = max(0.0, float(op.get("bevel_depth", 0.0)))
            curve.bevel_resolution = max(0, min(8, int(op.get("bevel_resolution", 3))))
            spline = curve.splines.new("POLY")
            spline.points.add(len(points) - 1)
            for point, coordinate in zip(spline.points, points):
                xyz = _vec(coordinate, (0, 0, 0))
                point.co = (*xyz, 1.0)
            curve_obj = bpy.data.objects.new(str(op.get("name", "Path"))[:80], curve)
            bpy.context.collection.objects.link(curve_obj)
            curve_obj.location = _vec(op.get("location"), (0, 0, 0))
            _ensure_ai_object_id(curve_obj)
            results.append({"op": action, "object": curve_obj.name, "points": len(points)})

        elif action == "transform":
            obj = _object(op.get("object"))
            if "location" in op:
                obj.location = _vec(op["location"], obj.location)
            if "rotation_deg" in op:
                obj.rotation_euler = tuple(math.radians(v) for v in _vec(op["rotation_deg"], (0, 0, 0)))
            if "scale" in op:
                obj.scale = _vec(op["scale"], obj.scale)
            results.append({"op": action, "object": obj.name})

        elif action == "rename":
            obj = _object(op.get("object"))
            new_name = str(op.get("new_name", "")).strip()
            if not new_name:
                raise ValueError("rename requires a non-empty new_name")
            old_name = obj.name
            obj.name = new_name[:80]
            results.append({"op": action, "old_name": old_name, "object": obj.name})

        elif action == "set_dimensions":
            obj = _object(op.get("object"))
            dimensions = _vec(op.get("dimensions"), tuple(obj.dimensions))
            if any(value <= 0 for value in dimensions):
                raise ValueError("Object dimensions must be positive")
            bpy.context.view_layer.update()
            current = tuple(obj.dimensions)
            for axis in range(3):
                if current[axis] > 1e-8:
                    obj.scale[axis] *= dimensions[axis] / current[axis]
                else:
                    raise ValueError("Cannot resize an object with a zero-sized axis")
            results.append({"op": action, "object": obj.name, "dimensions": list(dimensions)})

        elif action == "set_visibility":
            obj = _object(op.get("object"))
            visible = bool(op.get("visible", True))
            obj.hide_viewport = not visible
            obj.hide_render = not visible
            results.append({"op": action, "object": obj.name, "visible": visible})

        elif action == "set_parent":
            child = _object(op.get("object"))
            parent_name = op.get("parent")
            parent = _object(parent_name) if parent_name else None
            world_matrix = child.matrix_world.copy()
            child.parent = parent
            child.matrix_world = world_matrix
            results.append({"op": action, "object": child.name, "parent": parent.name if parent else None})

        elif action == "assign_material_faces":
            obj = _object(op.get("object"))
            if obj.type != "MESH":
                raise ValueError("Face material assignment requires a mesh")
            expected_fingerprint = op.get("expected_mesh_fingerprint")
            if expected_fingerprint is not None:
                if not isinstance(expected_fingerprint, str) or len(expected_fingerprint) != 64:
                    raise ValueError("expected_mesh_fingerprint must be a SHA-256 hex string")
                from mesh_geometry_inspection import mesh_data_fingerprint
                actual_fingerprint = mesh_data_fingerprint(obj)
                if not hmac.compare_digest(expected_fingerprint.lower(), actual_fingerprint):
                    raise ValueError("Mesh snapshot is stale; inspect the object again before assigning face materials")
            mat = _material(op)
            existing = obj.data.materials.find(mat.name)
            if existing < 0:
                obj.data.materials.append(mat)
                material_index = len(obj.data.materials) - 1
            else:
                material_index = existing
            face_indices = op.get("faces", [])
            if not isinstance(face_indices, list) or not face_indices:
                raise ValueError("assign_material_faces requires face indices")
            for face_index in face_indices:
                face_index = int(face_index)
                if face_index < 0 or face_index >= len(obj.data.polygons):
                    raise ValueError("Face index out of range: " + str(face_index))
                obj.data.polygons[face_index].material_index = material_index
            results.append({"op": action, "object": obj.name, "material": mat.name, "faces": len(face_indices)})

        elif action == "duplicate":
            source = _object(op.get("object"))
            copy = source.copy()
            if source.data:
                copy.data = source.data.copy()
            copy.name = str(op.get("new_name", source.name + " Copy"))[:80]
            _ensure_ai_object_id(copy, force_new=True)
            bpy.context.collection.objects.link(copy)
            copy.location = source.location + Vector(_vec(op.get("offset"), (1, 0, 0)))
            results.append({"op": action, "object": copy.name})

        elif action == "delete":
            obj = _object(op.get("object"))
            name = obj.name
            bpy.data.objects.remove(obj, do_unlink=True)
            results.append({"op": action, "object": name})

        elif action == "join":
            names = op.get("objects", [])
            objects = [_object(name) for name in names]
            if len(objects) < 2 or any(obj.type != "MESH" for obj in objects):
                raise ValueError("Join requires at least two mesh objects")
            bpy.ops.object.select_all(action="DESELECT")
            for obj in objects:
                obj.select_set(True)
            bpy.context.view_layer.objects.active = objects[0]
            bpy.ops.object.join()
            objects[0].name = str(op.get("name", objects[0].name))[:80]
            results.append({"op": action, "object": objects[0].name})

        elif action == "add_modifier":
            modifier = _apply_modifier(op)
            results.append({"op": action, "modifier": modifier.name, "object": op.get("object")})

        elif action == "apply_modifier":
            obj = _object(op.get("object"))
            modifier = obj.modifiers.get(str(op.get("name", "")))
            if modifier is None:
                raise ValueError("Modifier not found on %s: %s" % (obj.name, op.get("name")))
            bpy.ops.object.select_all(action="DESELECT")
            bpy.context.view_layer.objects.active = obj
            obj.select_set(True)
            bpy.ops.object.modifier_apply(modifier=modifier.name)
            results.append({"op": action, "object": obj.name})

        elif action == "create_collection":
            name = str(op.get("name", "Collection"))[:80]
            collection = bpy.data.collections.get(name)
            if collection is None:
                collection = bpy.data.collections.new(name)
                bpy.context.scene.collection.children.link(collection)
            results.append({"op": action, "collection": collection.name})

        elif action == "move_to_collection":
            obj = _object(op.get("object"))
            collection = bpy.data.collections.get(str(op.get("collection", "")))
            if collection is None:
                raise ValueError("Collection not found: " + str(op.get("collection")))
            for old in list(obj.users_collection):
                old.objects.unlink(obj)
            collection.objects.link(obj)
            results.append({"op": action, "object": obj.name, "collection": collection.name})

        elif action == "set_origin":
            obj = _object(op.get("object"))
            bpy.ops.object.select_all(action="DESELECT")
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            mode = str(op.get("mode", "ORIGIN_GEOMETRY")).upper()
            if mode not in {"ORIGIN_GEOMETRY", "ORIGIN_CURSOR", "ORIGIN_CENTER_OF_MASS", "ORIGIN_CENTER_OF_VOLUME"}:
                raise ValueError("Unsupported origin mode: " + mode)
            bpy.ops.object.origin_set(type=mode, center="MEDIAN")
            results.append({"op": action, "object": obj.name, "mode": mode})

        elif action == "import_model":
            path = str(op.get("filepath", ""))
            extension = path.lower().rsplit(".", 1)[-1] if "." in path else ""
            if extension == "glb" or extension == "gltf":
                bpy.ops.import_scene.gltf(filepath=path)
            elif extension == "fbx":
                bpy.ops.import_scene.fbx(filepath=path)
            elif extension == "obj":
                if hasattr(bpy.ops.wm, "obj_import"):
                    bpy.ops.wm.obj_import(filepath=path)
                else:
                    bpy.ops.import_scene.obj(filepath=path)
            elif extension == "stl":
                if hasattr(bpy.ops.wm, "stl_import"):
                    bpy.ops.wm.stl_import(filepath=path)
                else:
                    bpy.ops.import_mesh.stl(filepath=path)
            else:
                raise ValueError("Supported import formats: GLB, glTF, FBX, OBJ, STL")
            imported = [obj.name for obj in bpy.context.selected_objects]
            for imported_obj in bpy.context.selected_objects:
                _ensure_ai_object_id(imported_obj)
            results.append({"op": action, "objects": imported})

        elif action == "set_material":
            obj = _object(op.get("object"))
            mat = _material(op)
            if obj.type not in {"MESH", "CURVE", "FONT"}:
                raise ValueError("Material assignment requires mesh, curve or text")
            if len(obj.data.materials):
                obj.data.materials[0] = mat
            else:
                obj.data.materials.append(mat)
            results.append({"op": action, "object": obj.name, "material": mat.name})

        elif action == "add_text":
            bpy.ops.object.text_add(location=_vec(op.get("location"), (0, 0, 0)))
            obj = bpy.context.object
            obj.name = str(op.get("name", "Text"))[:80]
            obj.data.body = str(op.get("text", "Text"))[:2000]
            obj.data.size = float(op.get("size", 1.0))
            obj.data.extrude = float(op.get("extrude", 0.0))
            _ensure_ai_object_id(obj)
            results.append({"op": action, "object": obj.name})

        elif action == "add_light":
            kind = str(op.get("type", "AREA")).upper()
            if kind not in {"POINT", "SUN", "SPOT", "AREA"}:
                raise ValueError("Unsupported light type: " + kind)
            bpy.ops.object.light_add(type=kind, location=_vec(op.get("location"), (4, -4, 5)))
            obj = bpy.context.object
            obj.name = str(op.get("name", kind.title() + " Light"))[:80]
            obj.data.energy = float(op.get("energy", 1000))
            obj.data.color = _vec(op.get("color"), (1, 1, 1))
            _ensure_ai_object_id(obj)
            if kind == "AREA":
                obj.data.shape = "DISK"
                obj.data.size = float(op.get("size", 4.0))
            results.append({"op": action, "object": obj.name})

        elif action == "add_camera":
            bpy.ops.object.camera_add(location=_vec(op.get("location"), (7, -7, 5)))
            obj = bpy.context.object
            obj.name = str(op.get("name", "Scene Camera"))[:80]
            obj.data.lens = float(op.get("lens", 50))
            target = Vector(_vec(op.get("target"), (0, 0, 0)))
            obj.rotation_euler = (target - obj.location).to_track_quat("-Z", "Y").to_euler()
            bpy.context.scene.camera = obj
            _ensure_ai_object_id(obj)
            results.append({"op": action, "object": obj.name})

        elif action == "keyframe":
            obj = _object(op.get("object"))
            frame = int(op.get("frame", 1))
            if frame < 1 or frame > 100000:
                raise ValueError("Keyframe must be between 1 and 100000")
            for key in ("location", "rotation_deg", "scale"):
                if key in op:
                    value = _vec(op[key], (0, 0, 0))
                    if key == "location":
                        obj.location = value
                        obj.keyframe_insert(data_path="location", frame=frame)
                    elif key == "rotation_deg":
                        obj.rotation_euler = tuple(math.radians(v) for v in value)
                        obj.keyframe_insert(data_path="rotation_euler", frame=frame)
                    else:
                        obj.scale = value
                        obj.keyframe_insert(data_path="scale", frame=frame)
            bpy.context.scene.frame_end = max(bpy.context.scene.frame_end, frame)
            results.append({"op": action, "object": obj.name, "frame": frame})

        elif action == "uv_smart_project":
            obj = _object(op.get("object"))
            if obj.type != "MESH":
                raise ValueError("UV unwrap requires a mesh")
            bpy.ops.object.select_all(action="DESELECT")
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.mesh.select_all(action="SELECT")
            bpy.ops.uv.smart_project(island_margin=float(op.get("island_margin", 0.02)))
            bpy.ops.object.mode_set(mode="OBJECT")
            results.append({"op": action, "object": obj.name})

        elif action == "shade_smooth":
            obj = _object(op.get("object"))
            if obj.type != "MESH":
                raise ValueError("Smooth shading requires a mesh")
            for polygon in obj.data.polygons:
                polygon.use_smooth = True
            results.append({"op": action, "object": obj.name})

        elif action == "set_render":
            scene = bpy.context.scene
            engine = str(op.get("engine", scene.render.engine))
            if engine not in ALLOWED_ENGINES:
                raise ValueError("Unsupported render engine: " + engine)
            scene.render.engine = engine
            scene.render.resolution_x = max(16, min(8192, int(op.get("resolution_x", scene.render.resolution_x))))
            scene.render.resolution_y = max(16, min(8192, int(op.get("resolution_y", scene.render.resolution_y))))
            scene.render.resolution_percentage = max(1, min(100, int(op.get("percentage", 100))))
            if engine == "CYCLES":
                scene.cycles.samples = max(1, min(4096, int(op.get("samples", 64))))
            elif hasattr(scene, "eevee"):
                scene.eevee.taa_render_samples = max(1, min(4096, int(op.get("samples", 64))))
            results.append({"op": action, "engine": engine})

        elif action == "set_units":
            unit = str(op.get("system", "METRIC")).upper()
            if unit not in {"NONE", "METRIC", "IMPERIAL"}:
                raise ValueError("Unsupported unit system")
            bpy.context.scene.unit_settings.system = unit
            bpy.context.scene.unit_settings.scale_length = float(op.get("scale_length", 1.0))
            results.append({"op": action, "system": unit})

        elif action == "node_graph_edit":
            from node_graph_api import apply_node_graph_operations
            graph_result = apply_node_graph_operations(op)
            results.append({"op": action, **graph_result})

        else:
            raise ValueError("Unknown scene operation at index %d: %s" % (index, action))

    bpy.context.view_layer.update()
    return results
