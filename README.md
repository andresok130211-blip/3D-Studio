# Cloud 3D Studio

A phone-first, GitHub Actions-powered Blender automation workspace. Blender itself runs in the cloud; ChatGPT can apply native Blender Python operations, save editable .blend projects and export interchange formats. No desktop computer is required for this cloud workflow.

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

## AI-first Blender architecture

The primary operator is an AI agent, not a human navigating a simplified imitation of Blender. Blender remains the source of truth: the agent inspects and edits the actual `bpy` scene, while the human can review the native `.blend` project and rendered previews.

The machine interface `blender/scripts/scene_introspection.py` produces a versioned JSON snapshot containing scene settings, timeline, collections, object transforms and dimensions, visibility, hierarchy, materials, modifiers, animation state, mesh topology counts, UV layers and world-space bounds. It also reports actionable diagnostics such as missing cameras/lights, empty meshes, missing materials and non-manifold edges.

Inspection is read-only. Each export's `_metadata.json` includes the snapshot under `ai_scene_report`, allowing an agent to inspect the actual result after a modelling pass instead of guessing from a prompt or thumbnail. The dedicated smoke test verifies that inspection does not mutate the scene.

The intended agent loop is: **understand the request → inspect the current scene → plan explicit Blender operations → execute through bpy → inspect again → render/check → revise → save and export**. Future work will add richer topology editing, node-graph inspection and editing, asset/library search, rigging and constraints, animation analysis, and a structured task/feedback protocol. Autonomous end-to-end operation is not claimed yet.

## Use Blender as Blender — native editing mode

Template mode is only an optional fast-start feature. The project also has a **native Blender mode**: it starts from Blender's own editable startup scene and executes explicit operations through Blender's Python API (`bpy`). It is not limited to a fixed model catalogue.

Choose **Actions → Cloud 3D Studio → Run workflow → Project mode: native**. The optional `operations_json` field accepts a list of scene-editing commands. Supported operations currently include:

- Create and transform mesh primitives or arbitrary vertex/face meshes; edit individual vertices; create 3D curves and paths; duplicate, delete and join objects.
- Add, configure and apply Bevel, Subdivision, Solidify, Mirror, Array, Weighted Normal, Decimate and Smooth modifiers.
- Create and assign physically based materials; add 3D text.
- Create collections and move objects between collections; change object origins.
- Import GLB/glTF, FBX, OBJ and STL files already present in the checked-out project.
- Create cameras and lights; set render engine, resolution, samples and measurement units.
- Create UV maps, smooth shading and object animation keyframes.

Example `operations_json`:

```json
{
  "operations": [
    {"op": "clear_scene"},
    {"op": "add_primitive", "primitive": "CUBE", "name": "Building Core", "location": [0, 0, 1], "scale": [3, 2, 2]},
    {"op": "add_modifier", "object": "Building Core", "modifier": "BEVEL", "name": "Rounded Edges", "settings": {"width": 0.08, "segments": 3}},
    {"op": "set_material", "object": "Building Core", "name": "Facade", "color": [0.22, 0.34, 0.48, 1], "metallic": 0.25, "roughness": 0.32},
    {"op": "keyframe", "object": "Building Core", "frame": 1, "location": [0, 0, 1]},
    {"op": "keyframe", "object": "Building Core", "frame": 48, "rotation_deg": [0, 0, 360]}
  ]
}
```

The output remains a native editable `.blend` file; GLB, glTF, FBX, OBJ and STL are additional exports. The command interface is deliberately bounded and validates operation names and settings before applying them.

**Important distinction:** GitHub Actions currently runs Blender headlessly in the cloud. This gives ChatGPT a way to edit real Blender scenes and return native project files, but it is not yet a live interactive Blender window in the Android browser. Sculpting, Grease Pencil drawing, the compositor and the Video Sequence Editor remain Blender-native capabilities that are not yet exposed as remote interactive controls here. The aim is to build a proper remote Blender workspace, not to claim that a list of templates replaces Blender's full interface.

## Generate a model from a text prompt

Open **Actions → Cloud 3D Studio → Run workflow** and provide:

- **Prompt:** describe one object or a complete environment scene in English or Russian (for example, "Airbus passenger aircraft", "modern airport terminal", "sports car", "yacht", "pine tree", "passenger train", "space rocket", "wind turbine", "complete airport scene", "city block with streets", "seaport harbor scene", "factory complex", or "premium technology device").
- **Style:** realistic, colorful, minimal, or industrial.
- **Quality:** draft, high, or ultra. Higher settings increase render time.

