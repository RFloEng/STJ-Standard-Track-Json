# Diagnostic codes

Every finding of `tools/stj_validate.py` carries a `code`, a short stable identifier (`--json` prints it as `code`;
spec §12). A consumer keys on the code, not on the message, which may be reworded. `schema-<keyword>` is a finding of
the JSON Schema (`schema-required`, `schema-type`, ...) and is not listed.

This file is generated: `python tools/diagnostic_codes.py --write`. A test fails when it is out of date. The message
column shows the text with `{}` where the validator fills in a value.

| Code | Level | Message |
|---|---|---|
| `a-body-cannot-be-both` | ERROR | a body cannot be both drivable and out of bounds |
| `a-collision-mesh-is-a` | WARN | a collision mesh is a driving surface: put the mirror on a separate visual mesh |
| `a-colour-map-is-expected` | WARN | a colour map is expected to be RGB or RGBA; this one is greyscale and has no hue |
| `a-data-raster-weights-masks` | ERROR | a data raster (weights, masks, heights, macro maps) must be a PNG: DDS compression changes the values |
| `a-dds-format-this-validator` | WARN | a DDS format this validator does not know: tools that read the pixels will skip it |
| `a-dds-of-x-without` | WARN | a DDS of {} x {} without mipmaps: it shimmers in the distance |
| `a-decal-cannot-lie-on` | ERROR | a decal cannot lie on itself |
| `a-decal-is-a-visual` | WARN | a decal is a visual layer, not a driving surface: put the collision on its own mesh |
| `a-decal-without-on-what` | NOTE | a decal without 'on': what it lies on is not stated |
| `a-default-value-with-confidence` | WARN | a default value with confidence above 0.5 |
| `a-flat-roof-with-a` | NOTE | a flat roof with a height |
| `a-ford-that-cannot-be` | WARN | a ford that cannot be driven through |
| `a-gain-above-changes-grip` | WARN | {}: a gain above 0.5 changes grip by more than 50% |
| `a-garage-without-vehicle-access` | NOTE | a garage without vehicle_access: say whether a car can drive in |
| `a-is-a-line-give` | WARN | a {} is a line: give t |
| `a-is-a-patch-give` | WARN | a {} is a patch: give t_min and t_max |
| `a-is-normally-a-path` | WARN | a {} is normally a path with widths and depths |
| `a-is-normally-an-outline` | WARN | a {} is normally an outline with a level |
| `a-library-but-no-default` | WARN | a library but no default, bindings or bands: nothing says where the surfaces are |
| `a-lod-without-switch-distance` | WARN | a LOD without switch_distance: the engine has no distance to switch at |
| `a-mesh-cannot-be-a` | ERROR | a mesh cannot be a LOD of itself |
| `a-mesh-cannot-be-the` | ERROR | a mesh cannot be the background of itself |
| `a-needs` | ERROR | a {} needs {} |
| `a-needs-a-direction` | WARN | a {} needs a direction |
| `a-note-at-s-m` | NOTE | a {} note at s = {} m with no structure there |
| `a-note-but-is-a` | WARN | a {} note, but '{}' is a {} |
| `a-patch-needs-both-t` | ERROR | a patch needs both t_min and t_max |
| `a-payload-is-a-usd` | ERROR | a payload is a USD file |
| `a-png-nodata-is-a` | ERROR | {}: a png16 nodata is a 16-bit integer code (0 to 65535) |
| `a-radio-point-does-not` | NOTE | a radio point does not usually show flags |
| `a-reverse-layout-without-its` | ERROR | a reverse layout without its own reference needs a base centerline or an OpenDRIVE route |
| `a-route-is-the-layout` | ERROR | a route is the layout's reference line: not together with reference or direction 'reverse' |
| `a-spot-light-needs-a` | ERROR | a spot light needs a direction |
| `a-static-camera-needs-look` | WARN | a static camera needs look_at |
| `a-surface-cannot-be-its` | ERROR | a surface cannot be its own base |
| `a-surface-substituted-by-itself` | ERROR | a surface substituted by itself |
| `a-tearable` | NOTE | a tearable {}? |
| `a-text-marking-needs-text` | WARN | a text marking needs text |
| `a-transition-wider-than-half` | WARN | {}: a transition wider than half the weight range hides the mask |
| `a-turn-needs-direction-and` | WARN | a turn needs direction and severity |
| `a-tyre-s-peak-mu` | WARN | {}: a tyre's peak mu on dry asphalt is usually 0.8..2 |
| `a-visual-only-body-needs` | WARN | a visual-only body needs a mesh to draw |
| `a-wetness-map-is-data` | NOTE | a wetness map is 0..1 data, not colour: encoding is ignored |
| `a-without-clearance-the-free` | WARN | a {} without clearance: the free height above the road is not stated |
| `above-check-the-value-is` | WARN | above 0.5: check the value is a coefficient, not a force |
| `above-it-is-a-factor` | WARN | above 10: it is a factor on the tyre's wear rate, 1 on dry asphalt |
| `above-mm-macrotexture-is-in` | WARN | above 20 mm: macrotexture is in metres |
| `above-pi-angles-are-in` | WARN | above pi/2: angles are in radians |
| `absolute-mu-needs-surfaces-reference` | ERROR | absolute mu needs surfaces.reference_mu.{} |
| `accumulation-load-error` | ERROR | {} |
| `alpha-contradicts-height-in-alpha` | ERROR | alpha '{}' contradicts height_in_alpha {} |
| `amplitude-is-in-metres-and` | WARN | amplitude is in metres and frequency in Hz: values this large look like a unit slip |
| `an-arrow-needs-a-direction` | WARN | an arrow needs a direction |
| `an-earlier-map-for-the` | WARN | an earlier map for the same material has no condition, so this one is never used |
| `an-engine-event-without-max` | NOTE | an engine event without max_distance: the radius where it fires is not stated |
| `an-invisible-edge-needs-a` | ERROR | an invisible edge needs a behaviour (drag, sensor or respawn) |
| `appears-twice` | WARN | '{}' appears twice |
| `baked-lighting-layers-inferred` | NOTE | baked lighting layers: {}; {} inferred |
| `banking-without-templates-the-road` | NOTE | banking without templates: the road is flat across, tilted by the bank angle |
| `behaviour-and-drag-coefficient-only` | NOTE | behaviour and drag_coefficient only apply to invisible edges |
| `bendable-without-stiffness-engines-will` | WARN | bendable without stiffness: engines will guess |
| `binds-to-an-earlier-binding` | ERROR | binds {} to '{}', an earlier binding says '{}' |
| `blend-without-a-radius-a` | NOTE | blend without a radius: a tool decides over what distance the heights are blended |
| `both-ground-layer-and-material` | NOTE | both ground_layer and material: ground_layer wins |
| `both-opendrive-and-centerline-given` | NOTE | both OpenDRIVE and centerline given: OpenDRIVE is authoritative, (s, t) poses are resolved on the centerline |
| `both-position-and-path-a` | WARN | both position and path: a point source or a line source, not both |
| `both-position-and-position-ref` | WARN | both position and position_ref: give one |
| `both-schedule-and-when-when` | NOTE | both schedule and when: when wins |
| `breakable-is-false-but-physics` | WARN | breakable is false, but physics.mode is 'breakable' |
| `breakable-is-true-but-physics` | WARN | breakable is true, but physics.mode is '{}': physics wins, set one of them |
| `breakable-without-break-impulse-engines` | WARN | breakable without break_impulse: engines will guess |
| `c-is-implausible` | WARN | {} °C is implausible |
| `cannot-load` | ERROR | cannot load: {} |
| `cannot-read-opendrive-file` | ERROR | cannot read OpenDRIVE file: {} |
| `cannot-read-usd` | ERROR | cannot read USD: {} |
| `carve-with-no-shoulder-blend` | NOTE | carve with no shoulder_blend: the terrain steps up at the road edge |
| `cell-size-m-is-finer` | NOTE | cell size {} m is finer than about 2/sqrt(point density) = {} m: detail below that is interpolated |
| `cells-are-x-m-terrain` | WARN | cells are {} x {} m; terrain engines need square cells |
| `chainage-gives-m-the-geometry` | WARN | chainage gives {} m, the geometry {} m: more than 1% apart |
| `channel-png-only-the-first` | NOTE | {}-channel PNG: only the first channel is the height |
| `channels-for-palette-layers` | ERROR | {} channels for {} palette layers |
| `classes-given-but-source-is` | WARN | classes given, but source '{}' is not classified |
| `closed-but-the-last-step` | ERROR | closed, but the last step ends {} m from where the first begins |
| `closed-line-repeats-its-first` | WARN | closed line repeats its first point at the end; leave it out (spec §4.2) |
| `collision-is-none-but-physics` | WARN | collision is 'none', but physics.mode is '{}': a rigid body has a shape to hit |
| `collision-sidedness-a-one-sided` | NOTE | collision-sidedness: a one-sided collision prim whose ground-like faces mix up ({}) and down ({}); the faces that point down are holes for a one-sided engine (spec §7.2) |
| `collision-sidedness-doublesided-is-false` | WARN | collision-sidedness: doubleSided is false or unauthored and {} of the ground-like face area points down, so a one-sided engine sees holes; write doubleSided = true if the source game collides both sides, or fix the winding (spec §7.2) |
| `content-needs-a-uri` | ERROR | content '{}' needs a uri |
| `corridor-reaches-more-than-m` | WARN | corridor reaches more than 2 m past the road edge |
| `covers-of-the-terrain-the` | WARN | covers {} % of the terrain: the rest has no macro |
| `crosses-itself` | WARN | {} crosses itself |
| `curve-should-start-at-water` | WARN | curve should start at water depth 0 |
| `cycle` | ERROR | cycle: {} |
| `danger-and-caution-values-are` | WARN | danger and caution values are 0..1 |
| `dash-lengths-on-a-line` | WARN | dash lengths on a line that is not dashed or dotted |
| `dashed-without-dash-lengths-a` | NOTE | dashed without dash lengths: a tool picks its own |
| `decal-object-on-a-mesh` | WARN | decal object on a mesh without the 'decal' role |
| `declares-but-uses-v-features` | WARN | declares 0.1 but uses v0.2 features: {} |
| `declares-but-uses-v-features-2` | WARN | declares {} but uses v0.3 features: {} |
| `declares-but-uses-which-needs` | ERROR | declares {} but uses {}, which needs 0.4 (a reader of an earlier version would load every mesh: spec 3.5) |
| `deformable-data-on-a-surface` | WARN | deformable data on a '{}' surface |
| `depth-per-pass-cannot-exceed` | ERROR | depth_per_pass cannot exceed max_depth |
| `distances-must-not-be-negative` | ERROR | distances must not be negative |
| `do-not-join-the-previous` | WARN | {} do not join: the previous one ends at {} |
| `does-not-match-its-hash` | WARN | {} does not match its hash: the file changed |
| `does-not-resolve-to-a` | ERROR | {} does not resolve to a point |
| `drag-behaviour-without-drag-coefficient` | WARN | drag behaviour without drag_coefficient: engines will guess |
| `drape-or-carve-but-the` | NOTE | drape or carve, but the track has no geometry.terrain: the rule has nothing to act on |
| `drape-the-road-is-meant` | WARN | drape: the road is meant to follow the terrain, but its centerline differs from it at {} of the sampled points, worst {} m at s = {} |
| `drs-zone-on-an-open` | WARN | DRS zone on an open track |
| `duplicate-camera-id` | ERROR | duplicate camera id '{}' |
| `duplicate-control-id` | ERROR | duplicate control id '{}' |
| `duplicate-crg-id` | ERROR | duplicate CRG id '{}' |
| `duplicate-edge-id` | ERROR | duplicate edge id '{}' |
| `duplicate-id` | ERROR | duplicate id '{}' |
| `duplicate-id-2` | ERROR | duplicate {} id '{}' |
| `duplicate-layout-id` | ERROR | duplicate layout id '{}' |
| `duplicate-light-id` | ERROR | duplicate light id '{}' |
| `duplicate-marking-id` | ERROR | duplicate marking id '{}' |
| `duplicate-mesh-id` | ERROR | duplicate mesh id '{}' |
| `duplicate-scatter-id` | ERROR | duplicate scatter id '{}' |
| `duplicate-sector-id` | ERROR | duplicate sector id '{}' |
| `duplicate-set-id` | ERROR | duplicate set id '{}' |
| `duplicate-space-id` | ERROR | duplicate space id '{}' |
| `duplicate-split-id` | ERROR | duplicate split id '{}' |
| `duplicate-variant-id` | ERROR | duplicate variant id '{}' |
| `duplicate-zone-id` | ERROR | duplicate zone id '{}' |
| `edge-snap-without-a-reach` | NOTE | edge_snap without a reach: a tool decides how far the end may move |
| `encoding-needs-maps` | ERROR | encoding '{}' needs maps |
| `end-but-s-m-is` | WARN | 'end', but s = {} m is not at the end of road '{}' ({} m) |
| `end-must-be-after-start` | ERROR | end must be after start |
| `equals-s-start-a-full` | ERROR | {} equals s_start (a full lap is s_start 0 and s_end = the lap length) /  |
| `extent-must-be-x-min` | ERROR | extent must be [x_min, y_min, x_max, y_max] |
| `faces-with-indices-outside-the` | ERROR | {} faces with indices outside the palette (0..{}), e.g. {} |
| `factor-outside` | WARN | factor {} outside {}..{} |
| `false-keep-this-file-to` | NOTE | false: keep this file to yourself; do not publish or upload it |
| `file-load-error` | ERROR | {} |
| `file-not-found` | ERROR / WARN | file not found: {} |
| `fill-is-meant-for-puddles` | NOTE | fill is meant for puddles |
| `finish-must-come-after-start` | ERROR | finish ({}) must come after start ({}) |
| `flee-without-flee-distance-engines` | WARN | flee without flee_distance: engines will guess |
| `gain-is-linear-not-db` | WARN | {}: gain is linear, not dB |
| `geometry-reaches-m-from-the` | NOTE | geometry reaches {} m from the origin; meshes use chunk or tile origins (spec §7.6) |
| `geometry-reaches-m-from-the-origin` | WARN | geometry reaches {} m from the origin; float32 engines lose precision beyond ~10 km. Re-origin near the centroid and record environment.origin_offset (spec §4.4) |
| `give-either-texcoord-or-extent` | ERROR | give either texcoord or extent |
| `give-exactly-one-of-band` | ERROR | give exactly one of band, polygon, sphere |
| `give-t-a-line-or` | ERROR | give t (a line) or t_min and t_max (a patch), not both |
| `given-but-void-fill-is` | NOTE | given, but void_fill is not from_other_source |
| `grade-separated-but-roads-and` | NOTE | grade_separated, but roads '{}' and '{}' are only {} m apart in height: is it at_grade? |
| `has-no-area` | WARN | {} has no area |
| `has-no-deformable-layer-to` | WARN | '{}' has no deformable layer to sweep |
| `has-the-roles-but-no` | WARN | '{}' has the roles {} but no Mesh prim carries stj:collision = true: no prim is collision surface (spec §7.2) |
| `height-blend-but-no-palette` | WARN | height blend, but no palette layer has a height (albedo alpha or height map) |
| `height-jumps-m-between-neighbouring` | WARN | height jumps {} m between neighbouring points: metres, not centimetres? |
| `hole-lies-outside-the-footprint` | WARN | hole lies outside the footprint |
| `hole-lies-outside-the-polygon` | WARN | hole lies outside the polygon |
| `id-map-takes-exactly-one` | ERROR | id_map takes exactly one map |
| `ignored-time-by-scrubs-the` | NOTE | ignored: time_by scrubs the animation |
| `image-is-x-a-raster` | ERROR | image is {} x {}: a raster over an extent needs at least 2 x 2 |
| `inner-angle-must-not-exceed` | ERROR | inner_angle must not exceed outer_angle |
| `inputs-of-defaults-to-not` | WARN | inputs:{} of '{}' defaults to {}, not 1 (the picture of the source) |
| `is-also-a-scan-source` | ERROR | '{}' is also a scan source: ids are shared |
| `is-an-enum-signal-use` | ERROR | '{}' is an enum signal: use eq, ne or in |
| `is-an-enum-signal-use-map` | ERROR | '{}' is an enum signal: use map, not curve |
| `is-given-as-source-and` | WARN | '{}' is given as source and again in sources |
| `is-itself-substituted-substitution-is` | ERROR | '{}' is itself substituted: substitution is one step, no chains |
| `is-listed-as-a-texture` | NOTE | '{}' is listed as a texture but no USD mesh names it |
| `is-not-a-member-of` | ERROR | '{}' is not a member of the junction |
| `is-not-a-style` | WARN | '{}' is not a {} style |
| `is-not-a-value-of` | ERROR | '{}' is not a value of '{}' ({}) |
| `is-not-a-value-of-2` | ERROR | '{}' is not a value of '{}' |
| `is-not-shipped-with-this` | NOTE | {} is not shipped with this package |
| `is-numeric` | ERROR | '{}' is numeric ({}) |
| `is-numeric-use-curve-not` | ERROR | '{}' is numeric: use curve, not map |
| `is-used-by-a-usd` | NOTE | '{}' is used by a USD mesh but not listed |
| `its-base-is-not-this` | ERROR | its base is {}, not this file |
| `its-meshes-hold-no-collision` | WARN | its meshes hold no collision, though the default layout has one |
| `joins-a-road-end-to` | ERROR | joins a road end to itself |
| `k-above-air-temperature-is` | WARN | {} K above air temperature is implausible |
| `kg-but-usdphysics-on-says` | WARN | {} kg, but UsdPhysics on {} says {} kg; the STJ JSON is normative (spec §7.2) |
| `kg-mass-is-in-kg` | WARN | {} kg: mass is in kg |
| `kind-but-no-structure-covers` | NOTE | kind '{}', but no structure covers it: say so in structures[] |
| `lapped-track-uses-start-finish` | WARN | lapped track uses start/finish; use start_finish |
| `length-a-unit-vector-is` | WARN | length {}: a unit vector is expected |
| `length-m-differs-from-m` | WARN | {} length {} m differs from {} m by more than 1% |
| `lights-lit-but-start-procedure` | WARN | {} lights lit, but start_procedure.lights.count is {} |
| `load-error` | ERROR | {} |
| `lod-object-on-a-mesh` | WARN | lod object on a mesh without the 'lod' role |
| `lods-need-the-prototype-s` | ERROR | LODs need the prototype's USD mesh |
| `m-amplitudes-are-in-metres` | WARN | {} m: amplitudes are in metres |
| `m-but-the-next-note` | WARN | {} m, but the next note is {} m away |
| `m-deep-depths-are-in` | WARN | {} m deep: depths are in metres |
| `m-depths-are-in-metres` | WARN | {} m: depths are in metres |
| `m-for-level-s-m` | NOTE | {} m for {} level(s): {} m a level |
| `m-heights-are-in-metres` | WARN | {} m: heights are in metres |
| `m-high-lengths-are-in` | WARN | {} m high: lengths are in metres |
| `m-is-beyond-m` | ERROR | {} = {} m is beyond {} ({} m) |
| `m-is-beyond-road-m` | ERROR | {} m is beyond road '{}' ({} m) |
| `m-is-beyond-the-reference` | ERROR | {} = {} m is beyond the reference line ({} m) |
| `m-is-longer-than-the` | WARN | {} m is longer than the section ({} m) |
| `m-is-not-beyond-the` | WARN | {} m is not beyond the last LOD switch ({} m) |
| `m-of-snow-depths-are` | WARN | {} m of snow: depths are in metres |
| `m-of-water-depths-are` | WARN | {} m of water: depths are in metres |
| `m-per-repeat-tile-is` | WARN | {} m per repeat: tile is metres per repeat, not repeats per metre |
| `m-radii-are-in-metres` | WARN | {} m: radii are in metres |
| `m-s-km-h-speeds` | WARN | {} m/s = {} km/h: speeds are in m/s |
| `m-s-speed-limits-are` | WARN | {} m/s: speed limits are in m/s (km/h given?) |
| `m-s-speeds-are-in` | WARN | {} m/s: speeds are in m/s |
| `m-spread-is-one-standard` | WARN | {} m: spread is one standard deviation across the line |
| `m-wide-lengths-are-in` | WARN | {} m wide: lengths are in metres |
| `mask-and-softness-are-only` | NOTE | mask and softness are only used by method 'mask'; ignored for '{}' |
| `mask-blend-is-provisional-the` | NOTE | mask blend is provisional: the formula is not fitted to any engine (spec §8.7) |
| `mask-is-x-heightmap-is` | ERROR | mask is {} x {}, heightmap is {} x {} |
| `masks-for-palette-layers-one` | ERROR | {} masks for {} palette layers: one per layer after the first |
| `material-carries-no-texture-maps` | NOTE | material '{}' carries: {} / no texture maps (constants only) |
| `material-has-no-binding-and` | WARN | material '{}' has no binding and there is no default surface |
| `material-has-no-binding-it` | NOTE | material '{}' has no binding; it uses the default surface '{}' |
| `material-has-no-interface-input` | WARN | material '{}' has no interface input '{}' (inputs:{}): nothing reads it |
| `material-has-no-interface-input-inputs` | WARN | material '{}' has no interface input '{}' (inputs:{}): the layer cannot be removed |
| `material-has-no-outputs-surface` | ERROR | material '{}' has no outputs:surface: a visual material needs a UsdPreviewSurface fallback |
| `material-input-is-declared-twice` | ERROR | material '{}' input '{}' is declared twice: one input removes one layer |
| `material-input-is-driven-twice` | ERROR | material '{}' input '{}' is driven twice |
| `material-is-a-bake` | NOTE | material '{}' is a bake ({}) |
| `material-is-baked-and-keeps` | WARN | material '{}' is baked and keeps no source: attach the recipe (a MaterialX network on outputs:mtlx:surface, or the source shader and parameters under x_<engine> in customData), or keep the unbaked material (spec §7.7) |
| `material-is-baked-but-stj` | WARN | material '{}' is baked but stj:baked has no 'source' naming what it was baked from |
| `material-not-in` | ERROR | material '{}' not in {} |
| `material-opacity-comes-from-a` | WARN | material '{}': opacity comes from a texture without opacityThreshold; a cutout needs one (0.5 when the source gives none) |
| `material-the-default-surface-is` | WARN | material '{}': the default surface is '{}', not UsdPreviewSurface |
| `max-m-s-speeds-are` | WARN | max {} m/s: speeds are in m/s |
| `may-not-be-redistributed-but` | WARN | {} may not be redistributed, but _metadata.licence does not say the file is not |
| `measured-but-the-surface-has` | WARN | measured, but the surface has an _est annotation |
| `meets` | NOTE | meets: {} |
| `mesh-does-not-say-chunk` | WARN | mesh '{}' does not say chunk '{}', so it is not placed at this origin |
| `mesh-has-no-collision-role` | WARN | mesh '{}' has no 'collision' role; surfaces act on collision meshes |
| `mesh-has-no-collision-role-2` | WARN | mesh '{}' has no 'collision' role |
| `mesh-uses-the-cutout-material` | ERROR | mesh '{}' uses the cutout material '{}' (a card) but is not doubleSided |
| `method-mask-needs-blend-mask` | ERROR | method 'mask' needs blend.mask |
| `mid-but-s-m-is` | WARN | 'mid', but s = {} m is at an end of road '{}' |
| `min-distance-is-greater-than` | ERROR | min_distance {} is greater than max_distance {} |
| `min-must-not-exceed-max` | ERROR | min must not exceed max |
| `mm-h-capacity-is-in` | WARN | {} mm/h: capacity is in mm/h |
| `mm-h-drain-rate-is` | WARN | {} mm/h: drain rate is in mm/h |
| `mm-h-is-beyond-any` | WARN | {} mm/h is beyond any recorded rain rate |
| `mode-needs-a-mass` | ERROR | mode '{}' needs a mass |
| `mode-points-only-without-points` | ERROR | mode 'points_only' without points |
| `mode-tethered-needs-a-tether` | ERROR | mode 'tethered' needs a tether |
| `model-hdri-needs-an-hdri` | ERROR | model 'hdri' needs an hdri block |
| `month-appears-twice` | ERROR | month {} appears twice |
| `more-rain-days-than-days` | ERROR | more rain days than days in a month |
| `more-than-one-colour-map` | WARN | more than one colour map: each replaces the layers' mean colour in turn, only the last shows |
| `more-than-x-the-grip` | WARN | {}: more than 1.5x the grip of dry asphalt (STJ-REF) |
| `mu-replaces-lmux-and-lmuy` | NOTE | mu replaces LMUX and LMUY of the same entry |
| `must-be-greater-than-s` | ERROR | {} must be greater than s_start (only a closed line may cross s = 0) |
| `must-be-uniform-one-value` | ERROR | '{}' must be uniform (one value per face), not {} |
| `must-increase` | ERROR | must increase |
| `must-start-at-keep-a` | ERROR | must start at 0 (keep a survey's kilometre-post offset in a _note) |
| `native-ok-only-means-something` | WARN | native_ok only means something for kind 'terrain', not '{}' |
| `near-must-be-smaller-than` | ERROR | near must be smaller than far |
| `needs` | ERROR | '{}' needs {} |
| `needs-a-reference-line-reference` | ERROR | {} needs a reference line (reference.centerline, or reference.opendrive / reference.length) |
| `needs-s` | ERROR | {} needs s |
| `neither-a-uri-nor-a` | NOTE | neither a uri nor a reference: nothing says where this survey came from |
| `neither-a-variant-nor-a` | WARN | neither a variant nor a weather: the option says nothing |
| `neither-pose-nor-base-the` | WARN | neither pose nor base: the vehicle has no place |
| `neither-s-nor-position-the` | WARN | neither s nor position: the post has no place |
| `no-activation-active-range-or` | NOTE | no activation (active range or spheres): engines decide when to use it |
| `no-cell-size-the-grid` | NOTE | no cell_size: the grid spacing of this product is not recorded |
| `no-height-levels-or-mesh` | NOTE | no height, levels or mesh: an engine has to guess how tall this is |
| `no-height-or-levels-an` | NOTE | no height or levels: an engine has to guess how tall this part is |
| `no-inputs-sha-nothing-says` | NOTE | no inputs_sha256: nothing says whether the baked image is stale |
| `no-inputs-sha-nothing-says-whether` | NOTE | no inputs_sha256: nothing says whether this mesh is stale |
| `no-junction-or-continuation-joins` | NOTE | no junction or continuation joins roads '{}' and '{}' |
| `no-junction-or-continuation-joins-roads` | NOTE | no junction or continuation joins roads '{}' and '{}' at the closing joint |
| `no-layout-includes-it-is` | WARN | no layout includes '{}': it is never loaded |
| `no-licence-stated` | NOTE | no licence stated |
| `no-material-in` | ERROR | no material '{}' in {} |
| `no-material-in-the-usd` | ERROR | no material '{}' in the USD meshes |
| `no-mesh-uses-material-in` | ERROR | no mesh uses material '{}' in {} |
| `no-reference-line` | ERROR | no reference line |
| `no-reference-nothing-says-where` | NOTE | no reference: nothing says where this data came from |
| `no-routes-to-choose-from` | WARN | no routes to choose from |
| `no-sound-file-and-no` | ERROR | no sound file and no x_<engine> block: name a sound file or an engine sound event |
| `no-strip-ends-at-the` | WARN | no strip ends at the first point, so this surface is never used |
| `no-time-range-and-no` | WARN | no time_range and no x_<engine> block: nothing says how it moves |
| `no-time-range-playback-speed` | NOTE | no time_range: playback, speed_by and time_by have no animation to act on |
| `no-usd-mesh-was-read` | NOTE | no USD mesh was read, so the variant sets are not checked |
| `no-variant-set-in-the` | ERROR | no variant set '{}' in the USD meshes |
| `no-weight-map-this-layer` | WARN | no weight map: this layer never shows |
| `no-z-and-no-index` | NOTE | no z and no index: the floor's place in the building is not stated |
| `not-an-stj-override-file` | ERROR | not an STJ-OVERRIDE file |
| `not-given-engines-assume-y` | NOTE | not given: engines assume +Y is true north |
| `not-referenced-by-a-default` | NOTE | not referenced by a default, binding, band, mesh material or base_surface |
| `not-stated-and-source-is` | NOTE | not stated, and source {} is not redistributable: it should be false |
| `not-used-by-any-ground` | NOTE | not used by any ground material or terrain layer |
| `not-used-by-any-instance` | NOTE | not used by any instance set or scatter layer |
| `note-at-s-comes-before` | ERROR | note at s = {} comes before the previous note |
| `note-before-the-start-line` | WARN | note before the start line |
| `note-more-than-m-after` | WARN | note more than 50 m after the finish |
| `of-cells-have-no-measurement` | NOTE | {} of {} cells ({} %) have no measurement (filled: {}) / : engines fill them from the surroundings |
| `of-the-grid-has-no` | WARN | {} % of the grid has no measurement |
| `only-an-underpass-passes-under` | WARN | only an underpass passes under a structure; this is a {} |
| `only-swept-lines-change-the` | NOTE | only swept lines change the loose layer |
| `only-the-colour-encoding-uses` | NOTE | only the colour encoding uses strength; ignored for {} |
| `op-in-needs-a-list` | ERROR | op 'in' needs a list |
| `op-needs-a-single-value` | ERROR | op '{}' needs a single value |
| `open-track-use-start-and` | WARN | open track: use start and finish |
| `opening-m-is-lower-than` | WARN | opening {} m is lower than the clearance {} m |
| `order-must-be-detection-activation` | ERROR | order must be detection, activation, deactivation in race direction |
| `osm-id-given-but-source` | NOTE | osm_id given, but source '{}' is of kind '{}', not osm |
| `outside-check-the-unit` | WARN | {} outside {}..{} {}: check the unit |
| `overlaps-structure-on-the-same` | WARN | overlaps structure '{}' on the same road |
| `overlaps-the-previous-section` | WARN | overlaps the previous section |
| `overlaps-the-previous-section-overlaps` | ERROR | overlaps the previous section / overlaps section {} |
| `own-reference-line-but-no` | NOTE | own reference line but no timing: nothing timed in this layout |
| `people-per-m-more-than` | WARN | {} people per m²: more than a packed crowd |
| `per-m-density-is-instances` | WARN | {} per m²: density is instances per square metre |
| `per-vertex-primvars-need-the` | NOTE | per-vertex primvars need the prototype's USD mesh |
| `physical-is-false-ignored` | NOTE | physical is false: {} ignored |
| `physical-prop-scaled-by-physics` | WARN | physical prop '{}' scaled by {}: physics values are for scale 1 |
| `physics-profile-no-mf-scaling` | WARN | physics profile: no mf_scaling or by_tyre_class (grip is the STJ-REF value) |
| `pit-box-on-a-it` | WARN | pit_box on a {}: it belongs to a garage |
| `pit-lane-on-an-open` | WARN | pit lane on an open track |
| `png-needs-height-min-height` | ERROR | png16 needs height_min < height_max |
| `points-below-the-horizon-the` | NOTE | points below the horizon: the sun is down |
| `portals-belong-to-a-tunnel` | WARN | portals belong to a tunnel, underpass or gallery, not a {} |
| `position-is-ahead-of-position` | WARN | position {} is ahead of position {} along the track |
| `positions-must-be-without-gaps` | ERROR | positions must be 1..{} without gaps or duplicates |
| `prim-not-in` | ERROR | prim '{}' not in {} |
| `prims-for-light-steps` | WARN | {} prims for {} light steps |
| `primvar-is-listed-twice` | ERROR | primvar '{}' is listed twice |
| `primvar-is-not-on` | ERROR | primvar '{}' is not on {} |
| `primvar-missing-on` | ERROR / WARN | primvar '{}' missing on {} |
| `rad-angles-are-in-radians` | WARN | {} rad: angles are in radians (degrees given?) |
| `rad-field-of-view-is` | WARN | {} rad: field of view is in radians |
| `rad-is-degrees-angles-are` | WARN | {} rad is {} degrees: angles are in radians |
| `ref-distance-must-be-smaller` | ERROR | ref_distance must be smaller than max_distance |
| `reference-is-the-reference-line` | ERROR | 'reference' is the reference line's name |
| `reference-line-points-lie-below` | WARN | {} reference-line points lie below sea level |
| `reference-opendrive-is-given-its` | NOTE | reference.opendrive is given: its lateral profile wins over cross_section and terrain |
| `removes-the-force-entirely` | WARN | 0 removes the force entirely |
| `repeats-its-first-point-at` | NOTE | {} repeats its first point at the end: a ring is closed without it |
| `resolved` | NOTE | resolved {} |
| `restitution-only-matters-for-barriers` | NOTE | restitution only matters for barriers |
| `road-appears-twice-in-one` | WARN | road '{}' appears twice in one junction |
| `road-has-a-better-rank` | WARN | road '{}' has a better rank than the through road |
| `road-has-no-usable-centerline` | ERROR | road '{}' has no usable centerline |
| `road-not-in` | ERROR | road '{}' not in {} |
| `road-projection-needs-a-reference` | ERROR | 'road' projection needs a reference centerline |
| `roads-and-are-m-apart` | WARN | roads '{}' and '{}' are {} m apart at their junction points |
| `roads-and-differ-by-m` | WARN | roads '{}' and '{}' differ by {} m in height at their junction points: agree the heights, or use kind grade_separated |
| `roads-in-the-file-give` | ERROR | {} roads in the file; give a route to define s |
| `role-lod-needs-a-lod` | ERROR | role 'lod' needs a lod object (of, level) |
| `rolling-start-without-rolling-start` | NOTE | rolling start without rolling_start_speed |
| `route-has-no-usable-step` | ERROR | route '{}' has no usable step |
| `rubber-on-a-loose-surface` | WARN | rubber on a loose '{}' surface: use kind 'swept' |
| `rule-is-not-one-stj` | NOTE | rule '{}' is not one STJ can check |
| `rule-needs-a-value` | ERROR | rule '{}' needs a value |
| `ruts-on-a-surface` | WARN | ruts on a '{}' surface |
| `s-call-adjust-is-in` | WARN | {} s: call_adjust is in seconds |
| `s-end-before-s-start` | ERROR | s_end before s_start on an open reference line |
| `s-end-before-s-start-on` | ERROR | s_end before s_start on an open road |
| `s-end-must-be-after` | ERROR | s_end must be after s_start |
| `s-end-must-be-greater` | ERROR | s_end must be greater than s_start |
| `s-end-must-be-greater-than` | ERROR | s_end must be greater than s_start (driving backwards is direction, not a reversed range) |
| `s-is-outside-sector` | WARN | s = {} is outside sector '{}' ({}..{}) |
| `s-m-is-beyond-road` | ERROR | s = {} m is beyond road '{}' ({} m) |
| `s-m-is-beyond-the` | ERROR | s = {} m is beyond the line ({} m) |
| `s-must-increase` | ERROR | s must increase |
| `s-start-equals-s-end` | ERROR | s_start equals s_end |
| `s-t-pose-with-an` | WARN | (s, t) pose with an OpenDRIVE-only reference: the validator cannot place it |
| `s-times-are-in-seconds` | WARN | {} s: times are in seconds |
| `s-track-temperature-changes-over` | WARN | {} s: track temperature changes over minutes to hours |
| `scale-must-be-positive` | ERROR | scale must be positive |
| `sector-ends-before-it-starts` | ERROR | sector '{}' ends before it starts (in race direction) |
| `sector-flag-is-used-but` | WARN | sector_flag is used, but no marshal sectors are defined |
| `sector-starts-at-s-not` | ERROR | sector '{}' starts at s = {}, not at {} |
| `sectors-end-m-after-the` | ERROR | sectors end {} m after the start; the {} is at {} m |
| `sectors-need-a-start-finish` | ERROR | sectors need a start_finish (lapped) or start (open) line given by s |
| `severity-only-applies-to-turns` | WARN | severity only applies to turns, not '{}' |
| `shape-mesh-needs-the-prototype` | ERROR | shape 'mesh' needs the prototype's mesh |
| `side-with-t-t-is` | WARN | side '{}' with t = {}: t is positive to the left |
| `signal-values-must-increase` | ERROR | signal values must increase |
| `signal-values-outside-check-the` | WARN | signal values outside {}..{} {}: check the unit |
| `sinkage-deeper-than-base-offset` | WARN | sinkage deeper than base_offset, where the hard ground is |
| `sliding-mu-above-peak-mu` | WARN | sliding mu above peak mu |
| `source-forbids-commercial-use-the` | NOTE | source {} forbids commercial use: the same holds for what is made from it |
| `source-has-a-licence-that` | WARN | source '{}' has a licence that asks for attribution, and no licence.attribution |
| `source-has-no-crs-the` | WARN | source '{}' has no crs: the reprojection into this track cannot be checked |
| `source-is-not-redistributable-check` | NOTE | source '{}' is not redistributable: check this product may be published |
| `source-is-share-alike-the` | NOTE | source {} is share-alike: the track data made from it must carry the same terms |
| `spacing-without-a-prototype` | WARN | spacing without a prototype |
| `split-at-s-is-not` | ERROR | split '{}' at s = {} is not after the previous timing point |
| `split-is-not-before-the` | ERROR | split '{}' is not before the finish |
| `stage-declares-upaxis-metersperunit-stj` | WARN | stage declares upAxis {}, metersPerUnit {}: STJ is Z up in metres; converters must apply the stage's own values (spec §7.2) |
| `staggered-start-without-start-interval` | NOTE | staggered start without start_interval |
| `start-but-s-m-is` | WARN | 'start', but s = {} m is not at the start of road '{}' |
| `start-on-an-open-track` | WARN | '{}' start on an open track |
| `starts-m-above-or-below` | WARN | starts {} m above or below where the previous step ends |
| `starts-m-from-where-the` | ERROR | starts {} m from where the previous step ends |
| `stated-m-reference-line-is` | WARN | stated {} m, reference line is {} m |
| `stj-background-kind-is-not` | ERROR | stj:background:kind '{}' is not one of {} |
| `stj-background-min-distance-is` | ERROR | stj:background:min_distance {} is greater than max_distance {} |
| `stj-background-native-ok-only` | WARN | stj:background:native_ok only means something for kind 'terrain' |
| `stj-background-of-names-an` | ERROR | stj:background:of names an unknown mesh '{}' |
| `stop-must-not-come-before` | ERROR | stop ({}) must not come before finish ({}) |
| `switch-distance-must-increase-with` | ERROR | switch_distance must increase with the level |
| `t-m-is-more-than` | WARN | t = {} m is more than 5 m off the road edge |
| `t-min-above-t-max` | ERROR | t_min above t_max |
| `t-min-must-be-smaller` | ERROR | t_min must be smaller than t_max |
| `t-must-increase` | ERROR | t must increase |
| `tangent-length-m-against-a` | WARN | tangent length {} m against a {} m segment: tangents are dP/du over the segment, about its length |
| `tangents-for-points` | ERROR | {} tangents for {} points |
| `tangents-in-needs-tangents-out` | ERROR | tangents_in needs tangents_out |
| `tangents-out-is-given-it` | NOTE | tangents_out is given: it wins over tangents |
| `template-t-to-is-narrower` | WARN | template '{}' (t {} to {}) is narrower than the drivable width (-{} to {}) |
| `terrains-in-an-array-need` | ERROR | terrains in an array need an id |
| `texture-of-declares-no-colour` | WARN | texture {} of '{}' declares no colour space (sourceColorSpace raw or sRGB) |
| `the-albedo-alpha-already-holds` | WARN | the albedo alpha already holds {}: one of the two is ignored |
| `the-albedo-alpha-already-holds-the` | WARN | the albedo alpha already holds the height: the height map is ignored |
| `the-albedo-alpha-holds-data` | WARN | the albedo alpha holds data, but this {} has no alpha channel |
| `the-centerline-cross-section-or` | WARN | the centerline, cross-section or surface bands changed since this mesh was generated: it is stale |
| `the-colour-encoding-is-an` | WARN | the colour encoding is an average colour, not occlusion: use kind 'tint' |
| `the-first-layer-is-the` | WARN | the first layer is the base: its weight is 1 minus the others, this map is ignored |
| `the-first-section-has-nothing` | NOTE | the first section has nothing to blend from: ignored |
| `the-layers-weights-blend-or` | WARN | the layers, weights, blend or macro maps changed since the fallback was baked: it is stale |
| `the-of-road-already-carries` | WARN | the {} of road '{}' already carries on in continues[{}] |
| `the-part-reaches-outside-the` | WARN | the part reaches outside the building's footprint |
| `the-role-is-one-number` | WARN | the role '{}' is one number, but '{}' is {} |
| `the-role-tint-needs-components` | WARN | the role 'tint' needs 3 components (or 4, the last ignored), but '{}' is {} |
| `the-root-layer-brings-in` | WARN | the root layer brings in the layout_only mesh '{}' with an active prim {}: a USD viewer shows it with the default layout; author active = false (spec §7.8) |
| `the-space-reaches-outside-the` | WARN | the space reaches outside the building's footprint |
| `the-sun-is-fixed-date` | NOTE | the sun is fixed: date, time and place no longer move it |
| `the-terrain-has-no-ground` | NOTE | the terrain has no ground layers: the map acts on the base colour only |
| `the-terrain-rule-is-under` | WARN | the terrain rule is '{}' under this {}: a structure stands apart from the ground, so it should be free |
| `the-through-road-is-not` | NOTE | the through road is not joined onto anything: join is ignored |
| `the-two-road-ends-are` | WARN | the two road ends are {} m apart |
| `the-two-road-ends-differ` | WARN | the two road ends differ by {} m in height |
| `the-two-templates-have-a` | ERROR | the two templates have a different number of points, so they cannot be blended |
| `tier-b-only-engines-without` | NOTE | Tier B only: engines without a soil model get nothing; add Tier A (spec §6.6) |
| `tile-appears-twice` | ERROR | tile {} appears twice |
| `times-of-session-must-not` | ERROR | times of session '{}' must not decrease |
| `to-m-is-outside-road` | ERROR | {} to {} m is outside road '{}' ({} m) |
| `track-info-type-is-but` | WARN | track_info.type is '{}' but the centerline is open |
| `track-info-type-is-but-the` | WARN | track_info.type is '{}' but the centerline is closed |
| `true-but-source-is-not` | WARN | true, but source {} is not redistributable |
| `trunk-collision-without-collision-radius` | NOTE | trunk collision without collision_radius |
| `two-floors-with-index` | WARN | two floors with index {} |
| `two-lods-have-the-same` | ERROR | two LODs have the same level |
| `type-converted-without-converted-from` | WARN | type 'converted' without converted_from |
| `unknown-chunk-tiles-are-named` | ERROR | unknown chunk '{}' (tiles are named tile_<i>_<j>) |
| `unknown-crg` | ERROR | unknown CRG '{}' |
| `unknown-ground-layer` | ERROR | unknown ground layer '{}' |
| `unknown-junction` | ERROR | unknown junction '{}' |
| `unknown-line-state` | ERROR | unknown line state '{}' |
| `unknown-mesh` | ERROR | unknown mesh '{}' |
| `unknown-pit-box` | ERROR | unknown pit box '{}' |
| `unknown-post` | ERROR | unknown post '{}' |
| `unknown-prototype` | ERROR | unknown prototype '{}' |
| `unknown-racing-line` | ERROR | unknown racing line '{}' |
| `unknown-road` | ERROR | unknown road '{}' |
| `unknown-road-no-reference-line` | ERROR | unknown road '{}' / no reference line |
| `unknown-route` | ERROR | unknown route '{}' |
| `unknown-sector` | ERROR | unknown sector '{}' |
| `unknown-source` | ERROR | unknown source '{}' |
| `unknown-structure` | ERROR | unknown structure '{}' |
| `unknown-surface` | ERROR | unknown surface '{}' |
| `unknown-template` | ERROR | unknown template '{}' |
| `unknown-terrain` | ERROR | unknown terrain '{}' |
| `unknown-variant` | ERROR | unknown variant '{}' |
| `uri-load-error` | ERROR | {} |
| `usd-file-not-checked-install` | NOTE | USD file not checked: install the pxr module (pip install usd-core) |
| `use-a-greyscale-png-only` | WARN | use a greyscale PNG; only the first channel is read |
| `use-wav-ogg-vorbis-or` | WARN | use WAV, Ogg Vorbis or FLAC; engine sound banks go in x_<engine> |
| `utm-distorts-lengths-by-up` | NOTE | UTM distorts lengths by up to ~1 m/km; a local Transverse Mercator is recommended (spec §4.3) |
| `uv-primvar-missing-on` | ERROR | UV primvar '{}' missing on {} |
| `values-for-points` | ERROR | {} values for {} points |
| `values-with-wa-wb-outside` | ERROR | {} values with wa, wb outside 0..1 or wa + wb > 1 |
| `variant-not-in-set` | ERROR | variant '{}' not in set '{}' ({}) |
| `vec-attributes-cannot-hold-layers` | ERROR | {} VEC4 attributes cannot hold {} layers |
| `violates-the-triangle-inequality-each` | ERROR | violates the triangle inequality (each moment ≤ sum of the other two) |
| `void-fill-is-from-other` | NOTE | void_fill is from_other_source, but void_source does not say which |
| `water-depth-m-depths-are` | WARN | water depth {} m: depths are in metres (1 mm = 0.001) |
| `width-and-depth-must-be` | ERROR | width and depth must be positive |
| `with-mesh-is-for-sets` | WARN | with_mesh is for sets with transforms; a usd set already goes with its own mesh |
| `world-needs-x-and-y` | ERROR | world needs x and y |
| `x-ue-unity-and-ror` | NOTE | {} x {}: UE, Unity and RoR need 2^n + 1 samples per side; converters will resample |
| `x-values-must-increase` | ERROR | x values must increase |
| `x-y-must-be-projected` | ERROR | x/y must be projected metres, not geographic degrees (spec §4.3) |
| `z-min-must-be-smaller` | ERROR | z_min must be smaller than z_max |
| `zero-length-segment-repeated-point` | WARN | zero-length segment (repeated point) |
