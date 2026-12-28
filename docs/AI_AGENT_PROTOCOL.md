# AI Agent Protocol for Cloud 3D Studio

## Purpose

Cloud 3D Studio is an AI-first control plane for the real Blender application. Blender's native scene data and Python API are authoritative. This is not a simplified editor and it is not a collection of prebuilt models.

The protocol is designed to be usable by ChatGPT and by other agents that can exchange JSON and invoke Python/Blender tools.

## Agent cycle

1. **Understand** — translate the user's request into measurable acceptance criteria.
2. **Inspect** — run `scene_introspection.build_scene_report()` against the current scene. Never assume object names, dimensions, materials, or topology.
3. **Plan** — prepare an ordered `operations` batch. Include expected changes and identify destructive steps.
4. **Preflight** — call `operation_catalog.validate_operation_batch()`. Stop if it reports errors. Ask for approval before destructive edits, overwrites, or external file imports when the user's intent does not clearly authorize them.
5. **Approve and execute** — include `approved_effects` in the task envelope for any batch containing `destructive` or `external_io` operations. The runner rejects those batches before scene mutation unless the matching effect is explicitly approved. Then it passes the batch to `scene_api.apply_operations()`. Operations execute sequentially by default. Set `atomic: true` to checkpoint a saved .blend project before execution; on operation failure or failed acceptance criteria, the runner restores the checkpoint and reopens the original project path. Atomic mode requires a saved project and protects Blender scene state, not external side effects such as files written by an importer/exporter.
6. **Inspect again** — create a fresh scene report and compare it with the original snapshot.
7. **Verify** — evaluate task acceptance criteria, geometry diagnostics, material assignments, UVs, camera/light setup, and render settings.
8. **Preview** — render a preview and inspect it. A successful script exit is not proof that the visual result is correct.
9. **Revise** — prepare a small corrective batch, execute, inspect, and verify again.
10. **Deliver** — save the native `.blend` project and requested interchange formats with a machine-readable report.

## Structured task envelope

Agents should submit a JSON task that follows `blender/schemas/ai_task.schema.json`. A complete example is in `examples/ai_task.example.json`. The task includes a version, task ID, ordered native Blender operations, optional effect-level approvals for destructive edits or external imports, and measurable acceptance criteria. The runtime validates operation names and required arguments before changing the scene, executes the operations, then evaluates the acceptance criteria against a fresh Blender scene snapshot. A task is only marked `verified` when those checks pass.

The runtime is deterministic execution and verification infrastructure; it does not itself contain or impersonate an LLM. ChatGPT or another agent is responsible for interpreting the user's request and planning the JSON task.

## AI task envelope

The canonical JSON contract is `blender/schemas/ai_task.schema.json`; a working example is `examples/ai_task.example.json`.

A task contains:
- `agent_id` and `role` — optional producer identity and protocol role (`inspector`, `planner`, `builder`, or `reviewer`);
- `parent_task_id` — optional upstream task identifier for traceable task chains;
- `context_refs` — optional references to scene snapshots, prior tasks, or external context artifacts; references are descriptive pointers, not automatically fetched by Blender;
- `artifacts` — optional typed artifact references with a kind, ref, and description;
- `handoff` — optional handoff status, summary, findings, unresolved issues, recommended next role, and recommended actions;
- `schema_version` — currently `1.0`;
- `task_id` — stable identifier for logs and multi-agent handoff;
- `task` — concise natural-language goal;
- `atomic` — optional boolean; when true, checkpoint the saved .blend project and restore it if an operation or acceptance check fails. Atomic mode requires a saved project file; it does not undo external side effects outside the .blend scene;
- `operations.operations` — ordered native Blender operation objects;
- `acceptance` — measurable conditions checked after execution.

Supported acceptance checks include required object names and persistent object IDs, object types by name or ID, minimum object/mesh/vertex/face counts, UV layers, material slots, maximum non-manifold edges, light counts, camera/light presence, render engine, and forbidden scene diagnostic codes. ID-based checks survive object renames. The runner returns a structured `blender_ai_task_result` with preflight, execution, verification, before/after scene summaries, agent metadata, and a `handoff_packet`. The packet includes context/artifact references and a compact changeset (operation names/count and scene object/camera deltas). It is also stored in the Blender scene custom property `ai_agent_handoff_json` for downstream tools.

Run a task inside Blender:

