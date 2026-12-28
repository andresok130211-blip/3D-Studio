"""Tests for semantic mesh element selectors."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mesh_semantic_selection import select_mesh_elements


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mesh = bpy.data.meshes.new("Selector Mesh")
    mesh.from_pydata(
        [(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),
         (-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1),
         (4,0,0),(8,0,0)],
        [],
        [(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)],
    )
    mesh.update()
    obj = bpy.data.objects.new("Selector Cube", mesh)
    bpy.context.collection.objects.link(obj)

    all_faces = select_mesh_elements(obj.name, "faces")
    assert all_faces["total_matches"] == 6, all_faces
    top_faces = select_mesh_elements(obj.name, "faces", {"normal_axis": "Z", "normal_sign": 1, "min_normal_alignment": 0.9})
    assert len(top_faces["indices"]) == 1, top_faces
    bottom_faces = select_mesh_elements(obj.name, "faces", {"normal_axis": "Z", "normal_sign": -1, "min_normal_alignment": 0.9})
    assert len(bottom_faces["indices"]) == 1, bottom_faces
    large_faces = select_mesh_elements(obj.name, "faces", {"area_range": [3.9, 4.1]})
    assert len(large_faces["indices"]) == 6, large_faces
    cube_vertices = select_mesh_elements(obj.name, "vertices", {"component_id": 0})
    assert cube_vertices["total_matches"] == 8, cube_vertices
    boundary = select_mesh_elements(obj.name, "edges", {"boundary_only": True})
    assert boundary["total_matches"] == 0, boundary
    short = select_mesh_elements(obj.name, "faces", max_results=2)
    assert short["truncated"] and len(short["indices"]) == 2, short
    assert all_faces["mesh_fingerprint"] == top_faces["mesh_fingerprint"]
    print("SEMANTIC MESH SELECTOR VALIDATION PASSED")


if __name__ == "__main__":
    main()
