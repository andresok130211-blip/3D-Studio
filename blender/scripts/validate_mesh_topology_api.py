"""Headless integration checks for advanced native BMesh topology edits."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scene_api import apply_operations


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
    bisect = apply_operations({"operations": [{
        "op": "mesh_edit", "object": cube.name, "action": "bisect_plane",
        "plane_co": [4, 0, 0], "plane_no": [0, 0, 1],
    }]})
    assert len(cube.data.vertices) > before_vertices, bisect
    assert bisect[0]["changed_elements"] > 0, bisect

    apply_operations({"operations": [{
        "op": "mesh_edit", "object": cube.name, "action": "flip_normals",
    }]})
    repaired = apply_operations({"operations": [{
        "op": "mesh_edit", "object": cube.name, "action": "recalc_normals",
    }]})
    assert repaired[0]["faces"] == len(cube.data.polygons), repaired
    assert len(cube.data.polygons) > 0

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