```python
import json
from ai_task_runner import run_ai_task

with open("examples/ai_task.example.json", encoding="utf-8") as handle:
    task = json.load(handle)

result = run_ai_task(task)
print(json.dumps(result, indent=2))
```

The operation catalog remains authoritative for operation names and argument requirements. The JSON Schema describes the portable envelope; Blender runtime validation remains authoritative for scene-specific operation correctness.

## Discovery contract

Import `blender/scripts/ai_task_runner.py` and call `run_ai_task(task)` to execute and verify a task envelope inside Blender. For operation discovery, import `blender/scripts/operation_catalog.py` and call:

```python
from operation_catalog import get_operation_catalog
catalog = get_operation_catalog()
```

The catalog declares operation names, required and optional arguments, side-effect classes, and a batch contract. The `mesh_edit` operation exposes native BMesh topology tools: bevel selected edges, inset selected faces, extrude selected face regions by an explicit offset, and dissolve selected vertices. The executor remains `scene_api.apply_operations(spec)`.

Preflight example:

```python
from operation_catalog import validate_operation_batch
result = validate_operation_batch({
    "operations": [
        {"op": "add_primitive", "primitive": "CUBE", "name": "Block"}
    ]
})
if not result["valid"]:
    raise ValueError(result["errors"])
```

This first preflight layer checks operation names and required keys only. The task runner additionally requires explicit effect-level approval for `destructive` and `external_io` operations. Acceptance criteria can verify required object names/types, minimum object/mesh/vertex/face counts, UV layers, material slots, maximum non-manifold edge counts, light counts, camera/light presence, render engine, and forbidden scene diagnostics. For example, a task that intentionally deletes an object must include `"approved_effects": ["destructive"]`. This is a task-level authorization gate, not a substitute for user identity, operating-system file permissions, path sandboxing, or scene-specific validation.

## Node graph inspection contract

Import `blender/scripts/node_graph_introspection.py` and call:

```python
from node_graph_introspection import build_node_graph_report
graphs = build_node_graph_report()
```

This read-only report inventories material, world, compositor, and Geometry Nodes graphs, including nodes, sockets, defaults, and links. Export metadata includes both the scene snapshot and node graph inventory.

## Scene inspection contract

Import `blender/scripts/scene_introspection.py` and call:

```python
from scene_introspection import build_scene_report
snapshot = build_scene_report()
```

The report is JSON-serializable and includes scene settings, persistent `_ai_object_id` UUIDs (when assigned), an `object_id_index` for cross-session lookup, object transforms and bounds, collections, materials, modifiers, animation flags, mesh topology counts, UV layers, cameras, lights, and diagnostics. Duplicate IDs are reported as errors; agents should not rely on an ID unless its index entry has `unique: true`. Newly created, duplicated, and imported objects created through `scene_api` receive IDs automatically. Legacy objects without IDs are reported as `MISSING_AI_OBJECT_ID`; the read-only inspector does not silently mutate them. To migrate an existing scene explicitly, run the `assign_ai_ids` operation once; it assigns UUIDs only where missing and preserves existing IDs. Agents should use IDs rather than names for long-lived references.

## Shared JSON bridge

Any AI agent with access to a Blender process can use `blender/scripts/ai_bridge.py` as a common adapter:

```bash
blender --background --quiet project.blend --python blender/scripts/ai_bridge.py -- inspect
blender --background --quiet project.blend --python blender/scripts/ai_bridge.py -- catalog
blender --background --quiet project.blend --python blender/scripts/ai_bridge.py -- run --task-file ai_task.json
blender --background --quiet project.blend --python blender/scripts/ai_bridge.py -- memory --limit 20
blender --background --quiet project.blend --python blender/scripts/ai_bridge.py -- context --limit 12
blender --background --quiet project.blend --python blender/scripts/ai_bridge.py -- version-create --label "Before geometry changes"
blender --background --quiet project.blend --python blender/scripts/ai_bridge.py -- version-list
blender --background --quiet project.blend --python blender/scripts/ai_bridge.py -- version-diff --from-version v000001 --to-version v000002
blender --background --quiet project.blend --python blender/scripts/ai_bridge.py -- version-restore --version-id v000001 --confirm-restore
```

