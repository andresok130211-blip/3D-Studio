"""Headless tests for read-only semantic mesh analysis."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mesh_semantic_analysis import build_mesh_analysis_report


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    vertices = [
        (-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
        (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1),
        (4, 0, 0), (8, 0, 0),
    ]
    faces = [
        (0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
        (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7),
    ]
    mesh = bpy.data.meshes.new("Semantic Test Mesh")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new("Semantic Test", mesh)
    bpy.context.collection.objects.link(obj)
    before = len(mesh.vertices), len(mesh.edges), len(mesh.polygons)
    report = build_mesh_analysis_report(obj.name)

    assert report["counts"]["vertices"] == 10, report
    assert report["counts"]["faces"] == 6, report
    assert report["counts"]["connected_components"] == 3, report
    assert report["counts"]["loose_vertices"] == 2, report
    assert report["counts"]["boundary_edges"] == 0, report
    assert report["counts"]["non_manifold_edges"] == 0, report
    assert report["components"][0]["vertex_count"] == 8, report
    assert report["face_area"]["min"] > 0, report
    assert report["mesh_fingerprint"]
    assert any(item["code"] == "LOOSE_VERTICES" for item in report["diagnostics"])
    assert any(item["code"] == "DISCONNECTED_COMPONENTS" for item in report["diagnostics"])
    after = len(mesh.vertices), len(mesh.edges), len(mesh.polygons)
    assert before == after, (before, after)

    plane_mesh = bpy.data.meshes.new("Open Plane")
    plane_mesh.from_pydata([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [],
                           [(0, 1, 2, 3)])
    plane_mesh.update()
    plane = bpy.data.objects.new("Open Plane", plane_mesh)
    bpy.context.collection.objects.link(plane)
    plane_report = build_mesh_analysis_report(plane.name, max_component_details=0)
    assert plane_report["counts"]["boundary_edges"] == 4, plane_report
    assert plane_report["components"] == [], plane_report
    assert plane_report["components_truncated"] is True, plane_report
    assert any(item["code"] == "BOUNDARY_EDGES" for item in plane_report["diagnostics"])
    print("SEMANTIC MESH ANALYSIS VALIDATION PASSED:", report["counts"])


if __name__ == "__main__":
    main()
