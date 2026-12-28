"""Smoke test for the shared JSON bridge used by external AI agents."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ai_bridge import build_inspection_payload
from project_memory import build_agent_context, build_project_memory_report
from mesh_geometry_inspection import build_mesh_geometry_report
from scene_api import apply_operations


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    payload = build_inspection_payload()
    assert payload["kind"] == "blender_ai_inspection"
    assert payload["scene"]["scene"]["object_count"] == 1
    assert payload["operation_catalog"]["kind"] == "blender_operation_catalog"
    assert payload["node_graphs"]["report_kind"] == "blender_node_graph_inventory"
    assert payload["project_memory"]["kind"] == "blender_ai_project_memory"
    assert payload["project_memory"]["project"]["project_id"]
    context = build_agent_context(limit=5)
    assert context["kind"] == "blender_ai_agent_context"
    assert context["project"]["project_id"] == payload["project_memory"]["project"]["project_id"]
    assert build_project_memory_report(limit=5)["history_count"] == 0
    apply_operations({"operations": [{"op": "assign_ai_ids"}]})
    geometry = build_mesh_geometry_report("Cube", max_elements=3)
    assert geometry["kind"] == "blender_mesh_geometry"
    assert geometry["counts"] == {"vertices": 8, "edges": 12, "faces": 6}
    assert len(geometry["vertices"]) == 3 and geometry["ranges"]["vertices"]["truncated"]
    by_id = build_mesh_geometry_report(geometry["object"]["ai_object_id"], max_elements=2)
    assert len(by_id["edges"]) == 2
    print("AI BRIDGE SCENE AND MESH INSPECTION VALIDATION PASSED")


if __name__ == "__main__":
    main()