Use Blender’s `--quiet` flag to reduce startup output when consuming stdout as JSON. For robust integrations, prefer `--output-file response.json` and parse that file rather than relying on process stdout. The `inspect` command returns one JSON envelope containing the scene snapshot, node graph inventory, and operation catalog. The `catalog` command returns the discoverable command contract. The `run` command executes a task file and returns a structured success or error response. An optional `--output-file` writes the same response to disk. The bridge deliberately does not open a network port; a future hosted agent gateway can call this adapter inside the persistent Blender worker.

## Native project versions, diffs, and restore

The version manager stores full native `.blend` checkpoints next to the source project in a sibling `<project>.cloud3d_versions/` directory. Each checkpoint has a compact scene report and SHA-256 checksum. The source project's active filepath is not changed when a checkpoint is created. Keep the version directory together with the `.blend` file when moving or archiving a project.

Commands:
- `version-create --label "Before geometry changes"` — save a full checkpoint of the current in-memory scene. The source project must already be saved.
- `version-list` — list checkpoints newest first.
- `version-diff --from-version v000001 --to-version v000002` — compare object additions/removals and changed transforms, dimensions, visibility, materials, modifiers, mesh statistics, and scene settings using saved reports.
- `version-restore --version-id v000001 --confirm-restore` — restore a checkpoint into the current project's original file path.

Restoration overwrites the on-disk project only after the explicit `--confirm-restore` flag. Before overwriting, the manager creates a full recovery `.blend` from the current in-memory state under the version directory's `recovery/` folder. If restoring or reopening the selected checkpoint fails, it attempts to put the recovery copy back. Preserve the entire version directory: it contains the manifest, checkpoint files, reports, checksums, and recovery copies.

A version is a complete Blender project checkpoint; a diff is a structured scene-level comparison, not a pixel-perfect render comparison. Large external assets referenced by a project are not automatically copied into the version directory. Use a self-contained project or pack required resources when portability is important.

## Embedded project memory and history

Each Blender project receives a stable `project_id` and a compact manifest stored in the active scene's custom properties. After a task passes its acceptance checks, the runner appends a verified event to a bounded history (newest 100 events). Events include task/parent IDs, agent role, operation names, object-count changes, verification state, handoff status, unresolved issues, artifact references, and a scene fingerprint. Failed preflight or failed verification does not create a successful history event.

The memory is part of the native `.blend` file, not a remote database or a sidecar file. It travels with the project when the file is saved and reopened. Changes made after the last save remain only in the current Blender session until the user or workflow saves the project. The history is intentionally compact; it stores references to large previews and artifacts rather than embedding those files.

Use the bridge commands:
- `memory --limit 20` — project manifest and newest history entries;
- `context --limit 12` — a compact context packet for a newly started agent.

The `inspect` response also includes project memory. A receiving agent must still inspect the live scene before editing: history is provenance and continuity, not a substitute for current Blender state. The first memory read initializes a project ID if the file does not yet have one.

## Multi-agent handoff contract

Use the optional task fields to pass work between role-specialized agents without assuming shared hidden memory:

1. **inspector** — captures the current scene snapshot, node graph inventory, diagnostics, and preview references; does not mutate the scene.
2. **planner** — converts the request and inspection into acceptance criteria and a validated operation plan; flags approvals and risks.
3. **builder** — executes the approved native Blender operation batch, preferably with `atomic: true` for saved projects.
4. **reviewer** — inspects the resulting scene and preview, checks acceptance criteria, and returns unresolved issues or a completion handoff.

A handoff should set `status`, `summary`, and `next_role`; add concise `findings`, `unresolved_issues`, and `recommended_actions` where useful. Attach durable context through `context_refs` and `artifacts`, not by relying on a prior agent's private conversation. The runner records this packet as `handoff_packet` in its result and in the scene custom property `ai_agent_handoff_json`.

These role names are protocol conventions, not proof that separate agents were launched. The current repository does not schedule LLM agents or provide shared hosted memory; an orchestrator must retrieve referenced artifacts, invoke each agent, and pass the resulting JSON task to Blender.

## Multi-agent interoperability

Agents should exchange:
- the user's task and acceptance criteria;
- the initial scene snapshot;
- the operation batch and preflight result;
- execution result or error;
- the post-edit scene snapshot;
- preview image references and verification findings;
- final `.blend` and interchange exports.

An agent must not assume another agent's hidden context. All necessary state should be included in the shared task package or reconstructed from the current Blender scene.

## Safety and reliability rules

