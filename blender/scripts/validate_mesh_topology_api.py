"""Headless integration checks for advanced native BMesh topology edits."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scene_api import apply_operations
from mesh_geometry_inspection import build_mesh_geometry_report


def _make_two_loops():
    vertices = [
        (-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0),
        (-1, -1, 2), (1, -1, 2), (1, 1, 2), (-1, 1, 2),
    ]
    edges = []
    for base in (0, 4):
        edges.extend([(base + i, base + ((i + 1) % 4)) for i in range(4)])
    mesh = bpy.data.meshes.new("Two Boundary Loops Mesh")
    mesh.from_pydata(vertices, edges, [])
    mesh.update()
    obj = bpy.data.objects.new("Two Boundary Loops", mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)

    loops = _make_two_loops()
    edge_indices = list(range(len(loops.data.edges)))
    bridge = apply_operations({"operations": [{
        "op": "mesh_edit", "object": loops.name,
        "action": "bridge_edge_loops", "indices": edge_indices,
    }]})
    assert bridge[0]["faces"] >= 4, bridge
    assert len(loops.data.polygons) >= 4

    bpy.ops.mesh.primitive_cube_add(size=2, location=(4, 0, 0))
    cube = bpy.context.object
    cube.name = "Bisect Test"
    before_vertices = len(cube.data.vertices)
    initial_snapshot = build_mesh_geometry_report(cube.name, max_elements=100)
    bisect = apply_operations({"operations": [{
        "op": "mesh_edit", "object": cube.name, "action": "bisect_plane",
        "plane_co": [0, 0, 0], "plane_no": [0, 0, 1],
        "expected_mesh_fingerprint": initial_snapshot["mesh_fingerprint"],
    }]})
    assert len(bisect[0]["mesh_fingerprint"]) == 64

    # A topology snapshot must not be reused after the underlying mesh changes.
    try:
        apply_operations({"operations": [{
            "op": "mesh_edit", "object": cube.name, "action": "flip_normals",
            "expected_mesh_fingerprint": initial_snapshot["mesh_fingerprint"],
        }]})
    except ValueError as exc:
        assert "stale" in str(exc).lower(), str(exc)
    else:
        raise AssertionError("Stale mesh fingerprint was not rejected")
    assert len(cube.data.vertices) > before_vertices, bisect
    assert bisect[0]["changed_elements"] > 0, bisect

    post_bisect_snapshot = build_mesh_geometry_report(cube.name, max_elements=100)
    flipped = apply_operations({"operations": [{
        "op": "mesh_edit", "object": cube.name, "action": "flip_normals",
        "expected_mesh_fingerprint": post_bisect_snapshot["mesh_fingerprint"],
    }]})
    post_flip_snapshot = build_mesh_geometry_report(cube.name, max_elements=100)
    repaired = apply_operations({"operations": [{
        "op": "mesh_edit", "object": cube.name, "action": "recalc_normals",
        "expected_mesh_fingerprint": post_flip_snapshot["mesh_fingerprint"],
    }]})
    assert len(flipped[0]["mesh_fingerprint"]) == 64
    assert repaired[0]["faces"] == len(cube.data.polygons), repaired
    assert len(cube.data.polygons) > 0

    # Subdivide selected mesh edges with Blender's native BMesh operator.
    bpy.ops.mesh.primitive_cube_add(size=2, location=(8, 0, 0))
    subdivide_cube = bpy.context.object
    subdivide_cube.name = "Subdivide Test"
    initial_vertices = len(subdivide_cube.data.vertices)
    subdivide_snapshot = build_mesh_geometry_report(subdivide_cube.name, max_elements=100)
    subdivide = apply_operations({"operations": [{
        "op": "mesh_edit", "object": subdivide_cube.name,
        "action": "subdivide_edges", "indices": list(range(len(subdivide_cube.data.edges))),
        "cuts": 1, "use_only_quads": True,
        "expected_mesh_fingerprint": subdivide_snapshot["mesh_fingerprint"],
    }]})
    assert len(subdivide_cube.data.vertices) > initial_vertices, subdivide

    # Dissolve one internal edge between two faces.
    bpy.ops.mesh.primitive_cube_add(size=2, location=(12, 0, 0))
    dissolve_cube = bpy.context.object
    dissolve_cube.name = "Dissolve Edge Test"
    initial_edges = len(dissolve_cube.data.edges)
    dissolve_snapshot = build_mesh_geometry_report(dissolve_cube.name, max_elements=100)
    dissolved = apply_operations({"operations": [{
        "op": "mesh_edit", "object": dissolve_cube.name,
        "action": "dissolve_edges", "indices": [0],
        "expected_mesh_fingerprint": dissolve_snapshot["mesh_fingerprint"],
    }]})
    assert len(dissolve_cube.data.edges) < initial_edges, dissolved

    migration = apply_operations({"operations": [{"op": "assign_ai_ids"}]})
    assigned_id = loops.get("_ai_object_id")
    assert migration[0]["assigned"] >= 2, migration
    assert isinstance(assigned_id, str) and assigned_id
    apply_operations({"operations": [{"op": "assign_ai_ids"}]})
    assert loops.get("_ai_object_id") == assigned_id
    print("ADVANCED BMesh TOPOLOGY VALIDATION PASSED:", {
        "bridge_faces": len(loops.data.polygons),
        "bisect_vertices": len(cube.data.vertices),
        "normal_repair_faces": repaired[0]["faces"],
        "assigned_ids": migration[0]["assigned"],
    })


if __name__ == "__main__":
    main()
