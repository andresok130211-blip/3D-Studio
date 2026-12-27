"""End-to-end smoke test for AI task execution and acceptance verification."""
import os
import sys
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ai_task_runner import run_ai_task


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    task = {
        "schema_version": "1.0",
        "task_id": "ci-native-cube",
        "operations": {"operations": [
            {"op": "add_primitive", "primitive": "CUBE", "name": "AI Contract Cube"}
        ]},
        "acceptance": {
            "required_objects": ["AI Contract Cube"],
            "object_types": {"AI Contract Cube": "MESH"},
            "minimum_faces": {"AI Contract Cube": 6},
            "min_mesh_count": 1,
        },
    }
    result = run_ai_task(task)
    assert result["status"] == "verified", result
    assert result["verification"]["passed"]
    assert bpy.context.scene.objects.get("AI Contract Cube") is not None
    assert bpy.context.scene.get("ai_task_result_json")

    before_count = len(bpy.context.scene.objects)
    try:
        run_ai_task({
            "task_id": "ci-invalid-preflight",
            "operations": {"operations": [{"op": "missing_operation"}]},
        })
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid operation should fail preflight")
    assert len(bpy.context.scene.objects) == before_count, "Preflight must not mutate the scene"
    print("AI TASK RUNNER VALIDATION PASSED:", result["task_id"])


if __name__ == "__main__":
    main()