- Treat `.blend` as the editable source of truth; interchange exports may lose Blender-specific features.
- Inspect before editing and after every meaningful batch.
- Do not silently delete, overwrite, apply modifiers, or import arbitrary external paths.
- Keep operations small enough to diagnose, but group related edits when their dependencies are clear.
- On failure in non-atomic mode, inspect the current scene before retrying; do not blindly replay a partially completed batch. Prefer atomic mode for multi-step edits when the project is saved. If rollback reports an unrecoverable error, preserve and inspect the reported recovery file before continuing.
- Validate the rendered result as well as the data model.
- Never claim an autonomous task loop or live cloud desktop is deployed until the corresponding agent runtime and persistent host actually exist.

## Current implementation boundary

The repository currently provides a native Blender operation API, scene and node-graph introspection, an operation discovery/preflight contract, a deterministic task executor with acceptance checks, headless render/export workflows, and a separately tested remote-desktop container setup. The shared JSON bridge and deterministic task executor are implemented, but the complete autonomous planning runtime, multi-agent authentication/permissions, persistent hosted desktop deployment, secure asset sandbox, and closed-loop visual feedback service remain future implementation work.

## Node graph editing contract

AI agents can edit real Blender node trees through the `node_graph_edit` scene operation. The owner is explicit: `MATERIAL`, `WORLD`, `COMPOSITOR`, or `GEOMETRY_NODES`. Geometry Nodes targets use `Object/Modifier` and must refer to an existing Geometry Nodes modifier. Supported actions are `add_node`, `set_input`, `link`, `remove_link`, `set_node_property`, `add_interface_socket`, `set_interface_default`, `rename_interface_socket`, `remove_interface_socket`, and `remove_node`. Socket names or identifiers are resolved against the live tree, and incompatible socket types are rejected. Removing a node is destructive and requires the task envelope's `approved_effects: ["destructive"]`.

Example material graph edit:

```json
{
  "op": "node_graph_edit",
  "owner_kind": "MATERIAL",
  "owner_name": "Paint",
  "operations": [
    {"action": "add_node", "node_type": "ShaderNodeMath", "node_name": "AI Multiply"},
    {"action": "set_input", "node_name": "AI Multiply", "socket": "Value_001", "value": 2.0},
    {"action": "link", "from_node": "AI Multiply", "from_socket": "Value",
     "to_node": "Principled BSDF", "to_socket": "Metallic"}
  ]
}
```

Node creation, linking, socket defaults, interface sockets, and node properties use Blender's native node API. The operation validates node namespaces, socket existence, numeric finiteness, property allowlists, and socket compatibility. Geometry Nodes interface sockets support common geometry, numeric, vector, color, text, and datablock socket types. Node deletion requires task-level destructive approval. Agents should inspect the graph again after editing and render a preview to validate visual behavior.

## Advanced mesh topology operations

The native mesh_edit action family also supports:

- bridge_edge_loops: connect disconnected boundary loops through Blender's BMesh bridge operator. Supply edge indices from the current mesh snapshot; inspect again after topology operations because indices may change.
- bisect_plane: cut mesh geometry with a plane described by plane_co and plane_no in the mesh object's local coordinate space. Optional clear_inner and clear_outer remove one side; by default both sides are preserved.
- recalc_normals: recalculate face winding consistently for the complete mesh or supplied face indices.
- flip_normals: reverse winding for the complete mesh or supplied face indices.

These are native editable mesh operations implemented through BMesh, not pre-rendered geometry. The assign_ai_ids operation is also implemented by the executor and can safely be repeated: it adds identifiers only to objects that do not already have them. Obtain edge and face indices from a fresh scene inspection before sending topology edits.
### Geometry Nodes initialization

When the AI bridge first targets an existing Geometry Nodes modifier that has no node group, the adapter creates a GeometryNodeTree with matching Geometry input and output sockets plus a pass-through Group Input to Group Output link. Agents can then insert and connect actual Geometry Nodes, keeping the modifier executable while the graph is being built. Existing node groups are not reset.
## AI mesh topology inspection

Agents can request editable base-mesh topology without placing every mesh into the general scene snapshot:

```bash
blender --background --quiet project.blend --python blender/scripts/ai_bridge.py -- geometry --object "Object Name" --max-elements 2000
```

