# Cloud 3D Studio

A phone-first, GitHub Actions-powered Blender pipeline. No desktop computer is required for normal use: edit the scene script in ChatGPT, commit it here, then run the workflow from GitHub.

## Pipeline

- Blender runs headlessly on a GitHub-hosted Ubuntu runner (CPU rendering; no dedicated GPU is guaranteed).
- Saves a native `.blend` project.
- Exports GLB, glTF, FBX, OBJ and STL.
- Produces a PNG preview and a ZIP artifact.

## First run

1. Open **Actions → Cloud 3D Studio → Run workflow**.
2. Keep the default output name or enter another simple name.
3. Start the workflow.
4. Open the completed run and download the **3d-studio-output** artifact.

## Creating a new scene

Edit `blender/scripts/build_scene.py`. ChatGPT can prepare complete Blender Python scenes and update this file through the connected GitHub integration.

## Quality notes

The starter scene uses Blender Eevee for a practical CPU-friendly preview. Complex scenes and high-resolution textures increase runtime and artifact size. GitHub-hosted runners do not guarantee a GPU, so "maximum quality" is a content/asset target, not a promise of GPU render speed.

## Formats

- BLEND: editable native Blender project
- GLB: packed binary glTF
- GLTF: glTF scene export
- FBX: interchange
- OBJ: mesh interchange
- STL: geometry export (materials/textures are not preserved)