The current prompt engine is a deterministic procedural template generator. It recognizes sixteen template families: twelve individual asset types (aircraft, buildings, cars, ships, trees, drones, furniture, robots, trains, rockets, wind turbines, and generic products) plus four complete environments (airports, city blocks, harbors, and industrial sites), builds editable mesh parts, applies a selected material palette, automatically places the model or environment on a correctly sized display plinth, groups all mesh parts below a named root object in Blender, and frames the cameras to the generated dimensions. It is a real first step toward prompt-based modelling, but it does **not** yet understand every arbitrary object or create free-form geometry from natural language. For unusual concepts, a dedicated AI 3D service or a new Blender template will be needed.

The model factory lives in `blender/scripts/model_factory.py`; the scene, lighting, previews and exports are orchestrated by `blender/scripts/build_scene.py`. Before each render, the workflow runs `blender/scripts/validate_templates.py`, which smoke-tests all sixteen template families across all four material palettes (64 combinations), including minimum mesh-count and hierarchy checks for complete environments. ChatGPT can add templates and improve the geometry without requiring a desktop computer. A separate **Blender Template Checks** workflow runs automatically when Blender scripts change: it compiles the Python files, runs the 64 template checks, then performs a draft airport-scene export test covering BLEND, GLB, glTF, FBX, OBJ, STL and all four preview images.

## Quality and performance

Generated scenes use Eevee with AgX color management, scale-aware soft area lighting, a size-aware beveled display plinth, automatically framed cameras and multi-angle previews. Full environment templates include road layouts and markings, terminal and control-tower structures, buildings and facade glazing, trees and street furniture, shipping containers, cranes, industrial silos and pipework. They also receive an additional top-down plan preview alongside the hero, front and side views. The metadata includes model dimensions as well as mesh statistics. The workflow is configured for practical CPU rendering. Complex scenes, high-resolution textures and extra render views increase runtime and artifact size. GitHub-hosted runners do not guarantee a GPU, so maximum quality is not a promise of GPU render speed.

## Formats

- BLEND: editable native Blender project
- GLB: packed binary glTF
- GLTF: glTF scene export (with supporting resource files)
- FBX: interchange
- OBJ: mesh interchange
- STL: mesh geometry export (materials and textures are not preserved)
- PNG: hero, front and side previews
- JSON: scene statistics and artifact manifest


## Live Blender desktop (browser access)

The repository now includes a containerized **real Blender GUI** desktop under `remote-desktop/`. It starts Blender's graphical application in a virtual X11 display and streams that desktop to a browser using noVNC. Caddy is the only published entry point and adds HTTPS plus HTTP Basic Authentication; the VNC port is not published to the host.

This is a deployable server foundation, **not a hosted service that is already running**. GitHub Actions runners are temporary and cannot keep an interactive Blender desktop alive. To use the live GUI, deploy this stack on an always-on Linux cloud VM with Docker Engine and Compose, a DNS name pointing to the VM, and inbound TCP 80/443 enabled.

### Deploy on a cloud VM

1. Clone this repository on the VM and enter `remote-desktop/`.
2. Copy `.env.example` to `.env`. Set `PUBLIC_DOMAIN` to the DNS name pointing at the VM and choose a unique login name.
3. Generate a password hash with:
   ```bash
   docker run --rm caddy:2-alpine caddy hash-password --plaintext 'YOUR-LONG-UNIQUE-PASSWORD'
   ```
   Put the returned hash in `.env` as a **single-quoted** `BASIC_AUTH_HASH` value. Keep `.env` private; do not commit real credentials.
4. Start the desktop:
   ```bash
   docker compose up -d --build
   ```
5. Open `https://YOUR-DOMAIN/vnc.html?autoconnect=true&resize=remote&path=websockify` in the Android browser and sign in with the Basic Auth username and password.

The workspace and Blender preferences are stored in Docker volumes and survive container restarts. The VM must remain running for the desktop to be available. Choose a VM with sufficient RAM and CPU; GPU acceleration is not configured by this starter stack, so rendering performance depends on the host and Blender's available rendering backend.

The desktop container is intentionally not exposed directly on port 5900 or 6080. Keep the VM firewall limited to the required web ports, use a strong unique password, and do not put secrets in the Git repository. This initial deployment foundation provides the genuine Blender GUI; mobile touch ergonomics, file upload/download controls, cloud autosuspend and managed hosting still need further work.

## Notes

The exported STL contains mesh geometry only. Cameras and lights are excluded. The other scene interchange formats preserve the complete scene according to each format's capabilities.