The response contains bounded, paged vertex coordinates, edge-to-vertex indices, face vertex lists, local face normals, material indices, and the object's world matrix. Use --vertex-start, --edge-start, and --face-start to page each table independently. Coordinates and plane cuts use object-local space. Topology indices are snapshot-specific and must be refreshed after any topology-changing operation.

The geometry command reads the base mesh datablock and does not apply modifiers or alter the scene. The maximum page size is 10,000 elements per topology table.
## Stale mesh snapshot protection

The geometry inspection response includes a SHA-256 mesh_fingerprint calculated from base-mesh vertex coordinates and connectivity. Include that value as expected_mesh_fingerprint in mesh_edit operations. If the mesh has changed since inspection, the executor rejects the edit before applying it. Each successful topology edit returns a new mesh_fingerprint; edge, vertex, and face indices must still be re-read because their numbering may change. The fingerprint is an edit-staleness guard, not a digital signature or security boundary.

## Extended node graph editing

- remove_link: remove one exact link by source/target node and socket.
- set_node_property: change the allowlisted label, mute, hide, width, or location properties.
- add_interface_socket: add typed Geometry Nodes group inputs or outputs; optional defaults are checked against Blender's socket type.
- remove_node: delete a node and its attached links. This requires task-level approved_effects: ["destructive"] approval.

Geometry Nodes inspection now includes the group interface, not just the internal node and link inventory. Use the fresh report after adding interface sockets because Blender may update socket identifiers.


Geometry Nodes interface sockets can be addressed by their stable Blender identifier (preferred) or by a unique name plus direction. Agents can set defaults and rename sockets without depending on display names. Removing an interface socket is destructive and requires task-level approval, just like removing a node.


## Semantic mesh analysis

Use the read-only semantic analyzer when an agent needs to understand mesh structure before choosing topology indices:

```bash
blender --background --quiet project.blend --python blender/scripts/ai_bridge.py -- mesh-analysis --object "Object Name"
```

The JSON report includes connected vertex components (with bounded local-space bounds and vertex indices), boundary/wire/non-manifold edge counts, loose vertices, edge-length and face-area summaries, material-region face counts, and topology diagnostics. The report includes the same SHA-256 `mesh_fingerprint` used by topology-edit stale-snapshot protection.

This analysis reads the base mesh only: it does not apply modifiers, change object selection, or mutate the scene. Measurements are in object-local coordinates. Component details are capped (default 200; maximum 1000) to keep responses bounded. For exact vertex/edge/face indices, use the existing paged `geometry` command after analysis. Re-run both analysis and geometry inspection after topology edits.


### Semantic element selection

The `mesh-select` bridge command returns stable-for-this-snapshot vertex, edge, or face indices without changing the scene. Example:

```bash
blender --background project.blend --python blender/scripts/ai_bridge.py -- mesh-select --object "Aircraft Body" --element-type faces --criteria-json '{"normal_axis":"Z","normal_sign":1,"min_normal_alignment":0.9,"area_range":[0.01,10.0]}'
```

Supported criteria include connected `component_id`, face `material_index`, face normal axis/sign/alignment, face `area_range`, edge `length_range`, edge `boundary_only`/`manifold_only`, and local-space `bounds_min`/`bounds_max`. Criteria are type-checked; unsupported combinations are rejected. The result includes a mesh fingerprint. An agent should pass that fingerprint as `expected_mesh_fingerprint` in the subsequent `mesh_edit` operation, and must re-inspect if the fingerprint check fails.

Selectors are geometric, not semantic vision: they can isolate a connected wing-like component or upward-facing surfaces when topology and coordinates support that inference, but cannot infer that an arbitrary region is a "wing" or "door" without additional scene labels, material conventions, or visual reasoning by the calling AI. Selection results are capped to avoid unbounded JSON payloads.

## Persistent semantic mesh part labels

Geometry-based selectors can now be combined with persistent semantic annotations. After the calling AI has identified a region using visual reasoning and/or mesh analysis, it can label the selected base-mesh faces:

```bash
blender --background project.blend --python blender/scripts/ai_bridge.py -- semantic-label --object "Aircraft Fuselage" --label "left_wing" --category "aircraft_part" --confidence 0.96 --source "ai_visual_review" --face-indices-json '[12,13,14]' --expected-mesh-fingerprint "FRESH_FINGERPRINT"
blender --background project.blend --python blender/scripts/ai_bridge.py -- semantic-parts --object "Aircraft Fuselage"
```

