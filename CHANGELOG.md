# Changelog

## 0.4 (draft) — 2026-11-26

- **Baked layers in the MaterialX writer**: `tools/material_mtlx.py` takes `baked_layers` and writes each layer into the base colour (`multiply` or `darken`, as `stj_core.baked_layer_colour`), driven by the material's own float input `stj_baked_strength` (default 1). `tests/test_material_mtlx.py` checks the network against the reference function.
- **Stable diagnostic codes**: every finding of `tools/stj_validate.py` has a `code` (`unknown-mesh`, `schema-required`, ...), printed in `--json` next to `severity`, `path`, `pointer` and `message`. `docs/diagnostic_codes.md` lists them, generated from the validator by `tools/diagnostic_codes.py`; a test keeps the list current and checks that no two messages share a code.
- **Tyre wear per surface, and wet grip without a depth** (`proposals/stj_surface_wear_and_wet_proposal.md`): `tyre_wear` on a surface and in `by_tyre_class` is a factor on the tyre's wear rate (default 1, merged and blended like the other numbers); `stj_core.contact_grip` returns it; the validator warns above 10. A source with one wet factor and no depth writes `wet_response: [[0, f]]` (spec §6.7; already valid, now stated). New guide `docs/grip_conversion.md`. Corrected: SVJ does record the tread depth (§6.7, open question Q3), and the example of tyre-type × surface tables in §6.5 names RBR only.
- **Geometry that belongs to one layout only** (from rbr2stj, *Bareyo* and *Bareyo II*, `proposals/stj_layout_geometry_proposal.md`): `geometry.meshes[].layout_only: true` keeps a mesh out of the default layout until a layout names it in `include_meshes`; `scenery.instances[].with_mesh` ties a set with transforms to a mesh; what depends on an absent mesh is absent (spec §3.5 lists what goes and what only loses its reference), in `layout_document` and the new `stj_core.default_document`; in a USD root layer the prim of a `layout_only` mesh is inactive (`stj_core.usd_apply_layout`). The validator rejects the two keys in a document that declares an earlier version, because an older reader would load both sets of barriers. A selected layout that used `exclude_meshes` now also drops what depended on the excluded mesh, which before was a dangling reference. The viewer follows the same selection.
- **The simulator team's remaining items** (`proposals/stj_simulator_proposal.md`, T1 and T8 to T11):
  - Tyres: the tyre class list is shared with SVJ and lives here (`schema/tyre-classes.schema.json`); `reference.surface` is `"STJ-REF"`, the surface written out, or a pointer `{uri, surface}` (spec §6.2). SVJ v0.113 adds both fields.
  - Rules that were open: `deformable.effective` merges key by key and `terramechanics` is replaced; a line state without `applies_to` lies on every surface; a blended contact has one film depth; in §6.4 step 3 a factor that one side leaves out is 1 there (read literally, the old text skipped a factor that only the tyre's reference surface gave); step 2 says merge, not replace. Also stated: how surface map weights are sampled, where an OpenCRG patch in mode `attached` is read, how a Y-up stage is turned.
  - Reference code: `stj_core.merge_tyre_class`, `surface_reference`, `contact_grip`, `contact_storage_depth`, `FilmQuery`; new `tools/stj_query.py` (surface at a point, OpenDRIVE lane materials, OpenCRG lookup).
  - Examples with expected results, and one track with a visual layer: `examples/features/` (also `weight_encodings.usda`, `layout_geometry.usda`, `baked_layers.usda` and `background.usda`).
  - The validator is now `tools/stj_validate.py`; `tools/validate.py` stays as an alias.
- **Blender profile**: a row that said prototype physics is not mapped to a Rigid Body contradicted the proxy body row; corrected.
- **Baked lighting kept as a material layer** (from the RCX to STJ converter, `proposals/stj_baked_material_layers_proposal.md`): `geometry.meshes[].baked.material_layers[]` declares a layer of a material that is a baked shadow, occlusion or light, with a strength input (`inputs:stj_baked_strength`, 0 removes it, 1 is the source), the data a reader without MaterialX needs, the operation (`darken`, `multiply`) in `encoded` or `linear` values, and whether the source says so or the producer inferred it. A consumer draws it by default and may remove it when its target makes that lighting. The validator checks the material, the input, the texture and the primvars; `stj_core.baked_layer_colour` is the reference maths. Added to the 0.4 draft: a reader that ignores the list draws the source picture. Spec §7.2, §14.
- **Version 0.4**: `"0.4"` in both schemas and `tools/migrate.py` (0.3 to 0.4 changes the number only).

## 0.3 (draft) — 2026-11-02

- **Decals stay where the source game keeps them**: spec §7.2 no longer prescribes a depth offset. The decal mesh is the source's geometry, copied as it is (no lift added or removed); the consumer draws it over that surface, after the opaque geometry, **receiving** shadows and lighting and not casting them, and a converter turns it into whatever its target engine wants (bias, projected decal, shader offset). `decal.depth_offset` stays as an optional hint along the normal with no default (it had 0.02 m), and files that give it stay valid.
- **Surface blending: order of evaluation and one-surface-per-face targets** (from the rbr2stj to BeamNG chain, `proposals/stj_surface_blend_proposal.md`): spec §6.3 says the weights act on the surface values of §6.4 steps 1 and 2 and the tyre's part is applied once to the blend (blend first, tyre second; for the constant factors of step 3 the order gives the same numbers, and curves are evaluated per entry before blending). §14 limitation 20 gives converters for one-surface-per-face engines the rule to follow (largest summed corner weight; a MAY to subdivide where the dominant weight crosses 0.5; record the loss). The per-engine capability note is in `docs/interoperability.md`, not in the document. No new field.
- **Collision sidedness** (from the rbr2stj to BeamNG chain, `proposals/stj_collision_sidedness_proposal.md`): spec §7.2 says that the USD `doubleSided` of a collision prim tells which side of a face is solid (`true`: both; `false` or unauthored: the side it points to), that a producer whose game collides both sides writes `true`, and that a reader never flips a `false` mesh. The validator warns `collision-sidedness` for a one-sided prim whose ground faces point mostly down and notes mixed ones; `stj_core.usd_collision_sidedness` gives the face areas. No new field.
- **Blender: an instance row keeps its length**: a `transforms` row that a converter wrote with a trailing `0.0` (a roll of 0, or a pitch of 0 after a scale) came back one number shorter after a round trip. The object now records the length of such rows (`_len`, internal) and writes them as they were. The converter-output test also skips debugging leftovers that have no reference line.
- **Background meshes** (from the BeamNG converter): an optional `geometry.meshes[].background {kind, of, min_distance, max_distance, native_ok, note}` says that a mesh is secondary terrain, a far vista, a far canopy of cards or water, so a consumer stops guessing from names like `NONLOD_*`. A hint, not an order; a file without it reads as before. Levels of detail stay in `lod {of, level, switch_distance}`, which already had what the request asked for, so there is no second `lod_of`. Mesh files have no `prims[]` list, so a per-prim hint is the USD attributes `stj:background:kind`, `:of`, `:min_distance`, `:max_distance`, `:native_ok`, `:note` (`stj_core.usd_background`). The validator checks the targets, the distances, `native_ok` against `kind`, and cycles in `background.of` and `lod.of`. The spec stays 0.3 draft: this is an additive field, not a new minor version. Spec §7.2.
- **Semantic stabilisation** (from a review of the draft): spec §2.1 defines *reference line*, *road*, *route* and *layout* with a valid and an invalid layout; §4.2 states which line each `s` belongs to (document, road, junction leg, route station), closed circuits and lap distance, reversed traversal, interpolation, the 1 mm tolerance and what happens when the line is edited, with five worked examples checked against `stj_core`; §15.1 gives every major feature a state (normative, optional normative, profile-specific, experimental, proposed, deprecated); §3.12 defines a standard **conversion report** and `stj_core.ConversionReport`.
- **Blender profile: identity and precedence** (profile §3.1, §2.1): the STJ id is the identity, renaming an object makes a new entity, `.001` is ignored and duplicates are an error; one precedence list (base document, object properties, object state), a deleted object is a removed entity, absence never deletes, conflicts are reported as notes. Two tests.
- **Validator `--json`**: severity, path, a JSON Pointer to the place and the message, for each file (spec §12). Diagnostic codes for every message stay proposed. `migrate.py --dry-run` shows the steps and the changed lines and writes nothing.
- **`docs/interoperability.md`** (what OpenUSD, Blender, OpenDRIVE and OpenCRG carry, as native, mapped, custom extension, baked, partial or unsupported, with where it is tested) and **`docs/consistency_audit.md`** (schema, spec, Blender profile, tooling and tests, area by area). A test checks that every `§n.m` reference outside the spec resolves.

- **Materials stay as the source** (from the converters): spec §7.7 adds a fidelity rule. Keep the source's material as it is, put what UsdPreviewSurface cannot say in a MaterialX network next to it and the source shader under `x_<engine>`, bake only when a target cannot do it and at the last step (STJ to engine), and mark any bake that reaches the file with `stj:baked {reason, tool, tool_version, source}` while keeping its recipe. `stj_core.usd_material_report` reports `mtlx`, `source_data` and `baked`; the validator adds a NOTE per baked material and warns when it keeps no source.

- **Definitions the simulator team asked for** (`proposals/stj_simulator_proposal.md`): `by_tyre_class` merges field by field; blending rules for numbers, curves and categorical fields; the precedence of binding, material name, surface maps and ground materials, and what happens when no conditional map holds; wet grip rules (`wet_gain`, marbles, `wet_response(0) = 1`, `mu.sliding`); worked example for §6.4; `(s, t)` defined as the nearest point, with `project(..., near, window)`; collision prims marked by `stj:collision` in a multi-role file (validator warning, `usd_collision_meshes`); `line_state_value` guards `spread = 0`.

- **`tools/material_mtlx.py`**: a MaterialX writer for ordinary materials, for converters (spec §7.7, materials stay as the source). From a description of the source material it writes an OpenPBR network next to the UsdPreviewSurface: tint, vertex-colour multiplier, channel-packed roughness/metalness/occlusion, gloss, normal, emissive, opacity, and a two-layer mix by a vertex primvar or a map channel. Checked against the MaterialX 1.39 standard library and a node evaluator (`tests/test_material_mtlx.py`).

- **Terrain may lie above the road** (from the WRC Generations converter): the validator no longer warns where the terrain rises above the reference line, and the best-practice line is gone. Spec §7.4 now says the collision mesh wins under a wheel and the terrain is touched where no mesh reaches, so a converter passes a game's heightfield through unchanged. `holes` stay for tunnels and cuttings.

- **DDS ground textures**: the texture files of a ground layer may be DDS (block-compressed, mipmaps stored) as well as PNG (spec §8.7, *Texture formats*). `stj_core.read_dds_header` and `read_texture` (pixels via Pillow when installed); the validator checks the header (unknown format, no mipmaps, albedo alpha data without alpha channel) and rejects a DDS for a data raster (mask). The Blender ground nodes take the layer statistics from Blender's own decoded pixels. Weights, heightmaps, masks and macro maps stay PNG.

- **Blender: names of meshes and placeholder sky and sun**: a mesh object keeps its USD prim name, and a repeated name gets its parent in front (`Windmill_Rotor/shape`) instead of `.001`. A document with no sky or sun gets a `Placeholder sky` World and a `Placeholder sun` light (collection `STJ Placeholders`, property `stj_placeholder`), never exported.

- **Blender: `usd`-form instance sets are visible and survive the export**: a PointInstancer in a mesh file shows in Blender as instances with full orientation and 3-axis scale (Blender's importer does this), and the export restores the instancer at its prim path from the source file instead of writing one object per instance. Edits to such instances are made in the USD file.

- **Instances can be tilted** (from the DiRT Rally 2.0 converter's owner note): `scenery.instances[].transforms` rows may carry `pitch` and `roll` after the scale (`[x, y, z, heading, scale, pitch, roll]`, rad); existing rows are unchanged. The Blender profile adds the point attributes `stj_pitch` and `stj_roll` to instance sets that need them. Non-uniform scale stays in the `usd` form.

- **Compatibility and definition of done** (from the owner handoff, second review): spec §3.11 separates backward, forward and semantic compatibility; the README states what finishes a format change (schema, spec text, example, validator check, migration, test).

- **Blender profile: the layout of a file is part of the profile**: every translator puts the objects in `STJ Track`, `STJ Roads`, `STJ Race`, `STJ Scenery`, `STJ Ground` and `STJ Cameras and audio` under `STJ`, so a track looks the same whoever made it (table and rules in the profile, `stj_profile.GROUPS` in code). The check gives a NOTE (`layout`) for objects outside their collection; the export ignores collections. The reference `.blend` follows the layout.

- **Blender: the mask blend as nodes**: the ground importer now builds the `mask` blend too (layers put in palette order, each over the ones before it through its own mask, with the red, green, blue or alpha channel and the world or road projection). Checked against `ground_blend` in a Blender 5.2 render, as the other blends are. Only a mask blend without one mask per layer keeps the preview surface.

- **Blender add-on: STJ Track**: a Blender 5.2 extension with File > Import / Export entries and a sidebar panel (Import, Check, Export, and the last findings). `tools/blender/build_addon.py` stages the modules and lets Blender build and validate the `.zip`; `tests/test_blender_addon.py` loads the zip, runs the operators and gets the Test Ring back unchanged. `stj_blender` gained `load_into_scene`, and `lint` / `export` report through a callback.

- **Blender: the layered ground as shader nodes**: importing a document rebuilds each ground material as Blender nodes (`tools/blender/stj_ground.py`): vertex_top3 indices and weights, the height and linear blends, world, road and texcoord projections, and the grey_centred, multiply and colour macro maps. Rendered in Blender 5.2 and compared pixel by pixel with the reference maths (`tests/test_blender_ground.py`): identical. Wetness maps are not built (they drive the engine, not the colour).

- **Corrected: MaterialX ground in Blender**: Blender 5.2 imports only the preview-surface fallback of a material and ignores the MaterialX network written by `tools/ground_materialx.py`; the README, `docs/blender_mapping.md` and the tool's header said it showed the layers, and now say what was checked.

- **Blender profile: real converted stages round-trip exactly**: 37 documents from the sim converters (Richard Burns Rally and WRC Generations) now come back identical through the profile, and the RBR stages through Blender 5.2 itself. Three things were fixed: `null` values inside records, a negative (mirror) instance scale, and a timing gate whose `s` is not the arc length; coordinates far from the origin are written as imported when unmoved (Blender holds 32-bit floats).

- **Blender profile: speakers and sky**: point audio emitters import as Speaker objects, and a document with a sky gets a World with a Sky Texture node (view only; the data stays on `STJ::sky::sky`).

- **Blender profile: the rest of the environment**: `STJ::environment::environment` carries weather, season, climate and lighting; every section of the document now has an object form.

- **Blender profile: the rest of surfaces**: `STJ::surfaces::surfaces` carries `default`, `bindings`, `bands`, `maps`, `substitutions` and the other keys.

- **Buildings: floors and spaces** (spec §7.9): `floors[]` with `spaces[]` (garage, workshop, hospitality, control, office, storage, seating, toilets, circulation), `vehicle_access` and a link from a garage to its pit box. Optional and small; the Blender building curve carries it in its property.

- **Buildings: address and parts** (spec §7.9): `address {housenumber, street, postcode, city, country}` and `parts[]` (own footprint, base, height, roof) with validator checks. The Blender building curve carries both in its property.

- **Blender profile: surface library, track info, layouts, variants, emitter lines**: a surface material carries its library entry in `stj` (edit friction and the rest in Blender); `STJ::track_info::track_info`, `STJ::layout::<id>`, `STJ::variant::<id>` as records; line-source emitters as open curves.

- **Blender profile: prototype physics as a Rigid Body**: `STJ::prototype::<id>::body`, a proxy mesh with a Rigid Body (type, mass, friction, restitution, collision shape, size) for each prototype with `physics`. Only what changed since import reaches the document; verified in Blender 5.2 by changing a mass and a scale. Animation stays with the mesh files' time samples.

- **Blender profile: pit lane**: `STJ::pit_lane::pit_lane` carries `timing.pit_lane` with its path as a curve.

- **Blender profile: racing lines and water paths**: `STJ::line::<id>` (race, qualifying, pit and AI side lines as curves; the checker warns when `speed` or `width` no longer match the points) and open curves for water bodies with a `path`.

- **Blender profile: dynamic**: `STJ::dynamic::dynamic` carries the `dynamic` block.

- **Blender profile: chunks and tiles**: `STJ::chunk::<id>` (at its `origin`) and `STJ::tiles::tiles`.

- **Blender profile: ground, sky and screens**: `STJ::ground_layer::<id>`, `STJ::ground_material::<mesh>_<n>`, `STJ::sky::sky` and `STJ::screen::<id>` carry `ground.layers`, `ground.materials`, `environment.sky` and `screens` as records; the Test Ring GP and Coll de Prova documents still round trip exactly.

- **Portals and retaining walls**: `structures[].portals {start, end}` (style, height, mesh) for the mouths of tunnels, underpasses and galleries; edge styles `retaining_wall` and `parapet`. No new Blender row: structures and edges already carry them.

- **Road class, limits and markings** (spec §7.10): `road_class`, `speed_limit`, `lanes` and `oneway` on roads; top-level `markings[]` (centre, lane and edge lines, stop lines, crossings, arrows, chevrons, hatching, text) located by road, `s` and `t`. The validator checks the road, `s`, geometry per kind and surfaces. Blender profile row `STJ::marking::<id>`: an open curve for a line, a closed four-corner curve for a patch; moving it writes new `s` and `t`.

- **Blender profile: ring curves for water and service areas**: a water body with an `outline` and every service area is a closed curve; pulling a corner changes the outline or polygon.

- **Blender profile: more records** (`water`, `scatter`, `sector`, `post`, `marshal_vehicle`, `restricted`, `audio_zone`, `probe`, `service`): list entries carried as empties with the entry in `stj`; probes and marshal posts follow their empty. The patch merges `race` and `environment` instead of replacing them.

- **Blender profile: terrain** (`STJ::terrain::<id>`): a heightmap becomes a grid mesh on import and is sculpted in Blender; an untouched terrain exports as it was, an edited one writes its heightmap again (png16 or raw_f32) with new height range. `stj_core.png_bytes`.

- **Handoff additions** (`proposals/stj_handoff_proposal.md`; from a third-party v0.4 restructure proposal, taking only what is additive and keeping the current names):
  - conformance profiles `_metadata.conformance` (`core`, `race`, `rally`, `physics`), checked by the validator (§3.7);
  - surface `function` (driving, shoulder, run_off, barrier, pit, infield, spectator, decor) and a `quality {basis, confidence, method}` block next to `_est` (§6.11);
  - `race.route_policy`, `race.pacenote_sets[]` and `racing_lines[].vehicle_class` (§10);
  - override `ops` (add, replace, update, remove an array element by key) and a table of which arrays have an identity (§3.3);
  - `position_ref` (`world`, `road:<id>`, `route:<id>`) on cameras and audio emitters, resolved by `stj_core.resolve_position` (§3.8);
  - `tools/canonicalize.py` and `tools/migrate.py`, and a deprecation rule: one minor version of warning before removal (§3.9, §3.10).
  - Not taken: the wholesale rename and restructure of v0.4, an `extensions` object in place of `x_` keys, and absolute `peak_mu` / `sliding_mu`.

- **Names, tags, buildings and areas** (spec §7.9; `proposals/stj_places_proposal.md`): `name`, `ref`, `tags {string: string}` and `source {id, osm_id, key}` on roads, structures, junctions and edges, so real-world data keeps its identity; top-level `buildings[]` (footprint, holes, height, levels, roof, class, mesh) and `areas[]` (polygon, holes, class). The validator checks sources, rings, heights and mesh references. The Blender profile has rows for both (`STJ::building::<id>`, `STJ::area::<id>`).

- **STJ Blender profile 0.1** (`spec/STJ_Blender_Profile.md`; `proposals/stj_blender_profile_proposal.md`): a normative description of how a `.blend` holds a track, with its own version (scene property `stj_blender_profile`), for Blender LTS releases (run on 5.2 LTS). Normative rows: reference curve, timing gates and splits, grid, pit boxes and garage, spawns, surface materials, the base text block `track.stj.json` with objects applied over it. `tools/blender/stj_profile.py` (rules, no Blender needed), `tools/blender/stj_blender.py` (`lint` and `export` inside Blender: document plus USD with the document embedded), `examples/make_blender_reference.py` (the conformance `.blend`), `tests/test_blender_profile.py`. `stj_blender.py import` builds the profile scene from a document or a USD (`scene_from_document`); import then export gives the document back. The place and the sun are rows too: `STJ::geo::origin` (coordinates, height, date, time, time zone, true north) and `STJ::sun::<id>` (a Sun light that follows the clock until moved). `stj_core.sun_direction` and `sun_enu` compute the sun from place and time. Round trips are exact: poses and gates keep their form until moved, and the three example documents come back unchanged. More rows: `STJ::mesh::<id>` collections (the meshes go through Blender's USD import and export), `STJ::road::<id>`, `STJ::junction::<id>`, `STJ::edge::<id>`, `STJ::camera::<set>::<id>`. The export now writes the track stage (document only) and one USD per mesh collection. `stj_blender.py dump` writes the scene description. Also structures, animated objects, prototypes (with their physics as data), instance sets (a vertex per instance), audio emitters and crowds; the Test Ring GP and Coll de Prova documents round trip exactly through Blender. Scatter rules, ground layers, terrain, water, screens and marshals stay in the text block.

Survey Tier 3 (`proposals/stj_tier3_proposal.md`, accepted). Additive; no reserved keys remain.

- **Race control** (`marshals`, spec §10.1):
  - marshal sectors, which `sector_flag` now refers to
  - posts and radio points, vehicles
  - restricted zones (penalty, reset, speed limit, no entry)
  - reset rules
- **Evolution** (`dynamic`, §6.10): reference laws for rubbering and sweeping, rain wash, water film with evaporation, ruts, wear and track temperature. Reference implementations are in `stj_core`.
- **Large worlds** (§7.6): `geometry.chunks` with local origins (overlap allowed for streaming), `geometry.tiles`, `geometry.terrains[]`, and `mesh.chunk`.
- **Presentation** (§8.8, §11): reflection probes, screens, crowd areas with behaviour, climate statistics.
- **Validator**: checks for all of the above; version check for keys newer than the declared version.
- **Examples**: the ring and the stage gain race control, evolution parameters, a probe, a screen, crowds and climate.
- **OpenUSD** (`proposals/stj_usd_proposal.md`, spec §7.7, §7.8):
  - USD meshes next to glTF: `STJ__` names, bindings by prim, per-face layer primvars and per-corner weights with no vertex splitting, UV primvars by name, `time_range` animations
  - the STJ document inside a USD layer; USD override layers; `usd_variants`; chunk payloads
  - `.usdz` single-file tracks and `_metadata.authoring_source`
  - `tools/stj_usd.py` (embed, extract, package)
  - optional `pxr` checks in the validator, including OpenUSD's package rules
  - the `test_ring_blend` ring as `.usda` and `.usdz`, plus a wet layer
- **Terrain macro maps** (`proposals/stj_terrain_macro_proposal.md`, accepted 2026-11-05; additive):
  - `geometry.terrain.macro[]`: tint, occlusion or colour maps over a heightfield, with an optional extent (§7.4)
  - the `colour` macro encoding (an sRGB map of the ground's average colour) and `strength`, also on `ground.materials[].macro` (§8.7)
  - validator checks and the version check; `stj_core.apply_macro` and `tools/ground_bake.py` handle `colour`
  - the gravel stage's terrain gains a colour map

- **Ground materials** (§8.7, from the visual-materials proposal; additive):
  - `albedo.alpha` says what the alpha channel holds (`height`, `specular`, `roughness`, `gloss`, `none`); `height_in_alpha` stays valid and means `alpha: "height"`
  - per-layer `roughness` and `occlusion` maps
  - `blend.method: "mask"` with `blend.mask` and `softness`: a tiling blend mask for each layer after the first, provisional until fitted to an engine
  - `macro` kind `wetness`: where the ground shows water, scaled by the `wetness` signal
  - validator checks; `stj_core.ground_blend` (mask) and `wet_amount`; `tools/ground_bake.py` bakes the mask blend and skips wetness maps
- **RBR conversion gaps** (`proposals/stj_rbr_gaps_proposal.md`; additive):
  - `reference.centerline.tangents_out` and `tangents_in`: one tangent per segment (§7.1)
  - `lighting.ambient`, `sun.direction` (a fixed sun) and `sun.color` (§8.3); `weather_schedule[].variant`
  - animated objects without keyframes (`kind` `clock`, engine script in `x_<engine>`, §8.5); emitters with an engine sound event instead of a file (§8.6)
  - `prototypes[].wind` (§8.2); `water.bodies[].physical: false` (§7.5); `meshes[].reflective` and `baked` (§7.2)
  - validator checks for all of them; `stj_core.ReferenceLine` takes per-segment tangents
  - open: asset manifest with licences, and LOD ranges for prototypes
- **Sources and licences** (spec §5.2; `proposals/stj_junctions_proposal.md`, gap list sections B5, C5, E1, E2): `provenance.sources[]` for data that is not a scan (OSM, cadastre, imagery, global DEMs, land cover), licence fields `attribution`, `share_alike` and `commercial_use`, `derived.sources[]` and `derived.void_source` (several sources, and where the gaps were filled from), and `derived` on a road's `centerline` and `cross_section` (measured heights, camber). `stj_core.licence_summary`, `data_sources`, `needs_attribution`, `derived_sources`. The validator warns when a redistributable file has a source that is not, and when a licence that asks for a credit line has none.
- **Junctions, continuations and routes** (spec §7.1, §3.5; `proposals/stj_junctions_proposal.md`): from the TrackCreator gap list. `junctions[]` gain `kind` (`at_grade`, `grade_separated`, `merge`, `split`, `roundabout`), `through`, per-road `end`, `rank`, `join {mode: centre|edge_snap, reach}` and `corner_radius`, `height {mode: pinned|blend, radius}` and an authored `mesh`; new `continues[]` for a road cut in two and `routes[]` (steps along roads with one continuous `s`), and `layouts[].route` makes a route the layout's reference line. The validator checks the joint position (5 m), height step (1 m), `end` against `s`, the through road and ranks, and that route steps meet. `stj_core`: `joint_point`, `roads_linked`, `route_pieces`, `route_length`, `route_locate`, `route_s`, `route_centerline`. Closes the loop-of-several-roads case of Q6.
- **Layouts: ground data stays on the base line** (spec §3.5): surface bands, CRG placements, structures, junctions and the road profile and terrain rule of the reference keep their base-line `s` and `t` in every layout document, and `layout_document(..., ground="layout")` or `stj_core.reverse_ground` maps the profile, structures and junctions when a tool needs layout coordinates (the validator does). `reverse_reference` now reverses the line only. Rule 3 no longer says edges stay on the base line: a layout lists its own.
- **Closed lines** (fix; spec §7.1): the sections of the road profile and of the terrain rule, and structures, can cross `s = 0` on a lapped line with `s_end < s_start`, as surface bands and edges already could (they were rejected before); an OpenDRIVE-only reference is a loop when `track_info.type` is lapped and `reference.length` is given (`stj_core.reference_lap`); the profile's `bank` table wraps across `s = 0`; overlaps are found across `s = 0`. `stj_core` gains `s_in_range`, `s_since`, `s_segments` and `s_overlap`, and the profile functions take the lap length.
- **Keeping the ground blend** (`proposals/stj_visual_materials_proposal.md`; additive): `ground.materials[].fallback {uri, texcoord, tool, inputs_sha256}` marks a baked image as a cache of the recipe, with a stale check (`stj_core.rule_hash(doc, "ground.materials[<i>]")`, printed by `ground_bake.py`); `tools/ground_materialx.py` writes the recipe as a MaterialX network (height, linear and mask blends, macro maps), checked against the reference blend by `tests/mtlx_eval.py`; the gravel stage's ground material shows its stamped fallback (§8.7).
- **Blender probe for the v0.3 conventions** (`tools/blender/blend_probe_v03.py`, `docs/blender_mapping.md` §3): the road profile modifier agrees with `stj_core.profile_point` when the profile is drawn as `(t, −dz)`; material inputs and PointInstancers must be written with `pxr`; a `tint` primvar may have four components (the last is ignored).
- **Tools**: `stj_usd.py embed` creates the stage when the file does not exist, so a plain document becomes a track in one step.
- **Instance variation** (`proposals/stj_visual_materials_proposal.md` §3.5; additive): `scenery.instances[].usd.primvars[] {name, role}` names the per-instance primvars of a PointInstancer (tint, age, scale_jitter, phase) (§8.2).
- **Structures** (`proposals/stj_structures_proposal.md`; additive):
  - `structures[]`: bridges, tunnels, underpasses and galleries by `s` range, with `clearance`, an optional mesh and `carried_by` (§7.1)
  - the kind implies rain shelter, a reverb zone and a free terrain rule as data (`stj_core.structure_defaults`); explicit entries win
  - `pacenotes.notes[].structure`; `stj_core.structure_at`
  - the gravel stage's flat deck is the bridge `viaduct_1`
- **Materials, decals, assets and prototype LODs** (`proposals/stj_visual_materials_proposal.md`, `proposals/stj_rbr_gaps_proposal.md`; additive):
  - material profile for visual and decal meshes: a UsdPreviewSurface fallback and two-sided cards are errors, maps and colour spaces are warnings, a NOTE lists the maps each material carries (§7.7)
  - mesh role `decal` with `decal {on, opacity_primvar, depth_offset}` (§7.2)
  - top-level `materials[]`: material inputs that follow signals (§11.1)
  - `assets[]`: file, hash and licence, cross-checked against the USD asset paths (§5.3)
  - `prototypes[].lods[]` and `cull_distance` on prototypes and instance sets (§8.2)
  - `stj_core.usd_material_report` and friends
- **Road cross-section and authoring model** (`proposals/stj_road_cross_section_proposal.md`; additive):
  - `centerline.cross_section {templates, sections, bank}`: lateral profiles with strip surfaces, blended sections and banking (§7.1)
  - `centerline.terrain {mode, shoulder_blend, falloff, sections}`: drape, carve or free (§7.1)
  - `roads[]` and `junctions[]`: other roads and where they meet; `side_roads[].junction`
  - `instances[].source` (authored or generated) and `scatter[].exclude_zones` (§8.2)
  - `meshes[].generated`: a mesh as a cache of a rule, with `stj_core.rule_hash` (§7.2)
  - the profile, bank, sections and junctions are ground data: in a reversed layout they keep their base-line coordinates (see the layout rule below)
  - validator checks; `stj_core` profile, terrain-rule and hash functions; `tools/ribbon_usd.py` follows the profile
  - the gravel stage gains a crowned profile, a flat deck, a banked corner and a service road
- **Scan sources** (`proposals/stj_lidar_proposal.md`; additive):
  - `provenance.scan.sources[]`: the survey a track came from (format, CRS, datum, density, accuracy, licence)
  - `derived {source, product, classes, cell_size, method, void_fill}` on the heightmap, OpenCRG, meshes, instances and scatter (§5.2)
  - `heightmap.nodata` and no-data cells in `stj_core.Terrain` (§7.4)
  - validator checks, including a NOTE for a cell finer than the point density supports
  - `tools/las_dtm.py`: LAS (and, with `laspy`, LAZ and COPC) to a heightmap

## 0.2 (draft) — 2026-11-02

Survey Tier 2 (`proposals/stj_tier2_proposal.md`, accepted). v0.1 files stay valid. The exception is the reserved `animated_objects` key, which is now an array.

- **Signals** (spec §11.1): runtime state with fixed units and defaults, declarative conditions (`when`) and bindings (`*_by`). Used by lights, animated objects, scenery, audio and puddles.
- **Terrain** (§7.4): `geometry.terrain` heightfield.
  - `png16` or `raw_f32`; vertex-registered, with image row 0 at the north edge
  - holes
  - layers bound to surfaces; a contact uses the dominant layer
- **Water** (§6.9, §7.5):
  - water bodies with flow and wading drag
  - per-surface `water` (storage, drain rate, wet look)
  - accumulation map and bands, drains, shelter, a drying-line snapshot
  - the effective film-depth formula used by the grip recipe
- **Line states** (§6.8): rubber and swept gravel along a racing line, with per-session levels.
- **Seasons** (§11): `environment.season`, `surfaces.substitutions`, `snow_bank` edges.
- **Props** (§8.4): `prototype.physics`. Edges can be built from a prototype.
- **Animated objects** (§8.5): glTF animations driven by time or signals.
- **Audio** (§8.6): point and line emitters, reverb zones.
- **UI** (§5.1): short name, abbreviation, tags, media, minimap, records.
- **Tools**:
  - validator checks for all of the above
  - stdlib PNG reader and writer, terrain sampling, reference film-depth and line-state functions
  - `blender/blend_probe_v02.py`
- **Examples**:
  - the GP ring and the gravel stage use the new features
  - new drying and winter variants
  - generated terrain, props glTF, audio placeholders and a minimap
- **Layered ground** (§8.7, `proposals/stj_layered_ground_proposal.md`):
  - `ground.layers` and `ground.materials`
  - four weight encodings: `vertex_top3`, `vertex_dense`, `image`, `id_map`
  - a normative height blend and macro maps
  - `terrain.layers[].ground_layer`
  - validator checks that read the glTF attribute data
  - `tools/ground_bake.py`
  - a DR2-style example section on the gravel stage
- **Lessons from RBR stages** (`proposals/stj_lessons_from_rbr_proposal.md`, from reading the open ReRBR reimplementation):
  - surface maps that vary inside collision primitives and blend
  - surface states chosen by the new `wear` signal and `wetness`
  - absolute μ per tyre class with `reference_mu`
  - centerline `chainage` and Hermite `tangents`
  - sinusoidal roughness, `base_offset`, surface `impact` and `effects`
  - invisible drag edges, tearable fences, conditional water, bendable props, `_SWAY`
  - the `time_to_arrival` signal, `race.sections`, `weather_options`, `audio.reflections`
  - pace-note `call_adjust`; `distance_to_next` checked as derived
- **Schema**: `_` annotations are now allowed on every object.
- **Docs**: `docs/best_practices.md`, a creators' guide with sourced polygon, texture, terrain and world-size limits for AC, rF2, BeamNG, RBR, Unity, UE and RoR, plus a portable baseline.


## 0.1 (draft) — 2026-11-02

First draft.

- **Schema** (`schema/stj.schema.json`, Draft-07): `_metadata` (licence, provenance), `track_info`, `reference`, `geometry`, `surfaces`, `timing`, `race`, `environment`, `scenery`. Reserved: `dynamic`, `animated_objects`, `marshals`.
- **Survey Tier 1** (`docs/feature_survey.md`):
  - `layouts[]`, including reverse direction
  - `variants[]` index of override files
  - `edges[]`: kerbs, verges, barriers
  - `cameras`: sets, activation by range or spheres
  - `race.ai`: corridor and hints, plus new `racing_lines` purposes
  - `race.start_procedure` and `race.service_areas`
  - `timing.drs_zones`, `timing.controls`, `timing.side_roads`
  - `pit_lane.session_speed_limits` and `environment.weather_schedule`
- **Override schema** (`schema/stj-override.schema.json`): RFC 7396 merge patch.
- **Spec** (`spec/STJ_Spec.md`): coordinate frames, the surface model and grip recipe, engine-native data, validation rules, portability limits.
- **Tools**: `validate.py` (schema + cross-references), `ribbon_gltf.py` (centerline + bands → collision glTF), `stj_core.py`, `blender/blend_probe.py`.
- **Examples**:
  - a minimal circuit
  - a race-ready GP version with a reverse layout and a night variant
  - a gravel stage with a reverse layout and a wet variant
  - a generated collision mesh
- **Docs**: Blender storage mapping (verified in Blender 5.2), converter plan, survey of track-creation tools, open questions.
