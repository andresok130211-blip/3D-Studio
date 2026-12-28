"""Native .blend checkpoints, scene comparison, and guarded restoration.

Version snapshots are real Blender project files stored beside the source
project in <project>.cloud3d_versions/. Metadata and compact scene reports are
kept as JSON so versions can be listed and compared without opening them.
"""
import hashlib
import json
import os
import re
import shutil
from datetime import datetime, timezone

import bpy

from scene_introspection import build_scene_report
from project_memory import ensure_project_memory

VERSION_SCHEMA = "1.0"


def _now():
    return datetime.now(timezone.utc).isoformat()


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _project_paths():
    project_file = bpy.data.filepath
    if not project_file or not os.path.isfile(project_file):
        raise ValueError("Version control requires a saved .blend project")
    project_file = os.path.abspath(project_file)
    scene = bpy.context.scene
    metadata = ensure_project_memory(scene)
    project_id = metadata["project_id"]
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", project_id)
    root = os.path.splitext(project_file)[0] + ".cloud3d_versions"
    if not safe_id:
        raise ValueError("Project has no valid project ID")
    return project_file, root, project_id


def _manifest_path(root):
    return os.path.join(root, "manifest.json")


def _read_manifest(root, project_id):
    path = _manifest_path(root)
    if not os.path.isfile(path):
        return {
            "schema_version": VERSION_SCHEMA,
            "kind": "blender_ai_version_manifest",
            "project_id": project_id,
            "versions": [],
        }
    with open(path, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    if not isinstance(manifest, dict) or manifest.get("kind") != "blender_ai_version_manifest":
        raise ValueError("Version manifest is invalid")
    if manifest.get("project_id") != project_id:
        raise ValueError("Version manifest belongs to a different project")
    if not isinstance(manifest.get("versions"), list):
        raise ValueError("Version manifest has an invalid versions list")
    return manifest


def _write_json_atomic(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def create_version(label="", scene=None):
    """Save a full .blend checkpoint without changing the active project path."""
    if scene is None:
        scene = bpy.context.scene
    project_file, root, project_id = _project_paths()
    if not isinstance(label, str) or len(label) > 120:
        raise ValueError("Version label must be a string up to 120 characters")
    manifest = _read_manifest(root, project_id)
    os.makedirs(root, exist_ok=True)
    sequence = max(
        [int(item.get("sequence", 0)) for item in manifest["versions"] if isinstance(item, dict)] or [0]
    ) + 1
    version_id = "v%06d" % sequence
    filename = version_id + ".blend"
    snapshot_path = os.path.join(root, filename)
    report_path = os.path.join(root, version_id + ".scene.json")
    report = build_scene_report()
    # copy=True writes a checkpoint but keeps the active .blend filepath.
    bpy.ops.wm.save_as_mainfile(filepath=snapshot_path, copy=True, compress=False)
    if not os.path.isfile(snapshot_path) or os.path.getsize(snapshot_path) == 0:
        raise RuntimeError("Blender did not create the version checkpoint")
    _write_json_atomic(report_path, report)
    entry = {
        "version_id": version_id,
        "sequence": sequence,
        "label": label.strip() or "Checkpoint %d" % sequence,
        "created_at": _now(),
        "blend_file": filename,
        "scene_report": os.path.basename(report_path),
        "sha256": _sha256(snapshot_path),
        "object_count": report["scene"]["object_count"],
        "material_count": report["scene"]["material_count"],
        "active_camera": report["scene"]["active_camera"],
    }
    manifest["versions"].append(entry)
    manifest["updated_at"] = _now()
    _write_json_atomic(_manifest_path(root), manifest)
    return {
        "kind": "blender_ai_version",
        "project_id": project_id,
        "project_file": project_file,
        "version": entry,
        "version_count": len(manifest["versions"]),
        "storage": root,
        "active_project_path_unchanged": bpy.data.filepath == project_file,
    }


def list_versions():
    """List saved checkpoints newest first."""
    project_file, root, project_id = _project_paths()
    manifest = _read_manifest(root, project_id)
    versions = list(reversed(manifest["versions"]))
    return {
        "kind": "blender_ai_version_list",
        "project_id": project_id,
        "project_file": project_file,
        "version_count": len(versions),
        "versions": versions,
        "storage": root,
    }


def _find_version(root, manifest, version_id):
    matches = [item for item in manifest["versions"]
               if isinstance(item, dict) and item.get("version_id") == version_id]
    if len(matches) != 1:
        raise ValueError("Unknown or ambiguous version ID: " + str(version_id))
    entry = matches[0]
    for field in ("blend_file", "scene_report"):
        name = entry.get(field)
        if not isinstance(name, str) or os.path.basename(name) != name:
            raise ValueError("Version manifest contains an unsafe path")
    blend_path = os.path.abspath(os.path.join(root, entry["blend_file"]))
    report_path = os.path.abspath(os.path.join(root, entry["scene_report"]))
    if os.path.commonpath([os.path.abspath(root), blend_path]) != os.path.abspath(root):
        raise ValueError("Version path escapes the version directory")
    if not os.path.isfile(blend_path) or not os.path.isfile(report_path):
        raise FileNotFoundError("Version checkpoint or scene report is missing")
    if _sha256(blend_path) != entry.get("sha256"):
        raise ValueError("Version checkpoint checksum does not match the manifest")
    with open(report_path, "r", encoding="utf-8") as handle:
        report = json.load(handle)
    return entry, blend_path, report


def _object_map(report):
    result = {}
    for item in report.get("objects", []):
        object_id = item.get("id")
        key = ("id:" + object_id) if object_id else ("name:" + item.get("name", "") + "|" + item.get("type", ""))
        if key in result:
            key += "|duplicate:" + item.get("name", "")
        result[key] = item
    return result


def compare_versions(from_version, to_version):
    """Compare two saved scene reports without opening either .blend file."""
    _, root, project_id = _project_paths()
    manifest = _read_manifest(root, project_id)
    from_entry, _, before = _find_version(root, manifest, from_version)
    to_entry, _, after = _find_version(root, manifest, to_version)
    before_objects = _object_map(before)
    after_objects = _object_map(after)
    added = []
    removed = []
    changed = []
    for key in sorted(set(after_objects) - set(before_objects)):
        item = after_objects[key]
        added.append({"object_id": item.get("id"), "name": item.get("name"), "type": item.get("type")})
    for key in sorted(set(before_objects) - set(after_objects)):
        item = before_objects[key]
        removed.append({"object_id": item.get("id"), "name": item.get("name"), "type": item.get("type")})
    fields = (
        "name", "type", "parent", "location_world", "rotation_euler_degrees",
        "scale", "dimensions", "visible_viewport", "visible_render",
        "materials", "modifiers", "mesh", "curve", "text", "light", "camera",
        "bounds_world",
    )
    for key in sorted(set(before_objects) & set(after_objects)):
        old = before_objects[key]
        new = after_objects[key]
        differences = {
            field: {"from": old.get(field), "to": new.get(field)}
            for field in fields if old.get(field) != new.get(field)
        }
        if differences:
            changed.append({
                "object_id": new.get("id") or old.get("id"),
                "name_from": old.get("name"),
                "name_to": new.get("name"),
                "type": new.get("type"),
                "changes": differences,
            })
    before_scene = before.get("scene", {})
    after_scene = after.get("scene", {})
    scene_fields = ("name", "frame_current", "frame_start", "frame_end",
                    "render_engine", "resolution", "active_camera",
                    "object_count", "collection_count", "material_count", "world")
    scene_changes = {
        field: {"from": before_scene.get(field), "to": after_scene.get(field)}
        for field in scene_fields if before_scene.get(field) != after_scene.get(field)
    }
    return {
        "kind": "blender_ai_version_diff",
        "project_id": project_id,
        "from_version": {"version_id": from_entry["version_id"], "label": from_entry["label"]},
        "to_version": {"version_id": to_entry["version_id"], "label": to_entry["label"]},
        "summary": {
            "added_objects": len(added),
            "removed_objects": len(removed),
            "changed_objects": len(changed),
            "scene_properties_changed": len(scene_changes),
        },
        "added": added,
        "removed": removed,
        "changed": changed,
        "scene_changes": scene_changes,
    }


def restore_version(version_id, confirm=False):
    """Restore a checkpoint to the current project path with a recovery copy.

    This overwrites the on-disk project only after an explicit confirmation
    flag and first creates a full backup of the current in-memory Blender state.
    """
    if confirm is not True:
        raise ValueError("Restoration requires explicit confirm=True")
    project_file, root, project_id = _project_paths()
    manifest = _read_manifest(root, project_id)
    entry, snapshot_path, _ = _find_version(root, manifest, version_id)
    recovery_dir = os.path.join(root, "recovery")
    os.makedirs(recovery_dir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    recovery_path = os.path.join(recovery_dir, "before-restore-" + stamp + ".blend")
    # Capture current in-memory state, including edits not yet saved to disk.
    bpy.ops.wm.save_as_mainfile(filepath=recovery_path, copy=True, compress=False)
    if not os.path.isfile(recovery_path) or os.path.getsize(recovery_path) == 0:
        raise RuntimeError("Could not create recovery copy; restoration aborted")
    try:
        shutil.copy2(snapshot_path, project_file)
        bpy.ops.wm.open_mainfile(filepath=project_file)
    except Exception as restore_error:
        try:
            shutil.copy2(recovery_path, project_file)
            bpy.ops.wm.open_mainfile(filepath=project_file)
        except Exception as recovery_error:
            raise RuntimeError(
                "Restore failed: " + str(restore_error)
                + "; recovery also failed: " + str(recovery_error)
                + "; recovery file: " + recovery_path
            )
        raise RuntimeError("Restore failed; original project recovered from " + recovery_path + ": " + str(restore_error))
    return {
        "kind": "blender_ai_version_restore",
        "project_id": project_id,
        "restored_version": {"version_id": entry["version_id"], "label": entry["label"]},
        "project_file": project_file,
        "recovery_file": recovery_path,
        "restored": True,
    }