Labels are stored in a FACE-domain integer mesh attribute (`ai_semantic_part_index`) and an object custom-property registry (`ai_semantic_parts_json`). The registry assigns each part a persistent UUID, label, category, confidence, and provenance. Object renames do not break the annotation. The `.blend` file must be saved to persist changes to disk.

Annotations require explicit face indices from a fresh mesh snapshot; an optional `--expected-mesh-fingerprint` rejects stale selections. Labels do not magically identify geometry: the AI caller remains responsible for correctly identifying the region before annotation. The current API annotates faces on the base mesh and does not automatically propagate labels through topology-changing edits or modifier evaluation. After topology edits, inspect and re-annotate as needed. This is semantic metadata, not a trained vision model.

## Camera-space visual grounding

The visual grounding adapter connects an AI's image understanding to exact Blender geometry. The AI first examines a rendered image and chooses normalized image coordinates (origin at the top-left, both axes in the 0..1 range). Blender then casts camera rays and reports the exact hit object, evaluated face index, world/local hit point, normal, material index, and mesh fingerprint:

```bash
blender --background project.blend --python blender/scripts/ai_bridge.py -- visual-raycast --camera Camera --screen-points-json '[{"x":0.52,"y":0.41,"id":"suspected_window"}]'
```

To provide candidate locations for every base-mesh face center in camera space:

```bash
blender --background project.blend --python blender/scripts/ai_bridge.py -- visual-project --object "Building" --camera Camera --max-faces 5000
```

The projection output includes normalized image coordinates, depth, world normal, and an in-frame flag. The AI can compare these candidates with the rendered image, then use `visual-raycast` to confirm a pixel against actual scene geometry. Multiple points can be submitted in one request (maximum 500).

Ray casting uses evaluated scene geometry, so modifiers can change the returned face index relative to the editable base mesh. The result explicitly identifies this distinction. Before editing base-mesh faces, inspect the base mesh and use its current fingerprint; do not assume an evaluated face index is a base-mesh index. The adapter does not perform image recognition itself: the calling vision-capable AI interprets the render and supplies candidate image points. It provides deterministic geometric grounding and verification.

## Camera-to-mesh visual grounding

The bridge can project real base-mesh faces into the active Blender camera frame:

```bash
blender --background project.blend --python blender/scripts/ai_bridge.py -- mesh-project --object "Aircraft Fuselage" --max-faces 5000
```

Use `--camera "Camera Name"` to select a camera explicitly, and `--no-projected-vertices` to reduce response size. Each face record contains its mesh face index, normalized image-frame center and depth, projected 2D bounds, optional projected polygon vertices, world normal, material index, and any persistent semantic part label. Coordinates use a bottom-left origin; x/y are normalized to the camera frame and depth is positive in front of the camera.

This provides a machine-readable bridge between a rendered view and real Blender face indices: an external vision-capable AI can inspect the same camera render, identify a region, and correlate it with projected face candidates before calling `semantic-label`. It is not a vision model and does not perform pixel-level segmentation, ray casting, or occlusion resolution. Faces behind other geometry may still be returned as candidates. Use a fresh mesh fingerprint and re-inspect after topology changes. Projection reads the base mesh; modifier-generated geometry is not included.

## Camera-space visual grounding and occlusion checks

The bridge supports both directions between image coordinates and real Blender geometry:

- `visual-project --object "Object Name"` projects base-mesh face centers into normalized top-left-origin image coordinates and performs a camera-to-face-center ray cast to estimate whether each center is visible.
- `visual-raycast --camera "Camera" --screen-points-json '[{"x":0.5,"y":0.5}]'` casts rays through selected image points and returns the nearest evaluated scene hit, object, face index, hit position, normal, and distance.
- `mesh-project --object "Object Name"` returns detailed per-face camera projection including polygon bounds, projected vertices, depth, normals, material index, and persistent semantic labels.

The visibility flag in `visual-project` is a center-sample estimate, not pixel-perfect segmentation: partial face occlusion can be missed. Raycast face indices refer to evaluated geometry and may differ from base-mesh indices when modifiers change topology. Before editing base mesh faces, inspect the base mesh and verify its fingerprint. These operations provide geometric grounding; a vision-capable AI still has to interpret the image and choose relevant screen points or regions.

## AI segmentation contour to mesh mapping

A vision-capable AI can convert an image selection/segmentation into a normalized polygon contour (top-left origin, x/y in 0..1), then ask Blender to map that contour to actual editable base-mesh faces:

