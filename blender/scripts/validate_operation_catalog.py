"""Smoke tests for the machine-readable Blender operation contract."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from operation_catalog import get_operation_catalog, validate_operation_batch


def main():
    catalog = get_operation_catalog()
    assert catalog["kind"] == "blender_operation_catalog"
    assert "add_mesh" in catalog["operations"]
    assert "import_model" in catalog["operations"]
    assert "mesh_edit" in catalog["operations"]
    json.dumps(catalog, allow_nan=False)

    valid = validate_operation_batch({"operations": [
        {"op": "add_mesh", "vertices": [], "faces": []},
        {"op": "transform", "object": "Cube", "location": [0, 0, 0]},
        {"op": "mesh_edit", "object": "Cube", "action": "inset_faces", "indices": [0]},
    ]})
    assert valid["valid"], valid

    invalid = validate_operation_batch({"operations": [
        {"op": "made_up_operation"},
        {"op": "add_mesh", "vertices": []},
    ]})
    assert not invalid["valid"]
    assert len(invalid["errors"]) == 2
    print("AI OPERATION CATALOG VALIDATION PASSED:", len(catalog["operations"]), "operations")


if __name__ == "__main__":
    main()
