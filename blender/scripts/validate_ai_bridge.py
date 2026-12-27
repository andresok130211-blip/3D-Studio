"""Smoke test for the shared JSON bridge used by external AI agents."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ai_bridge import build_inspection_payload


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    payload = build_inspection_payload()
    assert payload["kind"] == "blender_ai_inspection"
    assert payload["scene"]["scene"]["object_count"] == 1
    assert payload["operation_catalog"]["kind"] == "blender_operation_catalog"
    assert payload["node_graphs"]["report_kind"] == "blender_node_graph_inventory"
    print("AI BRIDGE INSPECTION VALIDATION PASSED")


if __name__ == "__main__":
    main()