```bash
blender --background project.blend --python blender/scripts/ai_bridge.py -- segment-map --object "Aircraft Fuselage" --camera Camera --mask-polygon-json '[[0.12,0.28],[0.44,0.24],[0.53,0.48],[0.18,0.56]]' --min-overlap 0.3 --sample-grid 16 --visible-only
```

The result returns matching face indices, approximate mask coverage per face, projected bounds, material index, existing semantic labels, and the current mesh fingerprint. Use that fingerprint when creating semantic annotations or preparing a later edit. The contour may be concave; coverage is estimated by deterministic point sampling inside each projected face. Increase `--sample-grid` for more precise sampling at additional CPU cost. `--visible-only` adds a camera-to-face-center ray check.

This is the geometry side of segmentation, not an image segmentation model: the caller must supply a contour produced by a vision model or another segmentation tool. Sampling is approximate and can miss thin features or partial occlusion. Visibility is tested at the face center only. The mapper uses base-mesh polygons; topology-changing modifiers can make evaluated render geometry differ. Always inspect the current mesh and verify the returned fingerprint before annotating or editing.

## Segmentation-grounded visual edit planning

The `plan-segment-edit` bridge command converts a fresh `segment-map` result into a normal AI task envelope without executing it. The planner accepts only two edit families: assigning a material to the selected faces, or the `inset_faces` / `extrude_faces` topology actions. It filters faces by minimum mask coverage, rejects truncated mappings by default, deduplicates and sorts face indices, and carries the mapping's mesh fingerprint into the generated operation.

Example workflow:

```bash
blender --background project.blend --python blender/scripts/ai_bridge.py -- segment-map --object "Aircraft Fuselage" --mask-polygon-json '[[0.12,0.28],[0.44,0.24],[0.53,0.48],[0.18,0.56]]' --output-file /tmp/fuselage-mask.json
blender --background project.blend --python blender/scripts/ai_bridge.py -- plan-segment-edit --mapping-file /tmp/fuselage-mask.json --min-coverage 0.35 --edit-spec-json '{"op":"assign_material_faces","name":"Selected Panel","color":[0.08,0.16,0.24,1.0],"metallic":0.55,"roughness":0.3}' --output-file /tmp/visual-edit-task.json
```

The output is a task envelope with `role: "planner"` and a handoff to `builder`. It includes the target object, selected face indices, the mesh fingerprint, and a review checklist. The caller can pass the embedded `task` object to the existing task runner after inspecting the current scene. No scene mutation occurs during planning.

Face material assignment now accepts `expected_mesh_fingerprint` and checks it before creating a material or changing face slots. This gives both material edits and BMesh topology edits a stale-snapshot guard. If the mesh changed after segmentation, execution is rejected and the agent must inspect and map again.

This is a deterministic adapter, not an image segmentation model or an autonomous agent. A vision-capable caller still supplies the contour and chooses the intended operation and parameters. The generated task is not executed automatically; the builder must review it. Atomic execution is optional and requires an already-saved `.blend` project.
## Semantic part graph

`mesh_semantic_graph.build_scene_semantic_graph()` creates a read-only graph from persistent semantic face labels and Blender object hierarchy. Nodes represent mesh objects and labeled parts; `contains` edges connect objects to their parts, `touches` edges connect labeled parts that share base-mesh edges, and `parent_of` edges preserve Blender parenting relationships.

Run through the shared bridge:

```bash
blender --background --quiet project.blend --python blender/scripts/ai_bridge.py -- semantic-graph --include-unlabeled --output-file semantic-graph.json
blender --background --quiet project.blend --python blender/scripts/ai_bridge.py -- semantic-graph --object "Aircraft Fuselage"
```

Each part node includes its persistent `part_id`, label/category, confidence/provenance, face indices, local bounds and owning object identity. The report also includes mesh fingerprints and diagnostics for invalid registries, missing attributes, orphaned labels, empty parts and duplicate object IDs. Use the fingerprints to invalidate cached graph data after geometry changes.

Adjacency is computed from shared edges in the base mesh, not from evaluated modifiers or visual occlusion. It is a topological contact relation, not a claim that two parts are mechanically connected or have a particular functional meaning. The graph does not infer part labels; a vision-capable or otherwise capable agent must annotate regions first. The report is read-only and can be consumed by inspector, planner and reviewer roles.