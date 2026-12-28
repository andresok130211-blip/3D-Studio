"""Portable JSON bridge for any AI agent controlling a real Blender process.

Run with:
  blender --background project.blend --python ai_bridge.py -- inspect
  blender --background project.blend --python ai_bridge.py -- catalog
  blender --background project.blend --python ai_bridge.py -- run --task-file task.json

The bridge uses stdout for one JSON response and never starts a network listener.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from operation_catalog import get_operation_catalog
from scene_introspection import build_scene_report
from node_graph_introspection import build_node_graph_report
from mesh_geometry_inspection import build_mesh_geometry_report
from mesh_semantic_analysis import build_mesh_analysis_report
from mesh_semantic_selection import select_mesh_elements
from mesh_semantic_labels import annotate_mesh_faces, list_mesh_parts
from mesh_semantic_graph import build_scene_semantic_graph
from visual_mesh_projection import project_mesh_faces
from mesh_visual_mapping import raycast_screen_points, project_mesh_face_centers
from mesh_segmentation_mapping import map_segmentation_polygon
from visual_edit_planner import build_visual_edit_plan
from ai_task_runner import run_ai_task
from project_memory import build_project_memory_report, build_agent_context
from project_versions import create_version, list_versions, compare_versions, restore_version


def build_inspection_payload():
    return {
        "protocol_version": "1.0",
        "kind": "blender_ai_inspection",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scene": build_scene_report(),
        "node_graphs": build_node_graph_report(),
        "operation_catalog": get_operation_catalog(),
        "project_memory": build_project_memory_report(),
    }


def execute_task_file(task_file):
    with open(task_file, "r", encoding="utf-8") as handle:
        task = json.load(handle)
    return run_ai_task(task)


def _arguments():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="JSON bridge for AI agents operating Blender")
    parser.add_argument("command", choices=("inspect", "catalog", "run", "geometry", "mesh-analysis", "mesh-select", "semantic-label", "semantic-parts", "semantic-graph", "visual-raycast", "visual-project", "mesh-project", "segment-map", "plan-segment-edit", "memory", "context", "version-create", "version-list", "version-diff", "version-restore"))
    parser.add_argument("--task-file", default="ai_task.json")
    parser.add_argument("--object", default="", help="Object name or _ai_object_id for geometry inspection")
    parser.add_argument("--max-elements", type=int, default=2000)
    parser.add_argument("--max-component-details", type=int, default=200, help="Maximum connected-component summaries in mesh analysis")
    parser.add_argument("--element-type", choices=("vertices", "edges", "faces"), default="faces")
    parser.add_argument("--criteria-json", default="{}", help="JSON semantic selector criteria")
    parser.add_argument("--max-results", type=int, default=2000)
    parser.add_argument("--face-indices-json", default="[]", help="JSON array of face indices for semantic annotation")
    parser.add_argument("--category", default="", help="Optional semantic part category")
    parser.add_argument("--confidence", type=float, default=1.0, help="AI annotation confidence from 0 to 1")
    parser.add_argument("--source", default="ai_inference", help="Annotation provenance")
    parser.add_argument("--expected-mesh-fingerprint", default="", help="Optional stale-snapshot guard")
    parser.add_argument("--include-unlabeled", action="store_true", help="Include unassigned mesh regions in semantic graph")
    parser.add_argument("--camera", default="", help="Camera object name for mesh projection; defaults to scene camera")
    parser.add_argument("--max-faces", type=int, default=5000, help="Maximum projected mesh faces")
    parser.add_argument("--no-projected-vertices", action="store_true", help="Omit per-face projected vertex coordinates")
    parser.add_argument("--screen-points-json", default="[]", help="JSON array of normalized image points")
    parser.add_argument("--mask-polygon-json", default="[]", help="JSON array of normalized [x,y] segmentation contour points")
    parser.add_argument("--mapping-file", default="", help="JSON segmentation mapping report for visual edit planning")
    parser.add_argument("--edit-spec-json", default="{}", help="JSON edit operation specification for visual planning")
    parser.add_argument("--min-coverage", type=float, default=0.0, help="Minimum segmentation coverage required for a face to enter the edit plan")
    parser.add_argument("--allow-truncated", action="store_true", help="Explicitly allow planning from a truncated segmentation mapping")
    parser.add_argument("--atomic", action="store_true", help="Mark the generated task for atomic execution (requires a saved .blend project)")
    parser.add_argument("--min-overlap", type=float, default=0.25, help="Minimum sampled face coverage by segmentation mask")
    parser.add_argument("--sample-grid", type=int, default=12, help="Per-face sampling grid from 2 to 32")
    parser.add_argument("--visible-only", action="store_true", help="Keep faces whose centers pass camera ray visibility checks")
    parser.add_argument("--max-distance", type=float, default=100000.0, help="Maximum ray distance")
    parser.add_argument("--vertex-start", type=int, default=0)
    parser.add_argument("--edge-start", type=int, default=0)
    parser.add_argument("--face-start", type=int, default=0)
    parser.add_argument("--output-file", default="")
    parser.add_argument("--limit", type=int, default=12, help="Maximum recent project history events")
    parser.add_argument("--label", default="", help="Human-readable version label")
    parser.add_argument("--from-version", default="", help="Source version ID for comparison")
    parser.add_argument("--to-version", default="", help="Target version ID for comparison")
    parser.add_argument("--version-id", default="", help="Version ID for restoration")
    parser.add_argument("--confirm-restore", action="store_true", help="Confirm overwriting the current project with a saved version")
    return parser.parse_args(argv)


def main():
    args = _arguments()
    try:
        if args.command == "inspect":
            response = build_inspection_payload()
        elif args.command == "catalog":
            response = {
                "protocol_version": "1.0",
                "kind": "blender_ai_operation_catalog",
                "operation_catalog": get_operation_catalog(),
            }
        elif args.command == "memory":
            response = build_project_memory_report(limit=args.limit)
        elif args.command == "context":
            response = build_agent_context(limit=args.limit)
        elif args.command == "version-create":
            response = create_version(label=args.label)
        elif args.command == "version-list":
            response = list_versions()
        elif args.command == "version-diff":
            if not args.from_version or not args.to_version:
                raise ValueError("version-diff requires --from-version and --to-version")
            response = compare_versions(args.from_version, args.to_version)
        elif args.command == "version-restore":
            if not args.version_id:
                raise ValueError("version-restore requires --version-id")
            response = restore_version(args.version_id, confirm=args.confirm_restore)
        elif args.command == "geometry":
            if not args.object:
                raise ValueError("geometry command requires --object")
            response = build_mesh_geometry_report(
                args.object, max_elements=args.max_elements,
                vertex_start=args.vertex_start, edge_start=args.edge_start,
                face_start=args.face_start,
            )
        elif args.command == "mesh-analysis":
            if not args.object:
                raise ValueError("mesh-analysis command requires --object")
            response = build_mesh_analysis_report(
                args.object, max_component_details=args.max_component_details,
            )
        elif args.command == "mesh-select":
            if not args.object:
                raise ValueError("mesh-select command requires --object")
            criteria = json.loads(args.criteria_json)
            if not isinstance(criteria, dict):
                raise ValueError("--criteria-json must decode to a JSON object")
            response = select_mesh_elements(
                args.object, args.element_type, criteria=criteria,
                max_results=args.max_results,
            )
        elif args.command == "semantic-label":
            if not args.object or not args.label:
                raise ValueError("semantic-label requires --object and --label")
            indices = json.loads(args.face_indices_json)
            if not isinstance(indices, list):
                raise ValueError("--face-indices-json must decode to a JSON array")
            response = annotate_mesh_faces(
                args.object, indices, args.label, category=args.category,
                confidence=args.confidence, source=args.source,
                expected_mesh_fingerprint=args.expected_mesh_fingerprint or None,
            )
        elif args.command == "semantic-parts":
            if not args.object:
                raise ValueError("semantic-parts command requires --object")
            response = list_mesh_parts(args.object)
        elif args.command == "semantic-graph":
            response = build_scene_semantic_graph(
                object_reference=args.object or None,
                include_unlabeled=args.include_unlabeled,
            )
        elif args.command == "mesh-project":
            if not args.object:
                raise ValueError("mesh-project command requires --object")
            response = project_mesh_faces(
                args.object, camera_reference=args.camera or None,
                max_faces=args.max_faces,
                include_vertices=not args.no_projected_vertices,
            )
        elif args.command == "segment-map":
            if not args.object:
                raise ValueError("segment-map command requires --object")
            contour = json.loads(args.mask_polygon_json)
            if not isinstance(contour, list):
                raise ValueError("--mask-polygon-json must decode to a JSON array")
            response = map_segmentation_polygon(
                args.object, contour, camera_reference=args.camera or None,
                min_overlap=args.min_overlap, sample_grid=args.sample_grid,
                max_faces=args.max_faces, visible_only=args.visible_only,
            )
        elif args.command == "plan-segment-edit":
            if not args.mapping_file:
                raise ValueError("plan-segment-edit requires --mapping-file")
            with open(args.mapping_file, "r", encoding="utf-8") as handle:
                mapping_report = json.load(handle)
            edit_spec = json.loads(args.edit_spec_json)
            if not isinstance(edit_spec, dict):
                raise ValueError("--edit-spec-json must decode to a JSON object")
            response = build_visual_edit_plan(
                mapping_report, edit_spec, min_coverage=args.min_coverage,
                allow_truncated=args.allow_truncated, atomic=args.atomic,
            )
        elif args.command == "visual-raycast":
            points = json.loads(args.screen_points_json)
            if not isinstance(points, list):
                raise ValueError("--screen-points-json must decode to a JSON array")
            response = raycast_screen_points(
                points, camera_reference=args.camera or None,
                object_reference=args.object or None, max_distance=args.max_distance,
            )
        elif args.command == "visual-project":
            if not args.object:
                raise ValueError("visual-project command requires --object")
            response = project_mesh_face_centers(
                args.object, camera_reference=args.camera or None,
                max_faces=args.max_faces,
            )
        else:
            response = execute_task_file(args.task_file)
        response = {"status": "success", "data": response}
    except Exception as exc:
        response = {
            "status": "error",
            "error": {"type": type(exc).__name__, "message": str(exc)},
        }
        print(json.dumps(response, ensure_ascii=False, allow_nan=False))
        raise SystemExit(1)

    encoded = json.dumps(response, ensure_ascii=False, allow_nan=False)
    if args.output_file:
        with open(args.output_file, "w", encoding="utf-8") as handle:
            handle.write(encoded + "\n")
    print(encoded)


if __name__ == "__main__":
    main()
