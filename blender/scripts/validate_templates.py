"""Smoke-test every procedural model family and material palette in Blender."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
from model_factory import BUILDERS, build_model


STYLES = ("realistic", "colorful", "minimal", "industrial")
PROMPTS = {
    "aircraft": "passenger airplane",
    "building": "airport terminal building",
    "car": "modern car",
    "ship": "passenger ship",
    "tree": "pine tree",
    "drone": "quadcopter drone",
    "furniture": "modern chair",
    "robot": "friendly robot",
    "train": "passenger train",
    "rocket": "space rocket",
    "wind_turbine": "wind turbine",
    "product": "smartphone device",
}


def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def validate():
    tested = 0
    for style in STYLES:
        for expected_kind in BUILDERS:
            clear_scene()
            actual_kind, _materials = build_model(PROMPTS[expected_kind], style)
            if actual_kind != expected_kind:
                raise RuntimeError(
                    "Prompt classifier mismatch: expected %s, got %s"
                    % (expected_kind, actual_kind)
                )
            meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
            if not meshes:
                raise RuntimeError("%s / %s created no mesh objects" % (expected_kind, style))
            vertices = sum(len(obj.data.vertices) for obj in meshes)
            polygons = sum(len(obj.data.polygons) for obj in meshes)
            if vertices < 8 or polygons < 6:
                raise RuntimeError(
                    "%s / %s produced incomplete geometry (%s vertices, %s polygons)"
                    % (expected_kind, style, vertices, polygons)
                )
            for obj in meshes:
                if len(obj.data.vertices) and max(obj.dimensions) <= 0:
                    raise RuntimeError(
                        "%s / %s contains a zero-sized mesh: %s"
                        % (expected_kind, style, obj.name)
                    )
            print(
                "VALID %s | %s | %s meshes | %s vertices | %s polygons"
                % (expected_kind, style, len(meshes), vertices, polygons)
            )
            tested += 1
    clear_scene()
    print("TEMPLATE VALIDATION PASSED: %s model/style combinations" % tested)


if __name__ == "__main__":
    validate()
