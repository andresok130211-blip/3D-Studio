# Cloud 3D Studio

A phone-first, GitHub Actions-powered Blender pipeline. No desktop computer is required for normal use: edit the scene script in ChatGPT, commit it here, then run the workflow from GitHub.

## Pipeline

- Blender runs headlessly on a GitHub-hosted Ubuntu runner (CPU rendering; no dedicated GPU is guaranteed).
- Saves a native, editable `.blend` project and exports GLB, glTF, FBX, OBJ and STL.
- Produces a high-resolution 1920×1440 hero preview plus front and side preview images.
- Writes JSON metadata with Blender version, scene object counts, mesh statistics and output file sizes.
- Packs available image resources into the native Blender project.

## First run

1. Open **Actions → Cloud 3D Studio → Run workflow**.
2. Keep the default output name or enter another simple name.
3. Start the workflow.
4. Open the completed run and download the **3d-studio-output** artifact.

## Creating a custom scene

Edit `blender/scripts/build_scene.py`. ChatGPT can prepare complete Blender Python scenes and update this file through the connected GitHub integration. The current starter scene is a presentation-quality editable sample; it is not a model generator for arbitrary prompts yet.

## Quality and performance

The starter scene uses Eevee with AgX color management, soft area lighting, smooth hero geometry, a beveled display pedestal and multi-angle previews. The workflow is configured for practical CPU rendering. Complex scenes, high-resolution textures and extra render views increase runtime and artifact size. GitHub-hosted runners do not guarantee a GPU, so maximum quality is not a promise of GPU render speed.

## Formats

- BLEND: editable native Blender project
- GLB: packed binary glTF
- GLTF: glTF scene export (with supporting resource files)
- FBX: interchange
- OBJ: mesh interchange
- STL: mesh geometry export (materials and textures are not preserved)
- PNG: hero, front and side previews
- JSON: scene statistics and artifact manifest

## Notes

The exported STL contains mesh geometry only. Cameras and lights are excluded. The other scene interchange formats preserve the complete scene according to each format's capabilities.
