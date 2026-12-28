"""Tests for persistent semantic face labels."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mesh_semantic_selection import select_mesh_elements
from mesh_semantic_labels import annotate_mesh_faces, list_mesh_parts


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    obj = bpy.context.object
    top = select_mesh_elements(obj.name, "faces", {
        "normal_axis": "Z", "normal_sign": 1, "min_normal_alignment": 0.9,
    })
    result = annotate_mesh_faces(
        obj.name, top["indices"], "roof", category="building_part",
        confidence=0.98, source="test_visual_review",
        expected_mesh_fingerprint=top["mesh_fingerprint"],
    )
    assert result["part"]["label"] == "roof", result
    assert len(result["annotated_face_indices"]) == 1, result

    obj.name = "Renamed Cube"
    report = list_mesh_parts(obj.name)
    assert len(report["parts"]) == 1, report
    assert report["parts"][0]["label"] == "roof", report
    assert report["parts"][0]["face_count"] == 1, report
    assert report["parts"][0]["face_indices"] == top["indices"], report

    try:
        annotate_mesh_faces(obj.name, [0], "stale", expected_mesh_fingerprint="stale")
    except ValueError as exc:
        assert "fingerprint mismatch" in str(exc).lower(), str(exc)
    else:
        raise AssertionError("Stale mesh fingerprint was accepted")
    print("PERSISTENT SEMANTIC MESH LABEL VALIDATION PASSED")


if __name__ == "__main__":
    main()
