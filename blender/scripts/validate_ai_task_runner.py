"""End-to-end smoke test for AI task execution and acceptance verification."""
import json
import os
import sys
import tempfile
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ai_task_runner import run_ai_task
from project_memory import build_project_memory_report, build_agent_context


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
            "minimum_vertices": {"AI Contract Cube": 8},
            "maximum_non_manifold_edges": {"AI Contract Cube": 0},
            "require_uvs": ["AI Contract Cube"],
            "min_mesh_count": 1,
        },
    }
    result = run_ai_task(task)
    assert result["status"] == "verified", result
    assert result["verification"]["passed"]
    assert bpy.context.scene.objects.get("AI Contract Cube") is not None
    assert bpy.context.scene.get("ai_task_result_json")

    # Durable identity criteria must continue to resolve after an object rename.
    from scene_introspection import build_scene_report
    cube = bpy.context.scene.objects.get("AI Contract Cube")
    cube_id = cube.get("_ai_object_id")
    assert isinstance(cube_id, str) and cube_id
    cube.name = "Renamed Contract Cube"
    identity_result = run_ai_task({
        "task_id": "ci-identity-criteria",
        "operations": {"operations": []},
        "acceptance": {
            "required_object_ids": [cube_id],
            "object_types_by_id": {cube_id: "MESH"},
        },
    })
    assert identity_result["status"] == "verified", identity_result
    identity_report = build_scene_report()
    assert identity_report["object_id_index"][cube_id]["unique"] is True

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

    # Destructive operations must be rejected before touching the scene unless
    # the task envelope carries an explicit effect-level approval.
    try:
        run_ai_task({
            "task_id": "ci-unapproved-delete",
            "operations": {"operations": [{"op": "delete", "object": "Renamed Contract Cube"}]},
        })
    except ValueError as exc:
        assert "Explicit approval required" in str(exc), str(exc)
    else:
        raise AssertionError("Destructive operation should require explicit approval")
    assert bpy.context.scene.objects.get("Renamed Contract Cube") is not None

    approved = run_ai_task({
        "task_id": "ci-approved-delete",
        "approved_effects": ["destructive"],
        "operations": {"operations": [{"op": "delete", "object": "Renamed Contract Cube"}]},
    })
    assert approved["preflight"]["approval"]["passed"]
    assert bpy.context.scene.objects.get("Renamed Contract Cube") is None

    # Nested node deletion must be discovered by task preflight and receive
    # the same task-level approval as scene object deletion.
    material = bpy.data.materials.new("AI Approval Material")
    material.use_nodes = True
    removable = material.node_tree.nodes.new("ShaderNodeMath")
    removable.name = "Approval Test Node"
    node_task = {
        "task_id": "ci-node-delete-approval",
        "operations": {"operations": [{
            "op": "node_graph_edit",
            "owner_kind": "MATERIAL",
            "owner_name": material.name,
            "operations": [{"action": "remove_node", "node_name": removable.name}],
        }]},
    }
    try:
        run_ai_task(node_task)
    except ValueError as exc:
        assert "Explicit approval required" in str(exc), str(exc)
    else:
        raise AssertionError("Nested destructive node edit must require task approval")
    assert material.node_tree.nodes.get("Approval Test Node") is not None

    node_task["approved_effects"] = ["destructive"]
    node_result = run_ai_task(node_task)
    assert node_result["preflight"]["approval"]["required_effects"] == ["destructive"]
    assert material.node_tree.nodes.get("Approval Test Node") is None

    # Atomic mode must restore the complete saved project after a late failure.
    handle = tempfile.NamedTemporaryFile(prefix="cloud3d-atomic-test-", suffix=".blend", delete=False)
    saved_project = handle.name
    handle.close()
    bpy.ops.wm.save_as_mainfile(filepath=saved_project, check_existing=False, compress=False)
    original_count = len(bpy.context.scene.objects)
    try:
        run_ai_task({
            "task_id": "ci-atomic-rollback",
            "atomic": True,
            "approved_effects": ["destructive"],
            "operations": {"operations": [
                {"op": "add_primitive", "primitive": "CUBE", "name": "Atomic Partial Cube"},
                {"op": "delete", "object": "Object That Does Not Exist"},
            ]},
        })
    except Exception:
        pass
    else:
        raise AssertionError("Atomic task with a late execution failure should fail")
    assert len(bpy.context.scene.objects) == original_count, "Atomic rollback did not restore object count"
    assert bpy.context.scene.objects.get("Atomic Partial Cube") is None, "Partial mutation survived rollback"
    assert os.path.abspath(bpy.data.filepath) == os.path.abspath(saved_project), bpy.data.filepath
    if os.path.exists(saved_project):
        os.remove(saved_project)
    # Multi-agent handoff metadata must survive as a structured result and
    # as a scene-level packet that the next agent can retrieve.
    handoff_result = run_ai_task({
        "task_id": "ci-agent-handoff",
        "agent_id": "ci-builder",
        "role": "builder",
        "parent_task_id": "ci-parent-task",
        "context_refs": ["scene://snapshot-001", "task://ci-parent-task"],
        "artifacts": [{
            "kind": "preview",
            "ref": "artifact://preview.png",
            "description": "Rendered preview awaiting reviewer inspection."
        }],
        "handoff": {
            "status": "needs_review",
            "summary": "Native scene edit completed; visual review is next.",
            "next_role": "reviewer",
            "findings": ["Task acceptance checks passed."],
            "unresolved_issues": ["Visual quality has not been reviewed."],
            "recommended_actions": ["Render and inspect the scene preview."]
        },
        "operations": {"operations": []}
    })
    packet = handoff_result["handoff_packet"]
    assert handoff_result["agent"]["role"] == "builder"
    assert packet["status"] == "needs_review"
    assert packet["next_role"] == "reviewer"
    assert packet["context_refs"] == ["scene://snapshot-001", "task://ci-parent-task"]
    assert packet["artifacts"][0]["kind"] == "preview"
    assert packet["changeset"]["operation_count"] == 0
    stored_packet = json.loads(bpy.context.scene["ai_agent_handoff_json"])
    assert stored_packet["summary"] == packet["summary"]

    # Project memory is embedded in the .blend and survives closing/reopening.
    memory = build_project_memory_report(limit=10)
    project_id = memory["project"]["project_id"]
    assert project_id and memory["history_count"] >= 5, memory
    assert memory["history"][0]["task_id"] == "ci-agent-handoff", memory["history"][0]
    assert memory["project"]["last_task_id"] == "ci-agent-handoff"
    assert all(item["status"] == "verified" for item in memory["history"])
    context = build_agent_context(limit=3)
    assert context["project"]["project_id"] == project_id
    assert len(context["recent_history"]) == 3
    assert context["recent_history"][0]["task_id"] == "ci-agent-handoff"
    memory_file = tempfile.NamedTemporaryFile(prefix="cloud3d-memory-test-", suffix=".blend", delete=False)
    memory_project_path = memory_file.name
    memory_file.close()
    bpy.ops.wm.save_as_mainfile(filepath=memory_project_path, check_existing=False, compress=False)
    bpy.ops.wm.open_mainfile(filepath=memory_project_path)
    restored_memory = build_project_memory_report(limit=10)
    assert restored_memory["project"]["project_id"] == project_id
    assert restored_memory["history_count"] == memory["history_count"]
    assert restored_memory["history"][0]["task_id"] == "ci-agent-handoff"
    os.remove(memory_project_path)

    print("AI TASK RUNNER VALIDATION PASSED:", result["task_id"], node_result["task_id"], "atomic rollback")


if __name__ == "__main__":
    main()
