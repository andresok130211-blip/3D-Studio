"""End-to-end tests for native Blender version checkpoints and restoration."""
import os
import shutil
import sys
import tempfile

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from project_versions import create_version, list_versions, compare_versions, restore_version


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    cube = bpy.context.object
    cube.name = "Version Cube"

    handle = tempfile.NamedTemporaryFile(prefix="cloud3d-version-test-", suffix=".blend", delete=False)
    project_path = handle.name
    handle.close()
    os.remove(project_path)
    bpy.ops.wm.save_as_mainfile(filepath=project_path, check_existing=False, compress=False)

    first = create_version("Initial cube")
    assert first["version"]["version_id"] == "v000001", first
    assert first["active_project_path_unchanged"]
    assert os.path.abspath(bpy.data.filepath) == os.path.abspath(project_path)

    cube = bpy.context.scene.objects.get("Version Cube")
    cube.scale = (2.0, 1.0, 1.0)
    bpy.context.view_layer.update()
    second = create_version("Widened cube")
    assert second["version"]["version_id"] == "v000002", second

    versions = list_versions()
    assert versions["version_count"] == 2
    assert versions["versions"][0]["version_id"] == "v000002"

    diff = compare_versions("v000001", "v000002")
    assert diff["summary"]["changed_objects"] == 1, diff
    assert diff["changed"][0]["changes"]["scale"]["from"] != diff["changed"][0]["changes"]["scale"]["to"]

    try:
        restore_version("v000001", confirm=False)
    except ValueError as exc:
        assert "explicit confirm" in str(exc).lower()
    else:
        raise AssertionError("Restore must require explicit confirmation")

    restored = restore_version("v000001", confirm=True)
    assert restored["restored"] is True, restored
    assert os.path.abspath(bpy.data.filepath) == os.path.abspath(project_path)
    restored_cube = bpy.context.scene.objects.get("Version Cube")
    assert restored_cube is not None
    assert all(abs(float(value) - 1.0) < 1e-5 for value in restored_cube.scale), tuple(restored_cube.scale)
    assert os.path.isfile(restored["recovery_file"])
    print("BLENDER PROJECT VERSIONING VALIDATION PASSED:", diff["summary"])

    version_root = os.path.splitext(project_path)[0] + ".cloud3d_versions"
    shutil.rmtree(version_root, ignore_errors=True)
    os.remove(project_path)


if __name__ == "__main__":
    main()
