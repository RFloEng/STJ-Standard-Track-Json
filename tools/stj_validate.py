"""
STJ Validator
=============
Validates STJ files (.stj.json) and override files (.stj-override.json).

Usage:
    python tools/stj_validate.py <file> [file2 ...] [--schema PATH] [--strict] [--json]

Options:
    --schema PATH   Override the schema file (default: schema/stj.schema.json)
    --strict        Exit non-zero on warnings too
    --json          Print the findings as JSON (severity, path, JSON Pointer, message) instead of text
    -h, --help      Show this help text and exit.

Steps for each file:
  1. Load, expand $ref (spec §3.2); for an override, check it against
     schema/stj-override.schema.json and apply it to its base (spec §3.3, RFC 7396).
  2. Validate the resulting document against the JSON Schema.
  3. Cross-reference rules the schema cannot express (spec §12): surface, mesh, CRG and
     prototype ids exist; s values lie on the reference line; start, splits, sectors,
     finish and pacenotes are ordered along it; grid order; unit sanity (rad vs deg, m/s vs km/h).
     v0.2: signal names and values, terrain grid rules, water,
     substitutions, line states, prop inertia, USD prims and primvars, audio ranges.

Levels: ERROR fails the file; WARN fails it with --strict; NOTE never fails.
"""

import copy
import hashlib
import json
import math
import os
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stj_core as core  # noqa: E402

try:
    from jsonschema import Draft7Validator
except ImportError:
    print("Error: jsonschema is not installed.  Run:  pip install jsonschema")
    sys.exit(1)

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "schema" / "stj.schema.json"
OVERRIDE_SCHEMA = ROOT / "schema" / "stj-override.schema.json"

TOL = 0.01                      # m, for s comparisons
LOOSE_CLASSES = {"gravel", "sand", "mud", "snow", "dirt", "grass"}


class Report:
    """The findings of one validation. `items` holds (level, path, message); `codes` is a parallel list with the stable
    code of each finding (spec §12), so code that unpacks `items` keeps working."""

    def __init__(self):
        self.items = []
        self.codes = []

    def add(self, level, path, msg, code=None):
        self.items.append((level, path, msg))
        self.codes.append(code)

    def error(self, path, msg, code=None):
        self.add("ERROR", path, msg, code)

    def warn(self, path, msg, code=None):
        self.add("WARN", path, msg, code)

    def note(self, path, msg, code=None):
        self.add("NOTE", path, msg, code)

    def count(self, level):
        return sum(1 for i in self.items if i[0] == level)


def _path(parts):
    out = ""
    for p in parts:
        out += f"[{p}]" if isinstance(p, int) else (f".{p}" if out else str(p))
    return out or "(root)"


# ── schema ───────────────────────────────────────────────────────────────────

def schema_errors(doc, schema, rep):
    s = copy.deepcopy(schema)
    s.pop("$id", None)
    for err in sorted(Draft7Validator(s).iter_errors(doc), key=lambda e: list(e.absolute_path)):
        rep.error(_path(err.absolute_path), err.message if len(err.message) < 300 else err.message[:300] + " ...",
                  code=f"schema-{err.validator}")


# ── context ──────────────────────────────────────────────────────────────────

class Ctx:
    """What the cross-reference checks need to know about the document."""

    def __init__(self, doc, base_dir, rep):
        self.doc = doc
        self.base_dir = Path(base_dir)
        self.rep = rep
        surf = doc.get("surfaces") or {}
        self.surface_ids = {k for k in (surf.get("library") or {}) if not k.startswith(("x_", "_"))}
        geo = doc.get("geometry") or {}
        self.meshes = {m["id"]: m for m in geo.get("meshes", []) if isinstance(m, dict) and "id" in m}
        self.crg_ids = {c["id"] for c in geo.get("crg", []) if isinstance(c, dict) and "id" in c}
        scen = doc.get("scenery") or {}
        self.prototype_ids = {k for k in (scen.get("prototypes") or {}) if not k.startswith(("x_", "_"))}
        self.track_type = (doc.get("track_info") or {}).get("type")
        self.line = core.reference_line(doc)
        self.length = None
        self.closed = self.line.closed if self.line else self.track_type in core.LAPPED_TYPES
        self.mesh_names = {}    # mesh id -> (material names, prim names and paths) of USD files that could be read
        self.used_surfaces = set()

    def lapped(self):
        return self.closed

    def file(self, uri):
        return (self.base_dir / uri).resolve()


# ── reference ────────────────────────────────────────────────────────────────

def check_reference(ctx):
    rep, doc = ctx.rep, ctx.doc
    ref = doc.get("reference") or {}
    lengths = {}
    if ctx.line:
        cl = ref["centerline"]
        lengths["centerline"] = ctx.line.length
        for i in ctx.line.zero_length_segments():
            rep.warn(f"reference.centerline.points[{i}]", "zero-length segment (repeated point)", code="zero-length-segment-repeated-point")
        pts = cl["points"]
        if cl.get("closed") and len(pts) > 2 and math.dist(pts[0][:2], pts[-1][:2]) < 1e-6:
            rep.warn("reference.centerline.points", "closed line repeats its first point at the end; leave it out (spec §4.2)", code="closed-line-repeats-its-first")
        prof = cl.get("width_profile")
        if prof:
            for i in range(1, len(prof)):
                if prof[i][0] <= prof[i - 1][0]:
                    rep.error(f"reference.centerline.width_profile[{i}]", "s must increase", code="s-must-increase")
        extent = max(max(abs(p[0]), abs(p[1])) for p in pts)
        geo = doc.get("geometry") or {}
        if extent > 10000 and (geo.get("chunks") or geo.get("tiles")):
            rep.note("reference.centerline", f"geometry reaches {extent:.0f} m from the origin; meshes use chunk or tile origins (spec §7.6)", code="geometry-reaches-m-from-the")
        elif extent > 10000:
            rep.warn("reference.centerline", f"geometry reaches {extent:.0f} m from the origin; float32 engines lose precision "
                     "beyond ~10 km. Re-origin near the centroid and record environment.origin_offset (spec §4.4)", code="geometry-reaches-m-from-the-origin")
    od = ref.get("opendrive")
    if od:
        path = ctx.file(od["uri"])
        if path.is_file():
            try:
                roads = core.opendrive_road_lengths(path)
                route = od.get("route") or ([{"road": next(iter(roads))}] if len(roads) == 1 else None)
                if route is None:
                    rep.error("reference.opendrive.route", f"{len(roads)} roads in the file; give a route to define s", code="roads-in-the-file-give")
                else:
                    total = 0.0
                    for i, r in enumerate(route):
                        if r["road"] not in roads:
                            rep.error(f"reference.opendrive.route[{i}].road", f"road '{r['road']}' not in {od['uri']}", code="road-not-in")
                        else:
                            total += roads[r["road"]]
                    lengths["opendrive"] = total
            except Exception as e:  # noqa: BLE001
                rep.error("reference.opendrive.uri", f"cannot read OpenDRIVE file: {e}", code="cannot-read-opendrive-file")
        else:
            rep.warn("reference.opendrive.uri", f"file not found: {od['uri']}", code="file-not-found")
    if "length" in ref:
        lengths["stated"] = ref["length"]
    # authority: OpenDRIVE > centerline > stated length
    for key in ("opendrive", "centerline", "stated"):
        if key in lengths:
            ctx.length = lengths[key]
            break
    for key, val in lengths.items():
        if ctx.length and abs(val - ctx.length) > 0.01 * ctx.length:
            rep.warn("reference", f"{key} length {val:.1f} m differs from {ctx.length:.1f} m by more than 1%", code="length-m-differs-from-m")
    if od and ctx.line:
        rep.note("reference", "both OpenDRIVE and centerline given: OpenDRIVE is authoritative, (s, t) poses are resolved on the centerline", code="both-opendrive-and-centerline-given")

    info = doc.get("track_info") or {}
    if ctx.line and ctx.track_type:
        if ctx.track_type in core.LAPPED_TYPES and not ctx.line.closed:
            rep.warn("reference.centerline.closed", f"track_info.type is '{ctx.track_type}' but the centerline is open", code="track-info-type-is-but")
        if ctx.track_type in core.OPEN_TYPES and ctx.line.closed:
            rep.warn("reference.centerline.closed", f"track_info.type is '{ctx.track_type}' but the centerline is closed", code="track-info-type-is-but-the")
    if info.get("length") and ctx.length and abs(info["length"] - ctx.length) > 0.02 * ctx.length:
        rep.warn("track_info.length", f"stated {info['length']:.0f} m, reference line is {ctx.length:.0f} m", code="stated-m-reference-line-is")


def check_s(ctx, path, s, what="s"):
    """s must lie on the reference line."""
    if s is None:
        return False
    if ctx.length is None:
        ctx.rep.error(path, f"{what} needs a reference line (reference.centerline, or reference.opendrive / reference.length)", code="needs-a-reference-line-reference")
        return False
    if s > ctx.length + TOL:
        ctx.rep.error(path, f"{what} = {s:.2f} m is beyond the reference line ({ctx.length:.2f} m)", code="m-is-beyond-the-reference")
        return False
    return True


def lap_d(ctx, s, s0):
    """Distance in race direction from s0 to s (wraps on lapped tracks)."""
    d = s - s0
    if ctx.lapped() and ctx.length:
        d %= ctx.length
        if abs(d - ctx.length) < TOL:
            d = 0.0
    return d


# ── geometry ─────────────────────────────────────────────────────────────────

def check_background(ctx, m, p):
    """`background` of a mesh (spec §7.2): the targets exist, the distances are ordered, `native_ok` fits `terrain`."""
    rep = ctx.rep
    b = m["background"]
    if "of" in b:
        if b["of"] == m["id"]:
            rep.error(f"{p}.background.of", "a mesh cannot be the background of itself", code="a-mesh-cannot-be-the")
        elif b["of"] not in ctx.meshes:
            rep.error(f"{p}.background.of", f"unknown mesh '{b['of']}'", code="unknown-mesh")
    lo, hi = b.get("min_distance"), b.get("max_distance")
    if lo is not None and hi is not None and lo > hi:
        rep.error(f"{p}.background", f"min_distance {lo} is greater than max_distance {hi}", code="min-distance-is-greater-than")
    if b.get("native_ok") and b["kind"] != "terrain":
        rep.warn(f"{p}.background.native_ok", f"native_ok only means something for kind 'terrain', not '{b['kind']}'", code="native-ok-only-means-something")


def check_mesh_cycles(ctx, m, p):
    """The chains of `background.of` and `lod.of` lead somewhere: no cycle (a mesh that points at itself is reported on its own)."""
    meshes = {x["id"]: x for x in (ctx.doc.get("geometry") or {}).get("meshes", [])}
    for field, get in (("background.of", lambda x: (x.get("background") or {}).get("of")),
                       ("lod.of", lambda x: (x.get("lod") or {}).get("of"))):
        chain, cur = [m["id"]], get(m)
        if cur == m["id"]:
            continue
        while cur in meshes and cur not in chain:
            chain.append(cur)
            cur = get(meshes[cur])
        if cur in chain:
            members = chain[chain.index(cur):]
            if m["id"] == min(members):                 # once per cycle, not once per member
                ctx.rep.error(f"{p}.{field}", "cycle: " + " -> ".join(members + [cur]), code="cycle")


def check_geometry(ctx):
    rep = ctx.rep
    geo = ctx.doc.get("geometry") or {}
    seen = set()
    for i, m in enumerate(geo.get("meshes", [])):
        p = f"geometry.meshes[{i}]"
        if m["id"] in seen:
            rep.error(f"{p}.id", f"duplicate mesh id '{m['id']}'", code="duplicate-mesh-id")
        seen.add(m["id"])
        roles = set(m.get("roles", []))
        if "lod" in roles and "lod" not in m:
            rep.error(p, "role 'lod' needs a lod object (of, level)", code="role-lod-needs-a-lod")
        if "lod" in m:
            if "lod" not in roles:
                rep.warn(p, "lod object on a mesh without the 'lod' role", code="lod-object-on-a-mesh")
            if m["lod"]["of"] not in ctx.meshes:
                rep.error(f"{p}.lod.of", f"unknown mesh '{m['lod']['of']}'", code="unknown-mesh")
            elif m["lod"]["of"] == m["id"]:
                rep.error(f"{p}.lod.of", "a mesh cannot be a LOD of itself", code="a-mesh-cannot-be-a")
        if "background" in m:
            check_background(ctx, m, p)
        if "background" in m or "lod" in m:
            check_mesh_cycles(ctx, m, p)
        if "decal" in roles or "decal" in m:
            if "decal" in m and "decal" not in roles:
                rep.warn(p, "decal object on a mesh without the 'decal' role", code="decal-object-on-a-mesh")
            if "collision" in roles:
                rep.warn(p, "a decal is a visual layer, not a driving surface: put the collision on its own mesh", code="a-decal-is-a-visual")
            on = (m.get("decal") or {}).get("on")
            if on is not None and on != "terrain":
                if on not in ctx.meshes:
                    rep.error(f"{p}.decal.on", f"unknown mesh '{on}'", code="unknown-mesh")
                elif on == m["id"]:
                    rep.error(f"{p}.decal.on", "a decal cannot lie on itself", code="a-decal-cannot-lie-on")
            if on is None:
                rep.note(p, "a decal without 'on': what it lies on is not stated", code="a-decal-without-on-what")
        for k in ("shadow_map", "specular_map"):
            bk = (m.get("baked") or {}).get(k)
            if bk and not ctx.file(bk["uri"]).is_file():
                rep.warn(f"{p}.baked.{k}.uri", f"file not found: {bk['uri']}", code="file-not-found")
        if m.get("reflective") and "collision" in roles:
            rep.warn(f"{p}.reflective", "a collision mesh is a driving surface: put the mirror on a separate visual mesh", code="a-collision-mesh-is-a")
        path = ctx.file(m["uri"])
        if not path.is_file():
            rep.warn(f"{p}.uri", f"file not found: {m['uri']}", code="file-not-found")
            continue
        if not core.have_pxr():
            rep.note(f"{p}.uri", "USD file not checked: install the pxr module (pip install usd-core)", code="usd-file-not-checked-install")
            continue
        try:
            ctx.mesh_names[m["id"]] = core.usd_names(path)
            up, mpu = core.usd_frame(path)
            if up != "Z" or abs(mpu - 1.0) > 1e-9:
                rep.warn(f"{p}.uri", f"stage declares upAxis {up}, metersPerUnit {mpu}: STJ is Z up in metres; "
                                     "converters must apply the stage's own values (spec §7.2)", code="stage-declares-upaxis-metersperunit-stj")
        except Exception as e:  # noqa: BLE001
            rep.error(f"{p}.uri", f"cannot read USD: {e}", code="cannot-read-usd")
    seen = set()
    for i, c in enumerate(geo.get("crg", [])):
        p = f"geometry.crg[{i}]"
        if c["id"] in seen:
            rep.error(f"{p}.id", f"duplicate CRG id '{c['id']}'", code="duplicate-crg-id")
        seen.add(c["id"])
        if not ctx.file(c["uri"]).is_file():
            rep.warn(f"{p}.uri", f"file not found: {c['uri']}", code="file-not-found")
        if "s_start" in c and "s_end" in c and c["s_end"] <= c["s_start"]:
            rep.error(p, "s_end must be greater than s_start", code="s-end-must-be-greater")
        for k in ("s_start", "s_end"):
            if k in c:
                check_s(ctx, f"{p}.{k}", c[k])


# ── surfaces ─────────────────────────────────────────────────────────────────

def check_curve(rep, path, curve, lo=0.0, hi=1.5):
    xs = [p[0] for p in curve]
    if any(b <= a for a, b in zip(xs, xs[1:])):
        rep.error(path, "x values must increase", code="x-values-must-increase")
    if xs and xs[0] != 0:
        rep.warn(path, "curve should start at water depth 0", code="curve-should-start-at-water")
    for j, p in enumerate(curve):
        if not lo <= p[1] <= hi:
            rep.warn(f"{path}[{j}]", f"factor {p[1]} outside {lo}..{hi}", code="factor-outside")
        if p[0] > 0.05:
            rep.warn(f"{path}[{j}]", f"water depth {p[0]} m: depths are in metres (1 mm = 0.001)", code="water-depth-m-depths-are")


def check_surface_values(ctx, p, s, sid, cls):
    rep = ctx.rep
    for k, v in (s.get("mf_scaling") or {}).items():
        if k.startswith(("x_", "_")):
            continue
        if k in ("LMUX", "LMUY") and v > 1.5:
            rep.warn(f"{p}.mf_scaling.{k}", f"{v}: more than 1.5x the grip of dry asphalt (STJ-REF)", code="more-than-x-the-grip")
        if v == 0:
            rep.warn(f"{p}.mf_scaling.{k}", "0 removes the force entirely", code="removes-the-force-entirely")
    if "wet_response" in s:
        check_curve(rep, f"{p}.wet_response", s["wet_response"])
    if s.get("rolling_resistance", 0) > 0.5:
        rep.warn(f"{p}.rolling_resistance", "above 0.5: check the value is a coefficient, not a force", code="above-check-the-value-is")
    if s.get("tyre_wear", 1) > 10:
        rep.warn(f"{p}.tyre_wear", "above 10: it is a factor on the tyre's wear rate, 1 on dry asphalt", code="above-it-is-a-factor")
    rough = s.get("roughness") or {}
    if "crg_ref" in rough and rough["crg_ref"] not in ctx.crg_ids:
        rep.error(f"{p}.roughness.crg_ref", f"unknown CRG '{rough['crg_ref']}'", code="unknown-crg")
    if rough.get("mean_profile_depth", 0) > 0.02:
        rep.warn(f"{p}.roughness.mean_profile_depth", "above 20 mm: macrotexture is in metres", code="above-mm-macrotexture-is-in")
    d = s.get("deformable")
    if d:
        if cls and cls not in LOOSE_CLASSES:
            rep.warn(f"{p}.deformable", f"deformable data on a '{cls}' surface", code="deformable-data-on-a-surface")
        eff = d.get("effective") or {}
        base = eff.get("base_surface")
        if base is not None:
            if base not in ctx.surface_ids:
                rep.error(f"{p}.deformable.effective.base_surface", f"unknown surface '{base}'", code="unknown-surface")
            elif base == sid:
                rep.error(f"{p}.deformable.effective.base_surface", "a surface cannot be its own base", code="a-surface-cannot-be-its")
            ctx.used_surfaces.add(base)
        if "terramechanics" in d and not eff and "mf_scaling" not in s:
            rep.note(f"{p}.deformable", "Tier B only: engines without a soil model get nothing; add Tier A (spec §6.6)", code="tier-b-only-engines-without")


def check_surfaces(ctx):
    rep, doc = ctx.rep, ctx.doc
    surf = doc.get("surfaces") or {}
    lib = surf.get("library") or {}
    for sid, s in lib.items():
        if sid.startswith(("x_", "_")) or not isinstance(s, dict):
            continue
        p = f"surfaces.library.{sid}"
        check_surface_values(ctx, p, s, sid, s.get("class"))
        for tc, ov in (s.get("by_tyre_class") or {}).items():
            if not tc.startswith(("x_", "_")):
                check_surface_values(ctx, f"{p}.by_tyre_class.{tc}", ov, sid, s.get("class"))

    def ref(path, sid):
        ctx.used_surfaces.add(sid)
        if sid not in ctx.surface_ids:
            rep.error(path, f"unknown surface '{sid}'", code="unknown-surface")

    if "default" in surf:
        ref("surfaces.default", surf["default"])
    seen = {}
    for i, b in enumerate(surf.get("bindings", [])):
        p = f"surfaces.bindings[{i}]"
        ref(f"{p}.surface", b["surface"])
        mesh = ctx.meshes.get(b["mesh_ref"])
        if mesh is None:
            rep.error(f"{p}.mesh_ref", f"unknown mesh '{b['mesh_ref']}'", code="unknown-mesh")
            continue
        if "collision" not in mesh.get("roles", []):
            rep.warn(f"{p}.mesh_ref", f"mesh '{b['mesh_ref']}' has no 'collision' role; surfaces act on collision meshes", code="mesh-has-no-collision-role")
        names = ctx.mesh_names.get(b["mesh_ref"])
        if names:
            if "material" in b and b["material"] not in names[0]:
                rep.error(f"{p}.material", f"material '{b['material']}' not in {mesh['uri']}", code="material-not-in")
            if "prim" in b and b["prim"] not in names[1]:
                rep.error(f"{p}.prim", f"prim '{b['prim']}' not in {mesh['uri']}", code="prim-not-in")
        key = (b["mesh_ref"], b.get("material"), b.get("prim"))
        if key in seen and seen[key] != b["surface"] and "when" not in b:
            rep.error(p, f"binds {key[1] or key[2]} to '{b['surface']}', an earlier binding says '{seen[key]}'", code="binds-to-an-earlier-binding")
        seen[key] = b["surface"]
    bound = {(k[0], k[1]) for k in seen if k[1]} | {(m["mesh_ref"], m["material"]) for m in surf.get("maps", [])}
    for mid, (materials, _nodes) in ctx.mesh_names.items():
        if "collision" not in ctx.meshes[mid].get("roles", []):
            continue
        for mat in materials:
            if mat.startswith(("STJ::surface::", "STJ__surface__")):
                ref(f"geometry.meshes[{mid}] material '{mat}'", mat[len("STJ::surface::"):])
            elif (mid, mat) not in bound:
                if "default" in surf:
                    rep.note(f"geometry.meshes[{mid}]", f"material '{mat}' has no binding; it uses the default surface '{surf['default']}'", code="material-has-no-binding-it")
                else:
                    rep.warn(f"geometry.meshes[{mid}]", f"material '{mat}' has no binding and there is no default surface", code="material-has-no-binding-and")
    for name, sid in (surf.get("opendrive_materials") or {}).items():
        ref(f"surfaces.opendrive_materials.{name}", sid)
    for i, b in enumerate(surf.get("bands", [])):
        p = f"surfaces.bands[{i}]"
        ref(f"{p}.surface", b["surface"])
        check_band(ctx, p, b)
    if ctx.surface_ids and not (surf.get("default") or surf.get("bindings") or surf.get("bands") or ctx.mesh_names):
        rep.warn("surfaces", "a library but no default, bindings or bands: nothing says where the surfaces are", code="a-library-but-no-default")


def check_band(ctx, p, b):
    rep = ctx.rep
    if b["t_min"] >= b["t_max"]:
        rep.error(p, "t_min must be smaller than t_max", code="t-min-must-be-smaller")
    ok = check_s(ctx, f"{p}.s_start", b["s_start"]) & check_s(ctx, f"{p}.s_end", b["s_end"])
    if ok:
        if abs(b["s_end"] - b["s_start"]) < 1e-9:
            rep.error(p, "s_start equals s_end", code="s-start-equals-s-end")
        elif b["s_end"] < b["s_start"] and not ctx.lapped():
            rep.error(p, "s_end before s_start on an open reference line", code="s-end-before-s-start")


# ── timing ───────────────────────────────────────────────────────────────────

def line_s(ctx, path, line):
    if not isinstance(line, dict):
        return None
    if "t_min" in line and "t_max" in line and line["t_min"] >= line["t_max"]:
        ctx.rep.error(path, "t_min must be smaller than t_max", code="t-min-must-be-smaller")
    if "s" in line and check_s(ctx, f"{path}.s", line["s"]):
        return line["s"]
    return None


def check_timing(ctx):
    rep = ctx.rep
    tm = ctx.doc.get("timing") or {}
    if not tm:
        return None
    lapped = ctx.lapped()
    sf = line_s(ctx, "timing.start_finish", tm.get("start_finish"))
    st = line_s(ctx, "timing.start", tm.get("start"))
    fi = line_s(ctx, "timing.finish", tm.get("finish"))
    sp = line_s(ctx, "timing.stop", tm.get("stop"))
    if lapped and ("start" in tm or "finish" in tm):
        rep.warn("timing", "lapped track uses start/finish; use start_finish", code="lapped-track-uses-start-finish")
    if not lapped and "start_finish" in tm and ctx.length is not None:
        rep.warn("timing.start_finish", "open track: use start and finish", code="open-track-use-start-and")

    origin = sf if lapped else st
    end_d = ctx.length if lapped else None
    if not lapped and st is not None and fi is not None:
        if fi <= st:
            rep.error("timing.finish.s", f"finish ({fi:.1f}) must come after start ({st:.1f})", code="finish-must-come-after-start")
        end_d = fi - st
        if sp is not None and sp < fi:
            rep.error("timing.stop.s", f"stop ({sp:.1f}) must not come before finish ({fi:.1f})", code="stop-must-not-come-before")

    # split points: strictly increasing between start and finish
    prev = 0.0
    for i, s in enumerate(tm.get("split_points", [])):
        p = f"timing.split_points[{i}]"
        val = line_s(ctx, p, s)
        if val is None or origin is None:
            continue
        d = lap_d(ctx, val, origin)
        if d <= prev + (TOL if i else 0):
            rep.error(f"{p}.s", f"split '{s['id']}' at s = {val:.1f} is not after the previous timing point", code="split-at-s-is-not")
        if end_d is not None and d >= end_d - TOL:
            rep.error(f"{p}.s", f"split '{s['id']}' is not before the finish", code="split-is-not-before-the")
        prev = d
    ids = [s["id"] for s in tm.get("split_points", [])]
    for dup in {x for x in ids if ids.count(x) > 1}:
        rep.error("timing.split_points", f"duplicate split id '{dup}'", code="duplicate-split-id")

    # sectors: contiguous from origin to finish
    secs = tm.get("sectors", [])
    if secs:
        if origin is None:
            rep.error("timing.sectors", "sectors need a start_finish (lapped) or start (open) line given by s", code="sectors-need-a-start-finish")
        else:
            ids = [s["id"] for s in secs]
            for dup in {x for x in ids if ids.count(x) > 1}:
                rep.error("timing.sectors", f"duplicate sector id '{dup}'", code="duplicate-sector-id")
            covered = 0.0
            for i, sec in enumerate(secs):
                p = f"timing.sectors[{i}]"
                if not (check_s(ctx, f"{p}.s_start", sec["s_start"]) and check_s(ctx, f"{p}.s_end", sec["s_end"])):
                    return origin
                d0 = lap_d(ctx, sec["s_start"], origin)
                d1 = lap_d(ctx, sec["s_end"], origin)
                if lapped and i == len(secs) - 1 and d1 < TOL:
                    d1 = ctx.length
                if abs(d0 - covered) > TOL:
                    what = "the start line" if i == 0 else f"the end of sector '{secs[i - 1]['id']}'"
                    rep.error(f"{p}.s_start", f"sector '{sec['id']}' starts at s = {sec['s_start']:.2f}, not at {what}", code="sector-starts-at-s-not")
                if d1 <= d0:
                    rep.error(p, f"sector '{sec['id']}' ends before it starts (in race direction)", code="sector-ends-before-it-starts")
                covered = d1
            if end_d is not None and abs(covered - end_d) > TOL:
                rep.error("timing.sectors", f"sectors end {covered:.1f} m after the start; the {'lap' if lapped else 'finish'} is at {end_d:.1f} m", code="sectors-end-m-after-the")

    pit = tm.get("pit_lane")
    if pit:
        for k in ("entry_s", "exit_s"):
            if k in pit:
                check_s(ctx, f"timing.pit_lane.{k}", pit[k])
        if not lapped and pit:
            rep.warn("timing.pit_lane", "pit lane on an open track", code="pit-lane-on-an-open")
        if pit.get("speed_limit", 0) > 40:
            rep.warn("timing.pit_lane.speed_limit", f"{pit['speed_limit']} m/s = {pit['speed_limit'] * 3.6:.0f} km/h: speeds are in m/s", code="m-s-km-h-speeds")
        for k in ("limit_start", "limit_end"):
            line_s(ctx, f"timing.pit_lane.{k}", pit.get(k))
        for k, v in (pit.get("session_speed_limits") or {}).items():
            if v > 40:
                rep.warn(f"timing.pit_lane.session_speed_limits.{k}", f"{v} m/s = {v * 3.6:.0f} km/h: speeds are in m/s", code="m-s-km-h-speeds")

    ids = [z["id"] for z in tm.get("drs_zones", [])]
    for dup in {x for x in ids if ids.count(x) > 1}:
        rep.error("timing.drs_zones", f"duplicate zone id '{dup}'", code="duplicate-zone-id")
    for i, z in enumerate(tm.get("drs_zones", [])):
        p = f"timing.drs_zones[{i}]"
        if not lapped:
            rep.warn(p, "DRS zone on an open track", code="drs-zone-on-an-open")
        if all(check_s(ctx, f"{p}.{k}", z[k]) for k in ("detection_s", "activation_s", "deactivation_s")):
            act = lap_d(ctx, z["activation_s"], z["detection_s"])
            deact = lap_d(ctx, z["deactivation_s"], z["detection_s"])
            if not act < deact:
                rep.error(p, "order must be detection, activation, deactivation in race direction", code="order-must-be-detection-activation")

    ids = [c["id"] for c in tm.get("controls", [])]
    for dup in {x for x in ids if ids.count(x) > 1}:
        rep.error("timing.controls", f"duplicate control id '{dup}'", code="duplicate-control-id")
    for i, c in enumerate(tm.get("controls", [])):
        if "s" in c:
            check_s(ctx, f"timing.controls[{i}].s", c["s"])
    for i, sr in enumerate(tm.get("side_roads", [])):
        p = f"timing.side_roads[{i}]"
        check_s(ctx, f"{p}.s", sr["s"])
        if "heading_offset" in sr:
            check_heading(rep, f"{p}.heading_offset", sr["heading_offset"])
    for i, b in enumerate((tm.get("track_limits") or {}).get("boundaries", [])):
        p = f"timing.track_limits.boundaries[{i}]"
        check_s(ctx, f"{p}.s_start", b["s_start"])
        check_s(ctx, f"{p}.s_end", b["s_end"])
        if (b["side"] == "left") != (b["t"] > 0):
            rep.warn(f"{p}.t", f"side '{b['side']}' with t = {b['t']}: t is positive to the left", code="side-with-t-t-is")
    return origin


# ── race ─────────────────────────────────────────────────────────────────────

def check_heading(rep, path, h):
    if abs(h) > 2 * math.pi + 1e-6:
        rep.warn(path, f"{h} rad: angles are in radians (degrees given?)", code="rad-angles-are-in-radians")


def pose_s(ctx, path, pose):
    """Check a pose; return its s for (s, t) poses."""
    rep = ctx.rep
    if not isinstance(pose, dict):
        return None
    if "heading" in pose:
        check_heading(rep, f"{path}.heading", pose["heading"])
    if "heading_offset" in pose:
        check_heading(rep, f"{path}.heading_offset", pose["heading_offset"])
    if "s" in pose:
        if ctx.line is None and ctx.length is not None:
            rep.warn(path, "(s, t) pose with an OpenDRIVE-only reference: the validator cannot place it", code="s-t-pose-with-an")
        if not check_s(ctx, f"{path}.s", pose["s"]):
            return None
        hw = core.half_widths(ctx.doc, pose["s"])
        if hw and not (-hw[1] - 5 <= pose["t"] <= hw[0] + 5):
            rep.warn(f"{path}.t", f"t = {pose['t']} m is more than 5 m off the road edge", code="t-m-is-more-than")
        return pose["s"]
    return None


def check_race(ctx, origin):
    rep = ctx.rep
    race = ctx.doc.get("race") or {}
    grid = race.get("grid", [])
    positions = [g["position"] for g in grid]
    if positions and sorted(positions) != list(range(1, len(positions) + 1)):
        rep.error("race.grid", f"positions must be 1..{len(positions)} without gaps or duplicates", code="positions-must-be-without-gaps")
    behind = []
    for i, g in enumerate(grid):
        s = pose_s(ctx, f"race.grid[{i}].pose", g["pose"])
        if s is not None and origin is not None and ctx.length:
            b = (origin - s) % ctx.length if ctx.lapped() else origin - s
            behind.append((g["position"], b))
    behind.sort()
    for (p1, b1), (p2, b2) in zip(behind, behind[1:]):
        if b2 < b1 - TOL:
            rep.warn("race.grid", f"position {p2} is ahead of position {p1} along the track", code="position-is-ahead-of-position")
    for key in ("pit_boxes", "spawns", "racing_lines"):
        ids = [x["id"] for x in race.get(key, [])]
        for dup in {x for x in ids if ids.count(x) > 1}:
            rep.error(f"race.{key}", f"duplicate id '{dup}'", code="duplicate-id")
    for i, b in enumerate(race.get("pit_boxes", [])):
        pose_s(ctx, f"race.pit_boxes[{i}].pose", b["pose"])
        if "garage_pose" in b:
            pose_s(ctx, f"race.pit_boxes[{i}].garage_pose", b["garage_pose"])
    for i, sp in enumerate(race.get("spawns", [])):
        pose_s(ctx, f"race.spawns[{i}].pose", sp["pose"])
    for i, rl in enumerate(race.get("racing_lines", [])):
        p = f"race.racing_lines[{i}]"
        for key in ("speed", "width"):
            if key in rl and len(rl[key]) != len(rl["points"]):
                rep.error(f"{p}.{key}", f"{len(rl[key])} values for {len(rl['points'])} points", code="values-for-points")
        if rl.get("speed") and max(rl["speed"]) > 120:
            rep.warn(f"{p}.speed", f"max {max(rl['speed'])} m/s: speeds are in m/s", code="max-m-s-speeds-are")
    check_pacenotes(ctx, race.get("pacenotes"), origin)
    sets = race.get("pacenote_sets", [])
    ids = [x["id"] for x in sets]
    for dup in {x for x in ids if ids.count(x) > 1}:
        rep.error("race.pacenote_sets", f"duplicate id '{dup}'", code="duplicate-id")
    for i, st in enumerate(sets):
        check_pacenotes(ctx, st, origin, f"race.pacenote_sets[{i}]")
    check_route_policy(ctx, race.get("route_policy"))
    check_ai(ctx, race.get("ai"))
    check_start_procedure(ctx, race.get("start_procedure"))
    ids = [a["id"] for a in race.get("service_areas", [])]
    for dup in {x for x in ids if ids.count(x) > 1}:
        rep.error("race.service_areas", f"duplicate id '{dup}'", code="duplicate-id")


def check_ai(ctx, ai):
    rep = ctx.rep
    if not ai:
        return
    prev = None
    for i, (s, t_min, t_max) in enumerate(ai.get("corridor", [])):
        p = f"race.ai.corridor[{i}]"
        check_s(ctx, p, s)
        if prev is not None and s <= prev:
            rep.error(p, "s must increase", code="s-must-increase")
        if t_min >= t_max:
            rep.error(p, "t_min must be smaller than t_max", code="t-min-must-be-smaller")
        hw = core.half_widths(ctx.doc, s)
        if hw and (t_max > hw[0] + 2.0 or t_min < -hw[1] - 2.0):
            rep.warn(p, "corridor reaches more than 2 m past the road edge", code="corridor-reaches-more-than-m")
        prev = s
    for i, h in enumerate(ai.get("hints", [])):
        p = f"race.ai.hints[{i}]"
        if check_s(ctx, f"{p}.s_start", h["s_start"]) and check_s(ctx, f"{p}.s_end", h["s_end"]):
            if h["s_end"] < h["s_start"] and not ctx.lapped():
                rep.error(p, "s_end before s_start on an open reference line", code="s-end-before-s-start")
        if h["kind"] in ("brake", "speed_limit") and h.get("value", 0) > 120:
            rep.warn(f"{p}.value", f"{h['value']} m/s: speeds are in m/s", code="m-s-speeds-are-in")
        if h["kind"] in ("danger", "caution") and not 0 <= h.get("value", 0) <= 1:
            rep.warn(f"{p}.value", "danger and caution values are 0..1", code="danger-and-caution-values-are")


def check_start_procedure(ctx, sp):
    rep = ctx.rep
    if not sp:
        return
    for k in ("formation_speed", "rolling_start_speed"):
        if sp.get(k, 0) > 60:
            rep.warn(f"race.start_procedure.{k}", f"{sp[k]} m/s = {sp[k] * 3.6:.0f} km/h: speeds are in m/s", code="m-s-km-h-speeds")
    if sp.get("type") == "rolling" and "rolling_start_speed" not in sp:
        rep.note("race.start_procedure", "rolling start without rolling_start_speed", code="rolling-start-without-rolling-start")
    if sp.get("type") == "staggered" and "start_interval" not in sp:
        rep.note("race.start_procedure", "staggered start without start_interval", code="staggered-start-without-start-interval")
    if sp.get("type") in ("standing", "rolling") and not ctx.lapped():
        rep.warn("race.start_procedure.type", f"'{sp['type']}' start on an open track", code="start-on-an-open-track")
    lights = sp.get("lights") or {}
    if "mesh_ref" in lights:
        if lights["mesh_ref"] not in ctx.meshes:
            rep.error("race.start_procedure.lights.mesh_ref", f"unknown mesh '{lights['mesh_ref']}'", code="unknown-mesh")
        elif lights["mesh_ref"] in ctx.mesh_names:
            for j, n in enumerate(lights.get("prims", [])):
                if n not in ctx.mesh_names[lights["mesh_ref"]][1]:
                    rep.error(f"race.start_procedure.lights.prims[{j}]", f"prim '{n}' not in {ctx.meshes[lights['mesh_ref']]['uri']}", code="prim-not-in")
    if "prims" in lights and "count" in lights and len(lights["prims"]) != lights["count"]:
        rep.warn("race.start_procedure.lights", f"{len(lights['prims'])} prims for {lights['count']} light steps", code="prims-for-light-steps")


# ── edges, cameras ───────────────────────────────────────────────────────────

EDGE_STYLES = {
    "invisible": {"other"},
    "kerb": {"flat", "raised", "rumble", "sausage", "negative", "other"},
    "verge": {"grass", "gravel_trap", "paved_runoff", "other"},
    "barrier": {"wall", "armco", "tyre_wall", "tecpro", "fence", "debris_fence", "tape", "hay_bale", "concrete_block",
                "rock", "earth_bank", "snow_bank", "retaining_wall", "parapet", "other"},
}


def check_edges(ctx, path="edges"):
    rep = ctx.rep
    edges = ctx.doc.get("edges") or []
    ids = [e["id"] for e in edges if "id" in e]
    for dup in {x for x in ids if ids.count(x) > 1}:
        rep.error(path, f"duplicate edge id '{dup}'", code="duplicate-edge-id")
    for i, e in enumerate(edges):
        p = f"{path}[{i}]"
        if "style" in e and e["style"] not in EDGE_STYLES[e["kind"]]:
            rep.warn(f"{p}.style", f"'{e['style']}' is not a {e['kind']} style", code="is-not-a-style")
        ok = check_s(ctx, f"{p}.s_start", e["s_start"]) & check_s(ctx, f"{p}.s_end", e["s_end"])
        if ok and e["s_end"] < e["s_start"] and not ctx.lapped():
            rep.error(p, "s_end before s_start on an open reference line", code="s-end-before-s-start")
        if "t" in e and (e["side"] == "left") != (e["t"] > 0):
            rep.warn(f"{p}.t", f"side '{e['side']}' with t = {e['t']}: t is positive to the left", code="side-with-t-t-is")
        if "surface" in e:
            ctx.used_surfaces.add(e["surface"])
            if e["surface"] not in ctx.surface_ids:
                rep.error(f"{p}.surface", f"unknown surface '{e['surface']}'", code="unknown-surface")
        m = e.get("mesh")
        if m and m["mesh_ref"] not in ctx.meshes:
            rep.error(f"{p}.mesh.mesh_ref", f"unknown mesh '{m['mesh_ref']}'", code="unknown-mesh")
        if e.get("width", 0) > 50:
            rep.warn(f"{p}.width", f"{e['width']} m wide: lengths are in metres", code="m-wide-lengths-are-in")
        if abs(e.get("height", 0)) > 10:
            rep.warn(f"{p}.height", f"{e['height']} m high: lengths are in metres", code="m-high-lengths-are-in")
        if "restitution" in e and e["kind"] != "barrier":
            rep.note(f"{p}.restitution", "restitution only matters for barriers", code="restitution-only-matters-for-barriers")


LINE_MARKINGS = ("centre_line", "lane_line", "edge_line")
PATCH_MARKINGS = ("stop_line", "crosswalk", "arrow", "chevron", "hatching")


def check_markings(ctx):
    """Road markings (spec 7.10): the road exists, s lies on it, line or patch geometry fits the kind."""
    rep, doc = ctx.rep, ctx.doc
    marks = doc.get("markings") or []
    ids = [m["id"] for m in marks]
    for dup in {x for x in ids if ids.count(x) > 1}:
        rep.error("markings", f"duplicate marking id '{dup}'", code="duplicate-marking-id")
    for i, m in enumerate(marks):
        p = f"markings[{i}]"
        road = m.get("road", "reference")
        line = core.road_line(doc, road)
        if line is None:
            rep.error(f"{p}.road", f"unknown road '{road}'" if road != "reference" else "no reference line", code="unknown-road-no-reference-line")
        elif road != "reference":
            for key in ("s_start", "s_end"):
                if m[key] > line.length + TOL:
                    rep.error(f"{p}.{key}", f"{m[key]:.2f} m is beyond road '{road}' ({line.length:.2f} m)", code="m-is-beyond-road-m")
            if m["s_end"] < m["s_start"] and not line.closed:
                rep.error(p, "s_end before s_start on an open road", code="s-end-before-s-start-on")
        else:
            ok = check_s(ctx, f"{p}.s_start", m["s_start"]) & check_s(ctx, f"{p}.s_end", m["s_end"])
            if ok and m["s_end"] < m["s_start"] and not ctx.lapped():
                rep.error(p, "s_end before s_start on an open reference line", code="s-end-before-s-start")
        has_line, has_patch = "t" in m, "t_min" in m or "t_max" in m
        if has_line and has_patch:
            rep.error(p, "give t (a line) or t_min and t_max (a patch), not both", code="give-t-a-line-or")
        elif has_patch and not ("t_min" in m and "t_max" in m):
            rep.error(p, "a patch needs both t_min and t_max", code="a-patch-needs-both-t")
        elif "t_min" in m and m["t_min"] >= m["t_max"]:
            rep.error(p, "t_min must be smaller than t_max", code="t-min-must-be-smaller")
        if m["kind"] in LINE_MARKINGS and has_patch:
            rep.warn(p, f"a {m['kind']} is a line: give t", code="a-is-a-line-give")
        if m["kind"] in PATCH_MARKINGS and has_line:
            rep.warn(p, f"a {m['kind']} is a patch: give t_min and t_max", code="a-is-a-patch-give")
        if m["kind"] == "arrow" and "direction" not in m:
            rep.warn(p, "an arrow needs a direction", code="an-arrow-needs-a-direction")
        if m["kind"] == "text" and "text" not in m:
            rep.warn(p, "a text marking needs text", code="a-text-marking-needs-text")
        if m.get("style") in ("dashed", "dotted") and "dash" not in m:
            rep.note(p, "dashed without dash lengths: a tool picks its own", code="dashed-without-dash-lengths-a")
        if "dash" in m and m.get("style") not in ("dashed", "dotted"):
            rep.warn(f"{p}.dash", "dash lengths on a line that is not dashed or dotted", code="dash-lengths-on-a-line")
        if m.get("width", 0) > 5:
            rep.warn(f"{p}.width", f"{m['width']} m wide: lengths are in metres", code="m-wide-lengths-are-in")
        if "surface" in m:
            ctx.used_surfaces.add(m["surface"])
            if m["surface"] not in ctx.surface_ids:
                rep.error(f"{p}.surface", f"unknown surface '{m['surface']}'", code="unknown-surface")
    for i, r in enumerate(doc.get("roads", [])):
        if r.get("speed_limit", 0) > 70:
            rep.warn(f"roads[{i}].speed_limit", f"{r['speed_limit']} m/s: speeds are in m/s", code="m-s-speeds-are-in")


def check_cameras(ctx):
    rep = ctx.rep
    sets = (ctx.doc.get("cameras") or {}).get("sets", [])
    ids = [s["id"] for s in sets]
    for dup in {x for x in ids if ids.count(x) > 1}:
        rep.error("cameras.sets", f"duplicate set id '{dup}'", code="duplicate-set-id")
    for i, cs in enumerate(sets):
        cam_ids = [c["id"] for c in cs["cameras"]]
        for dup in {x for x in cam_ids if cam_ids.count(x) > 1}:
            rep.error(f"cameras.sets[{i}]", f"duplicate camera id '{dup}'", code="duplicate-camera-id")
        for j, c in enumerate(cs["cameras"]):
            p = f"cameras.sets[{i}].cameras[{j}]"
            fov = c.get("fov")
            if fov:
                if fov[0] > fov[1]:
                    rep.error(f"{p}.fov", "min must not exceed max", code="min-must-not-exceed-max")
                if fov[1] >= math.pi:
                    rep.warn(f"{p}.fov", f"{fov[1]} rad: field of view is in radians", code="rad-field-of-view-is")
            if c["kind"] == "static" and "look_at" not in c:
                rep.warn(p, "a static camera needs look_at", code="a-static-camera-needs-look")
            if "active" in c:
                check_s(ctx, f"{p}.active.s_start", c["active"]["s_start"])
                check_s(ctx, f"{p}.active.s_end", c["active"]["s_end"])
            if "active" not in c and "spheres" not in c:
                rep.note(p, "no activation (active range or spheres): engines decide when to use it", code="no-activation-active-range-or")
            if c.get("near") and c.get("far") and c["near"] >= c["far"]:
                rep.error(p, "near must be smaller than far", code="near-must-be-smaller-than")


def check_route_policy(ctx, pol):
    """race.route_policy names routes[] that exist (spec 7.1)."""
    if not pol:
        return
    routes = {r["id"] for r in ctx.doc.get("routes", []) if isinstance(r, dict) and "id" in r}
    named = ([("default", pol["default"])] if "default" in pol else []) +         [(f"by_session.{k}", v) for k, v in (pol.get("by_session") or {}).items()]
    for where, rid in named:
        if rid not in routes:
            ctx.rep.error(f"race.route_policy.{where}", f"unknown route '{rid}'", code="unknown-route")
    if named and ctx.doc.get("reference") is None and not routes:
        ctx.rep.warn("race.route_policy", "no routes to choose from", code="no-routes-to-choose-from")


def check_pacenotes(ctx, pn, origin, base="race.pacenotes"):
    rep = ctx.rep
    if not pn:
        return
    tm = ctx.doc.get("timing") or {}
    finish = (tm.get("finish") or {}).get("s")
    prev = None
    for i, n in enumerate(pn.get("notes", [])):
        p = f"{base}.notes[{i}]"
        kind = n["kind"]
        if kind == "turn" and ("direction" not in n or "severity" not in n):
            rep.warn(p, "a turn needs direction and severity", code="a-turn-needs-direction-and")
        if kind in ("hairpin", "square", "acute") and "direction" not in n:
            rep.warn(p, f"a {kind} needs a direction", code="a-needs-a-direction")
        if "severity" in n and kind != "turn":
            rep.warn(f"{p}.severity", f"severity only applies to turns, not '{kind}'", code="severity-only-applies-to-turns")
        if not check_s(ctx, f"{p}.s", n["s"]):
            continue
        d = lap_d(ctx, n["s"], origin) if origin is not None else n["s"]
        if prev is not None and d < prev - TOL:
            rep.error(f"{p}.s", f"note at s = {n['s']:.1f} comes before the previous note", code="note-at-s-comes-before")
        prev = d
        if not ctx.lapped() and origin is not None:
            if n["s"] < origin - TOL:
                rep.warn(f"{p}.s", "note before the start line", code="note-before-the-start-line")
            if finish is not None and n["s"] > finish + 50 and kind != "finish":
                rep.warn(f"{p}.s", "note more than 50 m after the finish", code="note-more-than-m-after")


# ── environment, scenery ─────────────────────────────────────────────────────

def check_environment(ctx):
    rep = ctx.rep
    env = ctx.doc.get("environment") or {}
    for k in ("north_heading",):
        if k in env:
            check_heading(rep, f"environment.{k}", env[k])
    geo = env.get("geo_reference") or {}
    proj = (geo.get("proj") or "").lower()
    if any(t in proj for t in ("longlat", "latlong", "epsg:4326", "epsg:4979")):
        rep.error("environment.geo_reference.proj", "x/y must be projected metres, not geographic degrees (spec §4.3)", code="x-y-must-be-projected")
    elif "+proj=utm" in proj or "epsg:326" in proj or "epsg:327" in proj:
        rep.note("environment.geo_reference.proj", "UTM distorts lengths by up to ~1 m/km; a local Transverse Mercator is recommended (spec §4.3)", code="utm-distorts-lengths-by-up")
    if geo and "north_heading" not in env:
        rep.note("environment.north_heading", "not given: engines assume +Y is true north", code="not-given-engines-assume-y")
    check_weather(rep, "environment.default_weather", env.get("default_weather") or {})
    last = {}
    for i, entry in enumerate(env.get("weather_schedule", [])):
        p = f"environment.weather_schedule[{i}]"
        if "weather" in entry:
            check_weather(rep, f"{p}.weather", entry["weather"])
        if "variant" in entry and entry["variant"] not in {v["id"] for v in ctx.doc.get("variants", [])}:
            rep.error(f"{p}.variant", f"unknown variant '{entry['variant']}'", code="unknown-variant")
        if entry["time"] < last.get(entry["session"], -1):
            rep.error(f"{p}.time", f"times of session '{entry['session']}' must not decrease", code="times-of-session-must-not")
        last[entry["session"]] = entry["time"]
    sky = env.get("sky") or {}
    if "hdri" in sky and not ctx.file(sky["hdri"]["uri"]).is_file():
        rep.warn("environment.sky.hdri.uri", f"file not found: {sky['hdri']['uri']}", code="file-not-found")
    if sky.get("model") == "hdri" and "hdri" not in sky:
        rep.error("environment.sky", "model 'hdri' needs an hdri block", code="model-hdri-needs-an-hdri")
    light = env.get("lighting") or {}
    sun_dir = (light.get("sun") or {}).get("direction")
    if sun_dir is not None:
        norm = math.sqrt(sum(c * c for c in sun_dir))
        if abs(norm - 1.0) > 0.01:
            rep.warn("environment.lighting.sun.direction", f"length {norm:.3f}: a unit vector is expected", code="length-a-unit-vector-is")
        elif sun_dir[2] < 0:
            rep.note("environment.lighting.sun.direction", "points below the horizon: the sun is down", code="points-below-the-horizon-the")
        if env.get("default_time") or geo:
            rep.note("environment.lighting.sun.direction", "the sun is fixed: date, time and place no longer move it", code="the-sun-is-fixed-date")
    if "usd_lights" in light and light["usd_lights"] not in ctx.meshes:
        rep.error("environment.lighting.usd_lights", f"unknown mesh '{light['usd_lights']}'", code="unknown-mesh")
    ids = [x["id"] for x in light.get("lights", [])]
    for dup in {x for x in ids if ids.count(x) > 1}:
        rep.error("environment.lighting.lights", f"duplicate light id '{dup}'", code="duplicate-light-id")
    for i, lt in enumerate(light.get("lights", [])):
        if lt["type"] == "spot" and "direction" not in lt:
            rep.error(f"environment.lighting.lights[{i}]", "a spot light needs a direction", code="a-spot-light-needs-a")
        if lt.get("outer_cone_angle", 0) > math.pi / 2:
            rep.warn(f"environment.lighting.lights[{i}].outer_cone_angle", "above pi/2: angles are in radians", code="above-pi-angles-are-in")


def check_weather(rep, p, w):
    if "wind_from_heading" in w:
        check_heading(rep, f"{p}.wind_from_heading", w["wind_from_heading"])
    if w.get("water_depth", 0) > 0.02:
        rep.warn(f"{p}.water_depth", f"{w['water_depth']} m of water: depths are in metres", code="m-of-water-depths-are")
    for k in ("air_temperature", "track_temperature"):
        if k in w and not -50 <= w[k] <= 80:
            rep.warn(f"{p}.{k}", f"{w[k]} °C is implausible", code="c-is-implausible")


def check_scenery(ctx):
    rep = ctx.rep
    sc = ctx.doc.get("scenery") or {}
    used = set()

    def proto(path, pid):
        used.add(pid)
        if pid not in ctx.prototype_ids:
            rep.error(path, f"unknown prototype '{pid}'", code="unknown-prototype")

    for pid, pr in (sc.get("prototypes") or {}).items():
        if pid.startswith(("x_", "_")):
            continue
        m = pr.get("mesh")
        if m and m["mesh_ref"] not in ctx.meshes:
            rep.error(f"scenery.prototypes.{pid}.mesh.mesh_ref", f"unknown mesh '{m['mesh_ref']}'", code="unknown-mesh")
        if pr.get("collision") == "trunk" and "collision_radius" not in pr:
            rep.note(f"scenery.prototypes.{pid}", "trunk collision without collision_radius", code="trunk-collision-without-collision-radius")
        if pr.get("height", 0) > 150:
            rep.warn(f"scenery.prototypes.{pid}.height", f"{pr['height']} m: heights are in metres", code="m-heights-are-in-metres")
        lods = pr.get("lods") or []
        if lods:
            lp = f"scenery.prototypes.{pid}.lods"
            if "mesh" not in pr:
                rep.error(lp, "LODs need the prototype's USD mesh", code="lods-need-the-prototype-s")
            else:
                _mesh_has(ctx, rep, lp, pr["mesh"]["mesh_ref"], nodes=[l["prim"] for l in lods])
            levels = [l["level"] for l in lods]
            if len(set(levels)) != len(levels):
                rep.error(lp, "two LODs have the same level", code="two-lods-have-the-same")
            ordered = sorted(lods, key=lambda l: l["level"])
            dist = [l.get("switch_distance") for l in ordered]
            if any(d is None for d in dist):
                rep.warn(lp, "a LOD without switch_distance: the engine has no distance to switch at", code="a-lod-without-switch-distance")
            elif any(b <= a for a, b in zip(dist, dist[1:])):
                rep.error(lp, "switch_distance must increase with the level", code="switch-distance-must-increase-with")
            far = pr.get("cull_distance")
            if far and dist and dist[-1] is not None and far <= dist[-1]:
                rep.warn(f"scenery.prototypes.{pid}.cull_distance", f"{far:g} m is not beyond the last LOD switch ({dist[-1]:g} m)", code="m-is-not-beyond-the")
        wind = pr.get("wind") or {}
        if wind.get("amplitude", 0) > 3 or wind.get("frequency", 0) > 10:
            rep.warn(f"scenery.prototypes.{pid}.wind", "amplitude is in metres and frequency in Hz: values this large look like a unit slip", code="amplitude-is-in-metres-and")
        if ("weight_primvar" in wind or "phase_primvar" in wind) and "mesh" not in pr:
            rep.note(f"scenery.prototypes.{pid}.wind", "per-vertex primvars need the prototype's USD mesh", code="per-vertex-primvars-need-the")
    for i, ins in enumerate(sc.get("instances", [])):
        p = f"scenery.instances[{i}]"
        proto(f"{p}.prototype", ins["prototype"])
        for j, t in enumerate(ins.get("transforms", [])):
            check_heading(rep, f"{p}.transforms[{j}][3]", t[3])
            if len(t) >= 5 and t[4] <= 0:
                rep.error(f"{p}.transforms[{j}][4]", "scale must be positive", code="scale-must-be-positive")
            for k in (5, 6):
                if len(t) > k:
                    check_heading(rep, f"{p}.transforms[{j}][{k}]", t[k])
        g = ins.get("usd")
        if g:
            if g["mesh_ref"] not in ctx.meshes:
                rep.error(f"{p}.usd.mesh_ref", f"unknown mesh '{g['mesh_ref']}'", code="unknown-mesh")
            elif g["mesh_ref"] in ctx.mesh_names and g["prim"] not in ctx.mesh_names[g["mesh_ref"]][1]:
                rep.error(f"{p}.usd.prim", f"prim '{g['prim']}' not in {ctx.meshes[g['mesh_ref']]['uri']}", code="prim-not-in")
            elif g.get("primvars") and g["mesh_ref"] in ctx.mesh_names:
                check_instance_primvars(ctx, f"{p}.usd", g)
    ids = [x["id"] for x in sc.get("scatter", [])]
    for dup in {x for x in ids if ids.count(x) > 1}:
        rep.error("scenery.scatter", f"duplicate scatter id '{dup}'", code="duplicate-scatter-id")
    for i, layer in enumerate(sc.get("scatter", [])):
        p = f"scenery.scatter[{i}]"
        for j, pr in enumerate(layer["prototypes"]):
            proto(f"{p}.prototypes[{j}].prototype", pr["prototype"])
        if layer["density"] > 1000:
            rep.warn(f"{p}.density", f"{layer['density']} per m²: density is instances per square metre", code="per-m-density-is-instances")
        area = layer["area"]
        for j, sid in enumerate(area.get("surfaces", [])):
            if sid not in ctx.surface_ids:
                rep.error(f"{p}.area.surfaces[{j}]", f"unknown surface '{sid}'", code="unknown-surface")
        for j, sid in enumerate(layer.get("exclude_surfaces", [])):
            if sid not in ctx.surface_ids:
                rep.error(f"{p}.exclude_surfaces[{j}]", f"unknown surface '{sid}'", code="unknown-surface")
        for j, b in enumerate(area.get("bands", [])):
            check_band(ctx, f"{p}.area.bands[{j}]", {**b, "surface": None})
        mask = area.get("mask")
        if mask:
            e = mask["extent"]
            if e[2] <= e[0] or e[3] <= e[1]:
                rep.error(f"{p}.area.mask.extent", "extent must be [x_min, y_min, x_max, y_max]", code="extent-must-be-x-min")
            if not ctx.file(mask["uri"]).is_file():
                rep.warn(f"{p}.area.mask.uri", f"file not found: {mask['uri']}", code="file-not-found")
        ma = area.get("mesh_attribute")
        if ma and ma["mesh_ref"] not in ctx.meshes:
            rep.error(f"{p}.area.mesh_attribute.mesh_ref", f"unknown mesh '{ma['mesh_ref']}'", code="unknown-mesh")
        sr = layer.get("scale_range")
        if sr and sr[0] > sr[1]:
            rep.error(f"{p}.scale_range", "min must not exceed max", code="min-must-not-exceed-max")
    used.update(e["prototype"] for e in ctx.doc.get("edges") or [] if "prototype" in e)
    used.update(c["prototype"] for c in sc.get("crowds", []) if "prototype" in c)
    for pid in sorted(ctx.prototype_ids - used):
        rep.note(f"scenery.prototypes.{pid}", "not used by any instance set or scatter layer", code="not-used-by-any-instance")


# ── v0.2: signals, terrain, water, line states, props, animation, audio, UI ──

ENUM_OPS = {"eq", "ne", "in"}


def _dups(rep, path, items, what):
    ids = [x["id"] for x in items if isinstance(x, dict) and "id" in x]
    for dup in sorted({x for x in ids if ids.count(x) > 1}):
        rep.error(path, f"duplicate {what} id '{dup}'", code="duplicate-id-2")


def _walk_signals(node, path, found):
    """Collect (path, kind, object) for every condition leaf and binding, skipping x_ blocks."""
    if isinstance(node, dict):
        if "signal" in node and ("op" in node or "curve" in node or "map" in node):
            found.append((path, "condition" if "op" in node else "binding", node))
        for k, v in node.items():
            if not k.startswith("x_"):
                _walk_signals(v, f"{path}.{k}" if path else k, found)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _walk_signals(v, f"{path}[{i}]", found)


def check_signals(ctx):
    """Signal names, operators, values and curves of every condition and binding (spec §11.1)."""
    rep = ctx.rep
    found = []
    _walk_signals({k: v for k, v in ctx.doc.items() if k not in ("layouts", "variants")}, "", found)
    lights = (((ctx.doc.get("race") or {}).get("start_procedure") or {}).get("lights") or {}).get("count")
    for p, kind, n in found:
        sig = n["signal"]
        if sig.startswith("x_"):
            continue
        skind, values, rng = core.SIGNALS[sig]
        if kind == "condition":
            op, val = n["op"], n["value"]
            vals = val if op == "in" else [val]
            if op == "in" and not isinstance(val, list):
                rep.error(f"{p}.value", "op 'in' needs a list", code="op-in-needs-a-list")
                continue
            if op != "in" and isinstance(val, list):
                rep.error(f"{p}.value", f"op '{op}' needs a single value", code="op-needs-a-single-value")
                continue
            if skind == "enum":
                if op not in ENUM_OPS:
                    rep.error(f"{p}.op", f"'{sig}' is an enum signal: use eq, ne or in", code="is-an-enum-signal-use")
                for v in vals:
                    if v not in values:
                        rep.error(f"{p}.value", f"'{v}' is not a value of '{sig}' ({', '.join(values)})", code="is-not-a-value-of")
            else:
                for v in vals:
                    if not isinstance(v, (int, float)) or isinstance(v, bool):
                        rep.error(f"{p}.value", f"'{sig}' is numeric ({values})", code="is-numeric")
                    elif rng and ((rng[0] is not None and v < rng[0]) or (rng[1] is not None and v > rng[1])):
                        rep.warn(f"{p}.value", f"{v} outside {rng[0]}..{rng[1]} {values}: check the unit", code="outside-check-the-unit")
                    elif sig == "start_lights_lit" and lights is not None and v > lights:
                        rep.warn(f"{p}.value", f"{v} lights lit, but start_procedure.lights.count is {lights}", code="lights-lit-but-start-procedure")
        else:
            if skind == "enum" and "curve" in n:
                rep.error(p, f"'{sig}' is an enum signal: use map, not curve", code="is-an-enum-signal-use-map")
            if skind != "enum" and "map" in n:
                rep.error(p, f"'{sig}' is numeric: use curve, not map", code="is-numeric-use-curve-not")
            for key in n.get("map", {}):
                if skind == "enum" and key not in values:
                    rep.error(f"{p}.map.{key}", f"'{key}' is not a value of '{sig}'", code="is-not-a-value-of-2")
            xs = [q[0] for q in n.get("curve", [])]
            if any(b <= a for a, b in zip(xs, xs[1:])):
                rep.error(f"{p}.curve", "signal values must increase", code="signal-values-must-increase")
            if rng and xs and ((rng[0] is not None and xs[0] < rng[0] - 1e-9) or (rng[1] is not None and xs[-1] > rng[1] + 1e-9)):
                rep.warn(f"{p}.curve", f"signal values outside {rng[0]}..{rng[1]} {values}: check the unit", code="signal-values-outside-check-the")


def _mesh_has(ctx, rep, path, mesh_ref, material=None, nodes=()):
    if mesh_ref not in ctx.meshes:
        rep.error(f"{path}.mesh_ref", f"unknown mesh '{mesh_ref}'", code="unknown-mesh")
        return
    names = ctx.mesh_names.get(mesh_ref)
    if not names:
        return
    if material is not None and material not in names[0]:
        rep.error(f"{path}.material", f"material '{material}' not in {ctx.meshes[mesh_ref]['uri']}", code="material-not-in")
    for n in nodes:
        if n not in names[1]:
            rep.error(f"{path}.nodes", f"prim '{n}' not in {ctx.meshes[mesh_ref]['uri']}", code="prim-not-in")


def _extent_ok(rep, path, e):
    if e[2] <= e[0] or e[3] <= e[1]:
        rep.error(path, "extent must be [x_min, y_min, x_max, y_max]", code="extent-must-be-x-min")
        return False
    return True


PNG_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


def _png_header(path):
    """(width, height, channels) from a PNG's IHDR, without decoding the image."""
    head = Path(path).read_bytes()[:33]
    if head[:8] != core.PNG_MAGIC:
        raise core.StjLoadError(f"{Path(path).name}: not a PNG file")
    width, height, _depth, ctype = struct.unpack(">IIBB", head[16:26])
    return width, height, PNG_CHANNELS.get(ctype, 1)


def check_terrain_macro(ctx, ter, p):
    """Macro maps over a heightfield (spec §7.4, §8.7)."""
    rep = ctx.rep
    maps = ter.get("macro") or []
    if not maps:
        return
    hm_ext = ter["heightmap"]["extent"]
    has_ground = any("ground_layer" in l for l in ter.get("layers", []))
    if sum(1 for m in maps if m.get("encoding") == "colour") > 1:
        rep.warn(f"{p}.macro", "more than one colour map: each replaces the layers' mean colour in turn, only the last shows", code="more-than-one-colour-map")
    for i, m in enumerate(maps):
        mp = f"{p}.macro[{i}]"
        enc = m.get("encoding", "grey_centred")
        if m.get("kind") == "wetness":
            if "encoding" in m:
                rep.note(f"{mp}.encoding", "a wetness map is 0..1 data, not colour: encoding is ignored", code="a-wetness-map-is-data")
        elif "strength" in m and enc != "colour":
            rep.note(f"{mp}.strength", f"only the colour encoding uses strength; ignored for {enc}", code="only-the-colour-encoding-uses")
        if enc == "colour" and m.get("kind") == "occlusion":
            rep.warn(f"{mp}.kind", "the colour encoding is an average colour, not occlusion: use kind 'tint'", code="the-colour-encoding-is-an")
        if enc in ("colour", "multiply") and not has_ground:
            rep.note(mp, "the terrain has no ground layers: the map acts on the base colour only", code="the-terrain-has-no-ground")
        ext = m.get("extent", hm_ext)
        if "extent" in m and _extent_ok(rep, f"{mp}.extent", ext):
            ix = max(0.0, min(ext[2], hm_ext[2]) - max(ext[0], hm_ext[0]))
            iy = max(0.0, min(ext[3], hm_ext[3]) - max(ext[1], hm_ext[1]))
            area = (hm_ext[2] - hm_ext[0]) * (hm_ext[3] - hm_ext[1])
            share = ix * iy / area if area > 0 else 0.0
            if share < 0.9:
                rep.warn(f"{mp}.extent", f"covers {share * 100:.0f} % of the terrain: the rest has no macro", code="covers-of-the-terrain-the")
        f = ctx.file(m["uri"])
        if not f.is_file():
            rep.warn(f"{mp}.uri", f"file not found: {m['uri']}", code="file-not-found")
            continue
        try:
            w, h, ch = _png_header(f)
        except (core.StjLoadError, OSError, struct.error) as e:
            rep.error(f"{mp}.uri", str(e), code="uri-load-error")
            continue
        if w < 2 or h < 2:
            rep.error(f"{mp}.uri", f"image is {w} x {h}: a raster over an extent needs at least 2 x 2", code="image-is-x-a-raster")
        if enc == "colour" and ch < 3:
            rep.warn(f"{mp}.uri", "a colour map is expected to be RGB or RGBA; this one is greyscale and has no hue", code="a-colour-map-is-expected")


def check_terrain(ctx):
    """Grid rules, layers and terrain-above-road sampling (spec §7.4)."""
    ter = (ctx.doc.get("geometry") or {}).get("terrain")
    if ter:
        check_one_terrain(ctx, ter, "geometry.terrain")


def check_one_terrain(ctx, ter, p):
    rep = ctx.rep
    hm = ter["heightmap"]
    nx, ny = hm["size"]
    ext_ok = _extent_ok(rep, f"{p}.heightmap.extent", hm["extent"])
    if hm["format"] == "png16" and not hm.get("height_min", 0) < hm.get("height_max", 0):
        rep.error(f"{p}.heightmap", "png16 needs height_min < height_max", code="png-needs-height-min-height")
    nd = hm.get("nodata")
    if nd is not None and hm["format"] == "png16" and (nd != int(nd) or not 0 <= nd <= 65535):
        rep.error(f"{p}.heightmap.nodata", f"{nd}: a png16 nodata is a 16-bit integer code (0 to 65535)", code="a-png-nodata-is-a")
    if ext_ok:
        dx = (hm["extent"][2] - hm["extent"][0]) / (nx - 1)
        dy = (hm["extent"][3] - hm["extent"][1]) / (ny - 1)
        if abs(dx - dy) > 1e-6 * max(dx, dy):
            rep.warn(f"{p}.heightmap", f"cells are {dx:.3f} x {dy:.3f} m; terrain engines need square cells", code="cells-are-x-m-terrain")
        if any((n - 1) & (n - 2) for n in (nx, ny)):
            rep.note(f"{p}.heightmap.size", f"{nx} x {ny}: UE, Unity and RoR need 2^n + 1 samples per side; converters will resample", code="x-ue-unity-and-ror")
    _dups(rep, f"{p}.layers", ter.get("layers", []), "layer")
    for i, layer in enumerate(ter.get("layers", [])):
        lp = f"{p}.layers[{i}]"
        ctx.used_surfaces.add(layer["surface"])
        if layer["surface"] not in ctx.surface_ids:
            rep.error(f"{lp}.surface", f"unknown surface '{layer['surface']}'", code="unknown-surface")
        if i == 0 and "weight" in layer:
            rep.warn(f"{lp}.weight", "the first layer is the base: its weight is 1 minus the others, this map is ignored", code="the-first-layer-is-the")
        if i > 0 and "weight" not in layer:
            rep.warn(lp, "no weight map: this layer never shows", code="no-weight-map-this-layer")
        if "weight" in layer and not ctx.file(layer["weight"]["uri"]).is_file():
            rep.warn(f"{lp}.weight.uri", f"file not found: {layer['weight']['uri']}", code="file-not-found")
        if "material" in layer:
            _mesh_has(ctx, rep, f"{lp}.material", layer["material"]["mesh_ref"], layer["material"]["material"])
    check_terrain_macro(ctx, ter, p)
    files = [hm["uri"]] + ([ter["holes"]["uri"]] if "holes" in ter else [])
    missing = [u for u in files if not ctx.file(u).is_file()]
    for u in missing:
        rep.warn(p, f"file not found: {u}", code="file-not-found")
    if missing or not ext_ok:
        return
    try:
        terrain = core.Terrain(ter, ctx.base_dir)
    except (core.StjLoadError, OSError, ValueError) as e:
        rep.error(p, str(e), code="load-error")
        return
    if terrain.void_count:
        share = terrain.void_count / (nx * ny)
        fill = (hm.get("derived") or {}).get("void_fill")
        rep.note(f"{p}.heightmap", f"{terrain.void_count} of {nx * ny} cells ({share * 100:.1f} %) have no measurement"
                                   + (f" (filled: {fill})" if fill else "") + ": engines fill them from the surroundings", code="of-cells-have-no-measurement")
        if share > 0.2:
            rep.warn(f"{p}.heightmap", f"{share * 100:.0f} % of the grid has no measurement", code="of-the-grid-has-no")
    if terrain.height_channels > 1:
        rep.note(f"{p}.heightmap.uri", f"{terrain.height_channels}-channel PNG: only the first channel is the height", code="channel-png-only-the-first")
    if terrain.holes is not None and (terrain.holes.width, terrain.holes.height) != (nx, ny):
        rep.error(f"{p}.holes", f"mask is {terrain.holes.width} x {terrain.holes.height}, heightmap is {nx} x {ny}", code="mask-is-x-heightmap-is")
        return
    if ctx.line:
        off = []
        cl = (ctx.doc.get("reference") or {}).get("centerline") or {}
        s = 0.0
        while s <= ctx.line.length:
            x, y, z, _h = ctx.line.frame(s)
            h = terrain.height(x, y)
            mode = core.terrain_rule_at(cl, s, ctx.line.length if ctx.line.closed else None)[0]
            if mode == "drape":
                if h is not None and abs(h - z) > 0.1:
                    off.append((s, h - z))
            s += 2.0
        if off:
            worst = max(off, key=lambda a: abs(a[1]))
            rep.warn(p, f"drape: the road is meant to follow the terrain, but its centerline differs from it at {len(off)} of the "
                        f"sampled points, worst {worst[1]:+.2f} m at s = {worst[0]:.0f}", code="drape-the-road-is-meant")


POLYGON_BODIES = {"sea", "lake", "pond", "puddle", "pool"}
PATH_BODIES = {"river", "stream", "ford"}


def check_water(ctx):
    """Water bodies, accumulation, drains, shelter and the dry line (spec §6.9, §7.5)."""
    rep = ctx.rep
    w = ctx.doc.get("water")
    if not w:
        return
    bodies = w.get("bodies", [])
    _dups(rep, "water.bodies", bodies, "water body")
    for i, b in enumerate(bodies):
        p = f"water.bodies[{i}]"
        if b.get("physical") is False:
            ignored = [k for k in ("depth", "density", "wading_drag", "flow_speed", "bed_surface", "drivable", "out_of_bounds")
                       if k in b]
            if ignored:
                rep.note(p, f"physical is false: {', '.join(ignored)} ignored", code="physical-is-false-ignored")
            if "mesh" not in b:
                rep.warn(p, "a visual-only body needs a mesh to draw", code="a-visual-only-body-needs")
        if b["kind"] in POLYGON_BODIES and "outline" not in b and b.get("physical") is not False:
            rep.warn(p, f"a {b['kind']} is normally an outline with a level", code="a-is-normally-an-outline")
        if b["kind"] in PATH_BODIES and "path" not in b:
            rep.warn(p, f"a {b['kind']} is normally a path with widths and depths", code="a-is-normally-a-path")
        for j, q in enumerate(b.get("path", [])):
            if q[3] <= 0 or q[4] <= 0:
                rep.error(f"{p}.path[{j}]", "width and depth must be positive", code="width-and-depth-must-be")
            if q[4] > 50:
                rep.warn(f"{p}.path[{j}]", f"{q[4]} m deep: depths are in metres", code="m-deep-depths-are-in")
        if "bed_surface" in b:
            ctx.used_surfaces.add(b["bed_surface"])
            if b["bed_surface"] not in ctx.surface_ids:
                rep.error(f"{p}.bed_surface", f"unknown surface '{b['bed_surface']}'", code="unknown-surface")
        if b.get("drivable") and b.get("out_of_bounds"):
            rep.error(p, "a body cannot be both drivable and out of bounds", code="a-body-cannot-be-both")
        if b["kind"] == "ford" and b.get("drivable") is False:
            rep.warn(f"{p}.drivable", "a ford that cannot be driven through", code="a-ford-that-cannot-be")
        if "fill" in b and b["kind"] != "puddle":
            rep.note(f"{p}.fill", "fill is meant for puddles", code="fill-is-meant-for-puddles")
        if b.get("mesh"):
            _mesh_has(ctx, rep, f"{p}.mesh", b["mesh"]["mesh_ref"], nodes=[b["mesh"]["prim"]] if "prim" in b["mesh"] else ())
    if "sea_level" in w and ctx.line:
        low = [s for s, (x, y, z, _h) in ((s, ctx.line.frame(s)) for s in ctx.line.s) if z < w["sea_level"]]
        if low:
            rep.warn("water.sea_level", f"{len(low)} reference-line points lie below sea level", code="reference-line-points-lie-below")
    acc = w.get("accumulation")
    if acc and _extent_ok(rep, "water.accumulation.extent", acc["extent"]):
        if not ctx.file(acc["uri"]).is_file():
            rep.warn("water.accumulation.uri", f"file not found: {acc['uri']}", code="file-not-found")
        else:
            try:
                img = core.read_png(ctx.file(acc["uri"]))
                if img.channels != 1:
                    rep.warn("water.accumulation.uri", "use a greyscale PNG; only the first channel is read", code="use-a-greyscale-png-only")
            except core.StjLoadError as e:
                rep.error("water.accumulation.uri", str(e), code="accumulation-load-error")
    for i, b in enumerate(w.get("accumulation_bands", [])):
        check_band(ctx, f"water.accumulation_bands[{i}]", {**b, "surface": None})
    _dups(rep, "water.drains", w.get("drains", []), "drain")
    for i, d in enumerate(w.get("drains", [])):
        if "band" in d:
            check_band(ctx, f"water.drains[{i}].band", {**d["band"], "surface": None})
        if d["capacity"] > 1000:
            rep.warn(f"water.drains[{i}].capacity", f"{d['capacity']} mm/h: capacity is in mm/h", code="mm-h-capacity-is-in")
    _dups(rep, "water.shelter", w.get("shelter", []), "shelter")
    for i, sh in enumerate(w.get("shelter", [])):
        if "band" in sh:
            check_band(ctx, f"water.shelter[{i}].band", {**sh["band"], "surface": None})
    dl = w.get("dry_line")
    if dl:
        lines = {l["id"] for l in (ctx.doc.get("race") or {}).get("racing_lines", [])}
        if dl["line"] not in lines:
            rep.error("water.dry_line.line", f"unknown racing line '{dl['line']}'", code="unknown-racing-line")
        if dl["spread"] > 5:
            rep.warn("water.dry_line.spread", f"{dl['spread']} m: spread is one standard deviation across the line", code="m-spread-is-one-standard")


def check_surfaces_v02(ctx):
    """Surface water blocks, substitutions and line states (spec §6.3, §6.8, §6.9)."""
    rep = ctx.rep
    surf = ctx.doc.get("surfaces") or {}
    lib = surf.get("library") or {}
    for sid, s in lib.items():
        if sid.startswith(("x_", "_")) or not isinstance(s, dict):
            continue
        wb = s.get("water") or {}
        if wb.get("storage_depth", 0) > 0.01:
            rep.warn(f"surfaces.library.{sid}.water.storage_depth", f"{wb['storage_depth']} m: depths are in metres", code="m-depths-are-in-metres")
        if wb.get("drain_rate", 0) > 1000:
            rep.warn(f"surfaces.library.{sid}.water.drain_rate", f"{wb['drain_rate']} mm/h: drain rate is in mm/h", code="mm-h-drain-rate-is")
    subs = surf.get("substitutions") or {}
    for src, dst in subs.items():
        p = f"surfaces.substitutions.{src}"
        for sid in (src, dst):
            if sid not in ctx.surface_ids:
                rep.error(p, f"unknown surface '{sid}'", code="unknown-surface")
        ctx.used_surfaces.add(dst)
        if src == dst:
            rep.error(p, "a surface substituted by itself", code="a-surface-substituted-by-itself")
        elif dst in subs:
            rep.error(p, f"'{dst}' is itself substituted: substitution is one step, no chains", code="is-itself-substituted-substitution-is")
    states = surf.get("line_states", [])
    _dups(rep, "surfaces.line_states", states, "line state")
    lines = {l["id"] for l in (ctx.doc.get("race") or {}).get("racing_lines", [])}
    for i, st in enumerate(states):
        p = f"surfaces.line_states[{i}]"
        if st["line"] not in lines:
            rep.error(f"{p}.line", f"unknown racing line '{st['line']}'", code="unknown-racing-line")
        for j, sid in enumerate(st.get("applies_to", [])):
            if sid not in ctx.surface_ids:
                rep.error(f"{p}.applies_to[{j}]", f"unknown surface '{sid}'", code="unknown-surface")
                continue
            s = lib[sid]
            loose = s.get("class") in LOOSE_CLASSES
            if st["kind"] == "rubber" and loose:
                rep.warn(f"{p}.applies_to[{j}]", f"rubber on a loose '{s.get('class')}' surface: use kind 'swept'", code="rubber-on-a-loose-surface")
            if st["kind"] == "swept" and not s.get("deformable"):
                rep.warn(f"{p}.applies_to[{j}]", f"'{sid}' has no deformable layer to sweep", code="has-no-deformable-layer-to")
        for k, g in (st.get("grip_gain") or {}).items():
            if not k.startswith("_") and abs(g) > 0.5:
                rep.warn(f"{p}.grip_gain.{k}", f"{g}: a gain above 0.5 changes grip by more than 50%", code="a-gain-above-changes-grip")
        if "loose_layer_factor" in st and st["kind"] != "swept":
            rep.note(f"{p}.loose_layer_factor", "only swept lines change the loose layer", code="only-swept-lines-change-the")
        if st["spread"] > 5:
            rep.warn(f"{p}.spread", f"{st['spread']} m: spread is one standard deviation across the line", code="m-spread-is-one-standard")
        prof = st.get("profile") or []
        if any(b[0] <= a[0] for a, b in zip(prof, prof[1:])):
            rep.error(f"{p}.profile", "s must increase", code="s-must-increase")
        for j, q in enumerate(prof):
            check_s(ctx, f"{p}.profile[{j}]", q[0])


def check_props(ctx):
    """Rigid-body data of prototypes and how they are placed (spec §8.4)."""
    rep = ctx.rep
    sc = ctx.doc.get("scenery") or {}
    protos = sc.get("prototypes") or {}
    physical = set()
    for pid, pr in protos.items():
        ph = pr.get("physics") if isinstance(pr, dict) and not pid.startswith(("x_", "_")) else None
        if not ph:
            continue
        p = f"scenery.prototypes.{pid}.physics"
        if ph["mode"] != "static":
            physical.add(pid)
        if pr.get("breakable") is True and ph["mode"] != "breakable":
            rep.warn(f"scenery.prototypes.{pid}", f"breakable is true, but physics.mode is '{ph['mode']}': physics wins, set one of them", code="breakable-is-true-but-physics")
        elif pr.get("breakable") is False and ph["mode"] == "breakable":
            rep.warn(f"scenery.prototypes.{pid}", "breakable is false, but physics.mode is 'breakable'", code="breakable-is-false-but-physics")
        if pr.get("collision") == "none":
            rep.warn(f"scenery.prototypes.{pid}", f"collision is 'none', but physics.mode is '{ph['mode']}': a rigid body has a shape to hit", code="collision-is-none-but-physics")
        if ph["mode"] != "static" and "mass" not in ph:
            rep.error(p, f"mode '{ph['mode']}' needs a mass", code="mode-needs-a-mass")
        if ph["mode"] == "tethered" and "tether" not in ph:
            rep.error(p, "mode 'tethered' needs a tether", code="mode-tethered-needs-a-tether")
        if ph["mode"] == "breakable" and "break_impulse" not in ph:
            rep.warn(p, "breakable without break_impulse: engines will guess", code="breakable-without-break-impulse-engines")
        inertia = ph.get("inertia")
        if inertia:
            a, b, c = inertia
            if a > b + c + 1e-9 or b > a + c + 1e-9 or c > a + b + 1e-9:
                rep.error(f"{p}.inertia", "violates the triangle inequality (each moment ≤ sum of the other two)", code="violates-the-triangle-inequality-each")
        if ph.get("mass", 0) > 50000:
            rep.warn(f"{p}.mass", f"{ph['mass']} kg: mass is in kg", code="kg-mass-is-in-kg")
        shape = ph.get("shape") or {}
        need = {"box": ("size",), "cylinder": ("radius", "height"), "capsule": ("radius", "height"),
                "sphere": ("radius",)}.get(shape.get("kind"), ())
        for k in need:
            if k not in shape:
                rep.error(f"{p}.shape", f"a {shape['kind']} needs {k}", code="a-needs")
        if shape.get("kind") == "mesh" and "mesh" not in pr:
            rep.error(f"{p}.shape", "shape 'mesh' needs the prototype's mesh", code="shape-mesh-needs-the-prototype")
    for i, ins in enumerate(sc.get("instances", [])):
        if ins["prototype"] in physical:
            for j, t in enumerate(ins.get("transforms", [])):
                if len(t) >= 5 and abs(t[4] - 1) > 1e-9:
                    rep.warn(f"scenery.instances[{i}].transforms[{j}][4]",
                             f"physical prop '{ins['prototype']}' scaled by {t[4]}: physics values are for scale 1", code="physical-prop-scaled-by-physics")
    for i, e in enumerate(ctx.doc.get("edges") or []):
        if "prototype" in e and e["prototype"] not in ctx.prototype_ids:
            rep.error(f"edges[{i}].prototype", f"unknown prototype '{e['prototype']}'", code="unknown-prototype")
        if "spacing" in e and "prototype" not in e:
            rep.warn(f"edges[{i}].spacing", "spacing without a prototype", code="spacing-without-a-prototype")


def check_animated(ctx):
    """Targets and time ranges (spec §8.5)."""
    rep = ctx.rep
    objs = ctx.doc.get("animated_objects") or []
    _dups(rep, "animated_objects", objs, "animated object")
    for i, a in enumerate(objs):
        p = f"animated_objects[{i}]"
        tgt = a["target"]
        _mesh_has(ctx, rep, f"{p}.target", tgt["mesh_ref"], nodes=tgt["nodes"])
        if "time_range" not in a:
            if not any(k.startswith("x_") for k in a):
                rep.warn(p, "no time_range and no x_<engine> block: nothing says how it moves", code="no-time-range-and-no")
            elif any(k in a for k in ("playback", "speed_by", "time_by")):
                rep.note(p, "no time_range: playback, speed_by and time_by have no animation to act on", code="no-time-range-playback-speed")
        elif a["time_range"][1] <= a["time_range"][0]:
            rep.error(f"{p}.time_range", "end must be after start", code="end-must-be-after-start")
        if "time_by" in a and "playback" in a:
            rep.note(f"{p}.playback", "ignored: time_by scrubs the animation", code="ignored-time-by-scrubs-the")


AUDIO_EXT = {".wav", ".ogg", ".flac"}


def check_audio(ctx):
    """Emitters and reverb zones (spec §8.6)."""
    rep = ctx.rep
    au = ctx.doc.get("audio")
    if not au:
        return
    _dups(rep, "audio.emitters", au.get("emitters", []), "emitter")
    for i, e in enumerate(au.get("emitters", [])):
        p = f"audio.emitters[{i}]"
        if "position" in e and "path" in e:
            rep.warn(p, "both position and path: a point source or a line source, not both", code="both-position-and-path-a")
        if e.get("ref_distance", 0) and e.get("max_distance") and e["ref_distance"] >= e["max_distance"]:
            rep.error(p, "ref_distance must be smaller than max_distance", code="ref-distance-must-be-smaller")
        uri = (e.get("sound") or {}).get("uri")
        if uri is None:
            if not any(k.startswith("x_") for k in e):
                rep.error(p, "no sound file and no x_<engine> block: name a sound file or an engine sound event", code="no-sound-file-and-no")
            elif "position" in e and not e.get("max_distance"):
                rep.note(p, "an engine event without max_distance: the radius where it fires is not stated", code="an-engine-event-without-max")
        else:
            if Path(uri).suffix.lower() not in AUDIO_EXT:
                rep.warn(f"{p}.sound.uri", "use WAV, Ogg Vorbis or FLAC; engine sound banks go in x_<engine>", code="use-wav-ogg-vorbis-or")
            if not ctx.file(uri).is_file():
                rep.warn(f"{p}.sound.uri", f"file not found: {uri}", code="file-not-found")
        if e.get("gain", 1) > 10:
            rep.warn(f"{p}.gain", f"{e['gain']}: gain is linear, not dB", code="gain-is-linear-not-db")
        cone = e.get("cone") or {}
        if "inner_angle" in cone and "outer_angle" in cone and cone["inner_angle"] > cone["outer_angle"]:
            rep.error(f"{p}.cone", "inner_angle must not exceed outer_angle", code="inner-angle-must-not-exceed")
    _dups(rep, "audio.zones", au.get("zones", []), "zone")
    for i, z in enumerate(au.get("zones", [])):
        p = f"audio.zones[{i}].shape"
        sh = z["shape"]
        if "band" in sh:
            check_band(ctx, f"{p}.band", {**sh["band"], "surface": None})
        if "z_min" in sh and "z_max" in sh and sh["z_min"] >= sh["z_max"]:
            rep.error(p, "z_min must be smaller than z_max", code="z-min-must-be-smaller")
        if sum(k in sh for k in ("band", "polygon", "sphere")) != 1:
            rep.error(p, "give exactly one of band, polygon, sphere", code="give-exactly-one-of-band")


def check_track_info(ctx):
    """Media, minimap and records (spec §5.1)."""
    rep = ctx.rep
    info = ctx.doc.get("track_info") or {}
    for k, uri in (info.get("media") or {}).items():
        if not ctx.file(uri).is_file():
            rep.warn(f"track_info.media.{k}", f"file not found: {uri}", code="file-not-found")
    m = info.get("map")
    if m:
        _extent_ok(rep, "track_info.map.extent", m["extent"])
        if not ctx.file(m["uri"]).is_file():
            rep.warn("track_info.map.uri", f"file not found: {m['uri']}", code="file-not-found")
    for i, r in enumerate(info.get("records", [])):
        if r["time"] > 36000:
            rep.warn(f"track_info.records[{i}].time", f"{r['time']} s: times are in seconds", code="s-times-are-in-seconds")


def check_v02_extras(ctx):
    """Environment additions, and v0.2 keys in a file that declares v0.1."""
    rep, doc = ctx.rep, ctx.doc
    env = doc.get("environment") or {}
    season = env.get("season") or {}
    if season.get("snow_depth", 0) > 5:
        rep.warn("environment.season.snow_depth", f"{season['snow_depth']} m of snow: depths are in metres", code="m-of-snow-depths-are")
    for p, wx in [("environment.default_weather", env.get("default_weather") or {})] + \
                 [(f"environment.weather_schedule[{i}].weather", e["weather"]) for i, e in enumerate(env.get("weather_schedule", [])) if "weather" in e]:
        if wx.get("precipitation", 0) > 300:
            rep.warn(f"{p}.precipitation", f"{wx['precipitation']} mm/h is beyond any recorded rain rate", code="mm-h-is-beyond-any")
    for i, lt in enumerate((env.get("lighting") or {}).get("lights", [])):
        if "when" in lt and "schedule" in lt:
            rep.note(f"environment.lighting.lights[{i}]", "both schedule and when: when wins", code="both-schedule-and-when-when")
    if (doc.get("_metadata") or {}).get("version") == "0.1":
        found = [k for k in ("water", "audio", "animated_objects") if k in doc]
        found += ["geometry.terrain"] * ("terrain" in (doc.get("geometry") or {}))
        found += [f"surfaces.{k}" for k in ("substitutions", "line_states") if k in (doc.get("surfaces") or {})]
        found += ["environment.season"] * ("season" in env)
        found += ["ground"] * ("ground" in doc)
        sig = []
        _walk_signals(doc, "", sig)
        found += [p for p, _k, _n in sig[:1]]
        if found:
            rep.warn("_metadata.version", f"declares 0.1 but uses v0.2 features: {', '.join(found[:4])}", code="declares-but-uses-v-features")


def check_layer_texture(rep, path, f, needs_alpha):
    """A ground layer texture is a PNG or a DDS (spec §8.7). A DDS is judged by its header: block-compressed formats are
    what an engine loads, and it should carry its mipmaps."""
    if not core.is_dds(f):
        return
    try:
        h = core.read_dds_header(f)
    except (core.StjLoadError, OSError, struct.error) as e:
        rep.error(path, str(e), code="load-error")
        return
    if h["format"] == "other":
        rep.warn(path, "a DDS format this validator does not know: tools that read the pixels will skip it", code="a-dds-format-this-validator")
    if h["mips"] <= 1 and max(h["width"], h["height"]) > 4:
        rep.warn(path, f"a DDS of {h['width']} x {h['height']} without mipmaps: it shimmers in the distance", code="a-dds-of-x-without")
    if needs_alpha and not h["alpha"] and h["format"] != "other":
        rep.warn(path, f"the albedo alpha holds data, but this {h['format']} has no alpha channel", code="the-albedo-alpha-holds-data")


def check_data_raster_png(rep, path, f):
    """Heights, weights and masks must be exact, so they stay PNG: a block-compressed DDS would corrupt them."""
    if f.is_file() and core.is_dds(f):
        rep.error(path, "a data raster (weights, masks, heights, macro maps) must be a PNG: DDS compression changes the values", code="a-data-raster-weights-masks")


def check_ground(ctx):
    """Ground layers, layered materials and their USD primvars (spec §8.7)."""
    rep, doc = ctx.rep, ctx.doc
    gr = doc.get("ground") or {}
    layers = {k: v for k, v in (gr.get("layers") or {}).items() if not k.startswith(("x_", "_"))}
    used = set()
    for lid, lay in layers.items():
        p = f"ground.layers.{lid}"
        for k in ("albedo", "normal", "height", "roughness", "occlusion"):
            if k in lay and not ctx.file(lay[k]["uri"]).is_file():
                rep.warn(f"{p}.{k}.uri", f"file not found: {lay[k]['uri']}", code="file-not-found")
            elif k in lay:
                check_layer_texture(rep, f"{p}.{k}.uri", ctx.file(lay[k]["uri"]), k == "albedo" and (
                    lay[k].get("height_in_alpha") or lay[k].get("alpha") in ("height", "specular", "roughness", "gloss")))
        alb = lay.get("albedo", {})
        if "alpha" in alb and "height_in_alpha" in alb and (alb["alpha"] == "height") != alb["height_in_alpha"]:
            rep.error(f"{p}.albedo", f"alpha '{alb['alpha']}' contradicts height_in_alpha {str(alb['height_in_alpha']).lower()}", code="alpha-contradicts-height-in-alpha")
        if alb.get("alpha") in ("roughness", "gloss") and "roughness" in lay:
            rep.warn(f"{p}.roughness", f"the albedo alpha already holds {alb['alpha']}: one of the two is ignored", code="the-albedo-alpha-already-holds")
        if alb.get("alpha") == "height" and "height" in lay:
            rep.warn(f"{p}.height", "the albedo alpha already holds the height: the height map is ignored", code="the-albedo-alpha-already-holds-the")
        if not 0.05 <= lay["tile"] <= 1000:
            rep.warn(f"{p}.tile", f"{lay['tile']} m per repeat: tile is metres per repeat, not repeats per metre", code="m-per-repeat-tile-is")
        if "surface" in lay:
            ctx.used_surfaces.add(lay["surface"])
            if lay["surface"] not in ctx.surface_ids:
                rep.error(f"{p}.surface", f"unknown surface '{lay['surface']}'", code="unknown-surface")
        if lay.get("projection") == "road" and not ctx.line:
            rep.error(f"{p}.projection", "'road' projection needs a reference centerline", code="road-projection-needs-a-reference")
    for i, tl in enumerate(((doc.get("geometry") or {}).get("terrain") or {}).get("layers", [])):
        if "ground_layer" in tl:
            used.add(tl["ground_layer"])
            if tl["ground_layer"] not in layers:
                rep.error(f"geometry.terrain.layers[{i}].ground_layer", f"unknown ground layer '{tl['ground_layer']}'", code="unknown-ground-layer")
            if "material" in tl:
                rep.note(f"geometry.terrain.layers[{i}]", "both ground_layer and material: ground_layer wins", code="both-ground-layer-and-material")
    cache = {}
    for i, gm in enumerate(gr.get("materials", [])):
        p = f"ground.materials[{i}]"
        pal = gm["palette"]
        used.update(pal)
        for j, lid in enumerate(pal):
            if lid not in layers:
                rep.error(f"{p}.palette[{j}]", f"unknown ground layer '{lid}'", code="unknown-ground-layer")
        for dup in sorted({x for x in pal if pal.count(x) > 1}):
            rep.warn(f"{p}.palette", f"'{dup}' appears twice", code="appears-twice")
        w = gm["weights"]
        enc = w["encoding"]
        if enc in ("image", "id_map"):
            if "maps" not in w:
                rep.error(f"{p}.weights", f"encoding '{enc}' needs maps", code="encoding-needs-maps")
            elif enc == "image":
                chans = sum(1 if m.get("channels", "rgba") == "gray" else len(m.get("channels", "rgba")) for m in w["maps"])
                if chans < len(pal):
                    rep.error(f"{p}.weights.maps", f"{chans} channels for {len(pal)} palette layers", code="channels-for-palette-layers")
            elif len(w["maps"]) != 1:
                rep.error(f"{p}.weights.maps", "id_map takes exactly one map", code="id-map-takes-exactly-one")
            if ("texcoord" in w) == ("extent" in w):
                rep.error(f"{p}.weights", "give either texcoord or extent", code="give-either-texcoord-or-extent")
            for j, m in enumerate(w.get("maps", [])):
                if not ctx.file(m["uri"]).is_file():
                    rep.warn(f"{p}.weights.maps[{j}].uri", f"file not found: {m['uri']}", code="file-not-found")
        if enc == "vertex_dense" and len(w.get("attributes", [])) * 4 < len(pal):
            rep.error(f"{p}.weights.attributes", f"{len(w.get('attributes', []))} VEC4 attributes cannot hold {len(pal)} layers", code="vec-attributes-cannot-hold-layers")
        fb = gm.get("fallback")
        if fb:
            if not ctx.file(fb["uri"]).is_file():
                rep.warn(f"{p}.fallback.uri", f"file not found: {fb['uri']}", code="file-not-found")
            if "inputs_sha256" not in fb:
                rep.note(f"{p}.fallback", "no inputs_sha256: nothing says whether the baked image is stale", code="no-inputs-sha-nothing-says")
            elif fb["inputs_sha256"] != core.rule_hash(ctx.doc, f"ground.materials[{i}]"):
                rep.warn(f"{p}.fallback", "the layers, weights, blend or macro maps changed since the fallback was baked: it is stale", code="the-layers-weights-blend-or")
        blend = gm.get("blend") or {}
        method = blend.get("method", "height")
        if method == "height" and not any(
                layers.get(l, {}).get("height") or layers.get(l, {}).get("albedo", {}).get("height_in_alpha")
                or layers.get(l, {}).get("albedo", {}).get("alpha") == "height" for l in pal):
            rep.warn(f"{p}.blend", "height blend, but no palette layer has a height (albedo alpha or height map)", code="height-blend-but-no-palette")
        if method == "mask":
            masks = blend.get("mask")
            masks = [masks] if isinstance(masks, dict) else (masks or [])
            if not masks:
                rep.error(f"{p}.blend", "method 'mask' needs blend.mask", code="method-mask-needs-blend-mask")
            elif len(masks) != len(pal) - 1:
                rep.error(f"{p}.blend.mask", f"{len(masks)} masks for {len(pal)} palette layers: one per layer after the first", code="masks-for-palette-layers-one")
            for j, mk in enumerate(masks):
                if not ctx.file(mk["uri"]).is_file():
                    rep.warn(f"{p}.blend.mask[{j}].uri", f"file not found: {mk['uri']}", code="file-not-found")
                else:
                    check_data_raster_png(rep, f"{p}.blend.mask[{j}].uri", ctx.file(mk["uri"]))
                if mk.get("projection") == "road" and not ctx.line:
                    rep.error(f"{p}.blend.mask[{j}].projection", "'road' projection needs a reference centerline", code="road-projection-needs-a-reference")
            if blend.get("softness", 0.15) > 0.5:
                rep.warn(f"{p}.blend.softness", f"{blend['softness']}: a transition wider than half the weight range hides the mask", code="a-transition-wider-than-half")
            rep.note(f"{p}.blend", "mask blend is provisional: the formula is not fitted to any engine (spec §8.7)", code="mask-blend-is-provisional-the")
        elif "mask" in blend or "softness" in blend:
            rep.note(f"{p}.blend", f"mask and softness are only used by method 'mask'; ignored for '{method}'", code="mask-and-softness-are-only")
        for j, mc in enumerate(gm.get("macro", [])):
            if not ctx.file(mc["uri"]).is_file():
                rep.warn(f"{p}.macro[{j}].uri", f"file not found: {mc['uri']}", code="file-not-found")
            if mc["kind"] == "wetness":
                if "encoding" in mc:
                    rep.note(f"{p}.macro[{j}].encoding", "a wetness map is 0..1 data, not colour: encoding is ignored", code="a-wetness-map-is-data")
        if gm["mesh_ref"] not in ctx.meshes:
            rep.error(f"{p}.mesh_ref", f"unknown mesh '{gm['mesh_ref']}'", code="unknown-mesh")
            continue
        if gm["mesh_ref"] not in ctx.mesh_names:
            continue
        tcs = [layers[l]["projection"]["texcoord"] for l in pal if isinstance(layers.get(l, {}).get("projection"), dict)]
        tcs += [w["texcoord"]] if "texcoord" in w else []
        tcs += [mc.get("texcoord", "st") for mc in gm.get("macro", []) if "extent" not in mc]
        check_usd_palette(ctx, p, gm["mesh_ref"], gm["material"], w, len(pal), tcs)
    for lid in sorted(set(layers) - used):
        rep.note(f"ground.layers.{lid}", "not used by any ground material or terrain layer", code="not-used-by-any-ground")


def check_chainage(ctx):
    """Stored chainage and Hermite tangents on the centerline (spec §7.1)."""
    rep = ctx.rep
    cl = (ctx.doc.get("reference") or {}).get("centerline") or {}
    n = len(cl.get("points", []))
    ch = cl.get("chainage")
    if ch is not None:
        p = "reference.centerline.chainage"
        if len(ch) != n:
            rep.error(p, f"{len(ch)} values for {n} points", code="values-for-points")
        elif ch[0] != 0:
            rep.error(p, "must start at 0 (keep a survey's kilometre-post offset in a _note)", code="must-start-at-keep-a")
        elif any(b <= a for a, b in zip(ch, ch[1:])):
            rep.error(p, "must increase", code="must-increase")
        elif ctx.line and abs(ctx.line.length - ctx.line.geometric_length) > 0.01 * ctx.line.geometric_length:
            rep.warn(p, f"chainage gives {ctx.line.length:.1f} m, the geometry {ctx.line.geometric_length:.1f} m: more than 1% apart", code="chainage-gives-m-the-geometry")
    tans, t_out, t_in = cl.get("tangents"), cl.get("tangents_out"), cl.get("tangents_in")
    if t_in is not None and t_out is None:
        rep.error("reference.centerline.tangents_in", "tangents_in needs tangents_out", code="tangents-in-needs-tangents-out")
    if t_out is not None and tans is not None:
        rep.note("reference.centerline.tangents", "tangents_out is given: it wins over tangents", code="tangents-out-is-given-it")
    key_out = "tangents_out" if t_out is not None else "tangents"
    outs = t_out if t_out is not None else tans
    ins = t_in if (t_in is not None and t_out is not None) else outs
    sized = True
    for key, v in (("tangents", tans), ("tangents_out", t_out), ("tangents_in", t_in)):
        if v is not None and len(v) != n:
            rep.error(f"reference.centerline.{key}", f"{len(v)} tangents for {n} points", code="tangents-for-points")
            sized = False
    if outs is not None and sized and ctx.line and ctx.line.t_out:
        pts = ctx.line.points
        key_in = "tangents_in" if (t_in is not None and t_out is not None) else key_out
        for i in range(len(pts) - 1):
            chord = math.dist(pts[i][:2], pts[i + 1][:2])
            if chord <= 1e-6:
                continue
            for key, vec, j in ((key_out, ctx.line.t_out[i], i), (key_in, ctx.line.t_in[i + 1], i + 1)):
                if not 0.3 <= math.hypot(*vec[:2]) / chord <= 3.0:
                    rep.warn(f"reference.centerline.{key}[{j % n}]",
                             f"tangent length {math.hypot(*vec[:2]):.1f} m against a {chord:.1f} m segment: "
                             "tangents are dP/du over the segment, about its length", code="tangent-length-m-against-a")
                    break


def check_surface_maps(ctx):
    """Surfaces that vary inside collision primitives (spec §6.3)."""
    rep = ctx.rep
    maps = (ctx.doc.get("surfaces") or {}).get("maps", [])
    for i, sm in enumerate(maps):
        p = f"surfaces.maps[{i}]"
        for j, sid in enumerate(sm["palette"]):
            ctx.used_surfaces.add(sid)
            if sid not in ctx.surface_ids:
                rep.error(f"{p}.palette[{j}]", f"unknown surface '{sid}'", code="unknown-surface")
        mesh = ctx.meshes.get(sm["mesh_ref"])
        if mesh is None:
            rep.error(f"{p}.mesh_ref", f"unknown mesh '{sm['mesh_ref']}'", code="unknown-mesh")
            continue
        if "collision" not in mesh.get("roles", []):
            rep.warn(f"{p}.mesh_ref", f"mesh '{sm['mesh_ref']}' has no 'collision' role", code="mesh-has-no-collision-role-2")
        if i > 0 and "when" not in maps[i - 1] and any(m["mesh_ref"] == sm["mesh_ref"] and m["material"] == sm["material"]
                                                       for m in maps[:i]):
            rep.warn(p, "an earlier map for the same material has no condition, so this one is never used", code="an-earlier-map-for-the")
        w = sm["weights"]
        if w["encoding"] in ("image", "id_map") and ("texcoord" in w) == ("extent" in w):
            rep.error(f"{p}.weights", "give either texcoord or extent", code="give-either-texcoord-or-extent")
        if sm["mesh_ref"] not in ctx.mesh_names:
            continue
        check_usd_palette(ctx, p, sm["mesh_ref"], sm["material"], w, len(sm["palette"]),
                          [w["texcoord"]] if "texcoord" in w else [])


def check_mu(ctx):
    """Absolute mu per tyre class against surfaces.reference_mu (spec §6.5)."""
    rep = ctx.rep
    surf = ctx.doc.get("surfaces") or {}
    ref = surf.get("reference_mu") or {}
    for cls, mu in ref.items():
        if cls.startswith("_"):
            continue
        if not 0.3 <= mu["peak"] <= 3.0:
            rep.warn(f"surfaces.reference_mu.{cls}.peak", f"{mu['peak']}: a tyre's peak mu on dry asphalt is usually 0.8..2", code="a-tyre-s-peak-mu")
        if mu.get("sliding", 0) > mu["peak"]:
            rep.warn(f"surfaces.reference_mu.{cls}", "sliding mu above peak mu", code="sliding-mu-above-peak-mu")
    for sid, s in (surf.get("library") or {}).items():
        if sid.startswith(("x_", "_")) or not isinstance(s, dict):
            continue
        for cls, ov in (s.get("by_tyre_class") or {}).items():
            mu = ov.get("mu") if isinstance(ov, dict) else None
            if not mu:
                continue
            p = f"surfaces.library.{sid}.by_tyre_class.{cls}.mu"
            if cls not in ref:
                rep.error(p, f"absolute mu needs surfaces.reference_mu.{cls}", code="absolute-mu-needs-surfaces-reference")
            if mu.get("sliding", 0) > mu["peak"]:
                rep.warn(p, "sliding mu above peak mu", code="sliding-mu-above-peak-mu")
            if {"LMUX", "LMUY"} & set((ov.get("mf_scaling") or {})):
                rep.note(p, "mu replaces LMUX and LMUY of the same entry", code="mu-replaces-lmux-and-lmuy")
        rough = (s.get("roughness") or {}).get("sinusoid")
        if rough and rough["amplitude"] > 0.5:
            rep.warn(f"surfaces.library.{sid}.roughness.sinusoid.amplitude", f"{rough['amplitude']} m: amplitudes are in metres", code="m-amplitudes-are-in-metres")
        eff = (s.get("deformable") or {}).get("effective") or {}
        if "base_offset" in eff and eff.get("sinkage", 0) > eff["base_offset"]:
            rep.warn(f"surfaces.library.{sid}.deformable.effective", "sinkage deeper than base_offset, where the hard ground is", code="sinkage-deeper-than-base-offset")


def check_rbr_lessons(ctx):
    """Invisible edges, bendable props, sections, weather options, reflections, pace-note hints."""
    rep, doc = ctx.rep, ctx.doc
    for i, e in enumerate(doc.get("edges") or []):
        p = f"edges[{i}]"
        if e["kind"] == "invisible":
            if "behaviour" not in e:
                rep.error(p, "an invisible edge needs a behaviour (drag, sensor or respawn)", code="an-invisible-edge-needs-a")
            elif e["behaviour"] == "drag" and "drag_coefficient" not in e:
                rep.warn(p, "drag behaviour without drag_coefficient: engines will guess", code="drag-behaviour-without-drag-coefficient")
        elif "behaviour" in e or "drag_coefficient" in e:
            rep.note(p, "behaviour and drag_coefficient only apply to invisible edges", code="behaviour-and-drag-coefficient-only")
        if e.get("tearable") and e.get("style") not in ("tape", "fence", "debris_fence", "other"):
            rep.note(f"{p}.tearable", f"a tearable {e.get('style', e['kind'])}?", code="a-tearable")
    for pid, pr in ((doc.get("scenery") or {}).get("prototypes") or {}).items():
        ph = pr.get("physics") if isinstance(pr, dict) else None
        if ph and ph["mode"] == "bendable" and "stiffness" not in ph:
            rep.warn(f"scenery.prototypes.{pid}.physics", "bendable without stiffness: engines will guess", code="bendable-without-stiffness-engines-will")
    secs = (doc.get("race") or {}).get("sections", [])
    _dups(rep, "race.sections", secs, "section")
    prev_end = None
    for i, sc in enumerate(secs):
        p = f"race.sections[{i}]"
        ok = check_s(ctx, f"{p}.s_start", sc["s_start"]) & check_s(ctx, f"{p}.s_end", sc["s_end"])
        if ok and sc["s_end"] <= sc["s_start"] and not ctx.lapped():
            rep.error(p, "s_end must be after s_start", code="s-end-must-be-after")
        if prev_end is not None and sc["s_start"] < prev_end - TOL and not ctx.lapped():
            rep.warn(p, "overlaps the previous section", code="overlaps-the-previous-section")
        prev_end = sc["s_end"]
        if "surface" in sc:
            ctx.used_surfaces.add(sc["surface"])
            if sc["surface"] not in ctx.surface_ids:
                rep.error(f"{p}.surface", f"unknown surface '{sc['surface']}'", code="unknown-surface")
    variants = {v["id"] for v in doc.get("variants", [])}
    for i, wo in enumerate((doc.get("environment") or {}).get("weather_options", [])):
        p = f"environment.weather_options[{i}]"
        if "variant" in wo and wo["variant"] not in variants:
            rep.error(f"{p}.variant", f"unknown variant '{wo['variant']}'", code="unknown-variant")
        if "weather" in wo:
            check_weather(rep, f"{p}.weather", wo["weather"])
        if "variant" not in wo and "weather" not in wo:
            rep.warn(p, "neither a variant nor a weather: the option says nothing", code="neither-a-variant-nor-a")
    refl = (doc.get("audio") or {}).get("reflections", [])
    for j, row in enumerate(refl):
        if j and row[0] <= refl[j - 1][0]:
            rep.error(f"audio.reflections[{j}]", "s must increase", code="s-must-increase")
        if row[1] < 0 or row[2] < 0:
            rep.error(f"audio.reflections[{j}]", "distances must not be negative", code="distances-must-not-be-negative")
        check_s(ctx, f"audio.reflections[{j}]", row[0])
    notes = ((doc.get("race") or {}).get("pacenotes") or {}).get("notes", [])
    for i, (n, nxt) in enumerate(zip(notes, notes[1:] + [None])):
        p = f"race.pacenotes.notes[{i}]"
        if abs(n.get("call_adjust", 0)) > 5:
            rep.warn(f"{p}.call_adjust", f"{n['call_adjust']} s: call_adjust is in seconds", code="s-call-adjust-is-in")
        if "distance_to_next" in n and nxt is not None:
            gap = nxt["s"] - n["s"]
            if abs(n["distance_to_next"] - gap) > max(15.0, 0.25 * gap):
                rep.warn(f"{p}.distance_to_next", f"{n['distance_to_next']} m, but the next note is {gap:.0f} m away", code="m-but-the-next-note")


def _coverage(rep, ctx, p, items, what):
    """Ranges in order along s; gaps and overlaps reported (lap distance on closed lines)."""
    prev = None
    for i, it in enumerate(items):
        ok = check_s(ctx, f"{p}[{i}].s_start", it["s_start"]) & check_s(ctx, f"{p}[{i}].s_end", it["s_end"])
        if ok and not ctx.lapped() and it["s_end"] <= it["s_start"]:
            rep.error(f"{p}[{i}]", "s_end must be after s_start", code="s-end-must-be-after")
        if prev is not None and ok and abs(lap_d(ctx, it["s_start"], prev)) > TOL and lap_d(ctx, it["s_start"], prev) < (ctx.length or 0) - TOL:
            rep.warn(f"{p}[{i}].s_start", f"{what} do not join: the previous one ends at {prev:.1f}", code="do-not-join-the-previous")
        prev = it["s_end"]


def check_marshals(ctx):
    """Marshal sectors, posts, vehicles, restricted zones and reset rules (spec §10.1)."""
    rep, doc = ctx.rep, ctx.doc
    m = doc.get("marshals")
    sig = []
    _walk_signals({k: v for k, v in doc.items() if k not in ("layouts", "variants")}, "", sig)
    if any(n["signal"] == "sector_flag" for _p, _k, n in sig) and not (m or {}).get("sectors"):
        rep.warn("marshals.sectors", "sector_flag is used, but no marshal sectors are defined", code="sector-flag-is-used-but")
    if not m:
        return
    sectors = m.get("sectors", [])
    _dups(rep, "marshals.sectors", sectors, "sector")
    _coverage(rep, ctx, "marshals.sectors", sectors, "sectors")
    by_id = {x["id"]: x for x in sectors}
    posts = m.get("posts", [])
    _dups(rep, "marshals.posts", posts, "post")
    for i, po in enumerate(posts):
        p = f"marshals.posts[{i}]"
        if "s" not in po and "position" not in po:
            rep.warn(p, "neither s nor position: the post has no place", code="neither-s-nor-position-the")
        if "s" in po:
            check_s(ctx, f"{p}.s", po["s"])
        sec = po.get("sector")
        if sec is not None:
            if sec not in by_id:
                rep.error(f"{p}.sector", f"unknown sector '{sec}'", code="unknown-sector")
            elif "s" in po:
                a, b = by_id[sec]["s_start"], by_id[sec]["s_end"]
                inside = a <= po["s"] <= b if a <= b else (po["s"] >= a or po["s"] <= b)
                if not inside:
                    rep.warn(f"{p}.s", f"s = {po['s']} is outside sector '{sec}' ({a}..{b})", code="s-is-outside-sector")
        if po["kind"] == "radio_point" and po.get("signals"):
            rep.note(f"{p}.signals", "a radio point does not usually show flags", code="a-radio-point-does-not")
    post_ids = {po["id"] for po in posts}
    for i, v in enumerate(m.get("vehicles", [])):
        p = f"marshals.vehicles[{i}]"
        if "base" in v and v["base"] not in post_ids:
            rep.error(f"{p}.base", f"unknown post '{v['base']}'", code="unknown-post")
        if "pose" in v:
            pose_s(ctx, f"{p}.pose", v["pose"])
        if "pose" not in v and "base" not in v:
            rep.warn(p, "neither pose nor base: the vehicle has no place", code="neither-pose-nor-base-the")
    _dups(rep, "marshals.vehicles", m.get("vehicles", []), "vehicle")
    _dups(rep, "marshals.restricted_zones", m.get("restricted_zones", []), "zone")
    for i, z in enumerate(m.get("restricted_zones", [])):
        p = f"marshals.restricted_zones[{i}]"
        if "band" in z["shape"]:
            check_band(ctx, f"{p}.shape.band", {**z["shape"]["band"], "surface": None})
        if z["rule"] in ("penalty", "speed_limit") and "value" not in z:
            rep.error(p, f"rule '{z['rule']}' needs a value", code="rule-needs-a-value")
        if z["rule"] == "speed_limit" and z.get("value", 0) > 25:
            rep.warn(f"{p}.value", f"{z['value']} m/s: speed limits are in m/s (km/h given?)", code="m-s-speed-limits-are")
    rs = m.get("reset") or {}
    for i, pt in enumerate(rs.get("points", [])):
        check_s(ctx, f"marshals.reset.points[{i}].s", pt["s"])
    if rs.get("mode") == "points_only" and not rs.get("points"):
        rep.error("marshals.reset", "mode 'points_only' without points", code="mode-points-only-without-points")


def check_dynamic(ctx):
    """Parameters of the reference evolution laws (spec §6.10)."""
    rep, doc = ctx.rep, ctx.doc
    dyn = doc.get("dynamic")
    if not dyn:
        return
    states = {s["id"] for s in (doc.get("surfaces") or {}).get("line_states", [])}
    for i, ls in enumerate(dyn.get("line_states", [])):
        if ls["line_state"] not in states:
            rep.error(f"dynamic.line_states[{i}].line_state", f"unknown line state '{ls['line_state']}'", code="unknown-line-state")
    lines = {l["id"] for l in (doc.get("race") or {}).get("racing_lines", [])}
    lib = (doc.get("surfaces") or {}).get("library") or {}
    for i, r in enumerate(dyn.get("ruts", [])):
        p = f"dynamic.ruts[{i}]"
        if r["line"] not in lines:
            rep.error(f"{p}.line", f"unknown racing line '{r['line']}'", code="unknown-racing-line")
        for j, sid in enumerate(r["surfaces"]):
            if sid not in ctx.surface_ids:
                rep.error(f"{p}.surfaces[{j}]", f"unknown surface '{sid}'", code="unknown-surface")
            elif lib[sid].get("class") not in LOOSE_CLASSES:
                rep.warn(f"{p}.surfaces[{j}]", f"ruts on a '{lib[sid].get('class')}' surface", code="ruts-on-a-surface")
        if r["max_depth"] > 0.5:
            rep.warn(f"{p}.max_depth", f"{r['max_depth']} m: depths are in metres", code="m-depths-are-in-metres")
        if r["depth_per_pass"] > r["max_depth"]:
            rep.error(p, "depth_per_pass cannot exceed max_depth", code="depth-per-pass-cannot-exceed")
    tt = dyn.get("track_temperature") or {}
    if tt.get("shade"):
        _extent_ok(rep, "dynamic.track_temperature.shade.extent", tt["shade"]["extent"])
        if not ctx.file(tt["shade"]["uri"]).is_file():
            rep.warn("dynamic.track_temperature.shade.uri", f"file not found: {tt['shade']['uri']}", code="file-not-found")
    if tt and not 60 <= tt["tau"] <= 86400:
        rep.warn("dynamic.track_temperature.tau", f"{tt['tau']} s: track temperature changes over minutes to hours", code="s-track-temperature-changes-over")
    if tt.get("sun_gain", 0) > 40:
        rep.warn("dynamic.track_temperature.sun_gain", f"{tt['sun_gain']} K above air temperature is implausible", code="k-above-air-temperature-is")


def check_worlds(ctx):
    """Chunks with local origins, tiles and several terrains (spec §7.6)."""
    rep = ctx.rep
    geo = ctx.doc.get("geometry") or {}
    terrains = geo.get("terrains", [])
    for i, ter in enumerate(terrains):
        if "id" not in ter:
            rep.error(f"geometry.terrains[{i}]", "terrains in an array need an id", code="terrains-in-an-array-need")
        check_one_terrain(ctx, ter, f"geometry.terrains[{i}]")
    _dups(rep, "geometry.terrains", terrains, "terrain")
    ter_ids = {t["id"] for t in terrains if "id" in t}
    chunks = geo.get("chunks", [])
    tiles = (geo.get("tiles") or {}).get("items", [])
    _dups(rep, "geometry.chunks", chunks, "chunk")
    owners = {c["id"] for c in chunks}
    if chunks:
        _coverage(rep, ctx, "geometry.chunks", sorted(chunks, key=lambda c: c["s_start"]), "chunks")
    for i, c in enumerate(chunks):
        p = f"geometry.chunks[{i}]"
        for j, mid in enumerate(c.get("meshes", [])):
            if mid not in ctx.meshes:
                rep.error(f"{p}.meshes[{j}]", f"unknown mesh '{mid}'", code="unknown-mesh")
            elif ctx.meshes[mid].get("chunk") != c["id"]:
                rep.warn(f"{p}.meshes[{j}]", f"mesh '{mid}' does not say chunk '{c['id']}', so it is not placed at this origin", code="mesh-does-not-say-chunk")
        if "terrain" in c and c["terrain"] not in ter_ids:
            rep.error(f"{p}.terrain", f"unknown terrain '{c['terrain']}'", code="unknown-terrain")
    seen = set()
    for i, tl in enumerate(tiles):
        p = f"geometry.tiles.items[{i}]"
        key = tuple(tl["index"])
        if key in seen:
            rep.error(f"{p}.index", f"tile {list(key)} appears twice", code="tile-appears-twice")
        seen.add(key)
        owners.add(f"tile_{key[0]}_{key[1]}")
        for j, mid in enumerate(tl.get("meshes", [])):
            if mid not in ctx.meshes:
                rep.error(f"{p}.meshes[{j}]", f"unknown mesh '{mid}'", code="unknown-mesh")
        if "terrain" in tl and tl["terrain"] not in ter_ids:
            rep.error(f"{p}.terrain", f"unknown terrain '{tl['terrain']}'", code="unknown-terrain")
    for i, m in enumerate(geo.get("meshes", [])):
        if "chunk" in m and m["chunk"] not in owners:
            rep.error(f"geometry.meshes[{i}].chunk", f"unknown chunk '{m['chunk']}' (tiles are named tile_<i>_<j>)", code="unknown-chunk-tiles-are-named")


def check_presentation(ctx):
    """Probes, screens, crowds and climate (spec §8.8, §11)."""
    rep, doc = ctx.rep, ctx.doc
    env = doc.get("environment") or {}
    _dups(rep, "environment.probes", env.get("probes", []), "probe")
    for i, s in enumerate(doc.get("screens", [])):
        p = f"screens[{i}]"
        tg = s["target"]
        _mesh_has(ctx, rep, f"{p}.target", tg["mesh_ref"], tg.get("material"), [tg["prim"]] if "prim" in tg else ())
        if s["content"] in ("image", "video") and "uri" not in s:
            rep.error(p, f"content '{s['content']}' needs a uri", code="content-needs-a-uri")
        if "uri" in s and not ctx.file(s["uri"]).is_file():
            rep.warn(f"{p}.uri", f"file not found: {s['uri']}", code="file-not-found")
    _dups(rep, "screens", doc.get("screens", []), "screen")
    crowds = (doc.get("scenery") or {}).get("crowds", [])
    _dups(rep, "scenery.crowds", crowds, "crowd")
    for i, c in enumerate(crowds):
        p = f"scenery.crowds[{i}]"
        if "prototype" in c and c["prototype"] not in ctx.prototype_ids:
            rep.error(f"{p}.prototype", f"unknown prototype '{c['prototype']}'", code="unknown-prototype")
        if c["density"] > 6:
            rep.warn(f"{p}.density", f"{c['density']} people per m²: more than a packed crowd", code="people-per-m-more-than")
        if "band" in c["area"]:
            check_band(ctx, f"{p}.area.band", {**c["area"]["band"], "surface": None})
        if c.get("behaviour") == "flee" and "flee_distance" not in c:
            rep.warn(p, "flee without flee_distance: engines will guess", code="flee-without-flee-distance-engines")
    months = [m["month"] for m in (env.get("climate") or {}).get("monthly", [])]
    for dup in sorted({x for x in months if months.count(x) > 1}):
        rep.error("environment.climate.monthly", f"month {dup} appears twice", code="month-appears-twice")
    for i, m in enumerate((env.get("climate") or {}).get("monthly", [])):
        if "t_min" in m and "t_max" in m and m["t_min"] > m["t_max"]:
            rep.error(f"environment.climate.monthly[{i}]", "t_min above t_max", code="t-min-above-t-max")
        if m.get("rain_days", 0) > 31:
            rep.error(f"environment.climate.monthly[{i}].rain_days", "more rain days than days in a month", code="more-rain-days-than-days")


V03_KEYS = ("marshals", "dynamic", "screens")


def check_position_refs(ctx):
    """position_ref (spec 3.8): the reference exists and holds what its frame needs."""
    rep, doc = ctx.rep, ctx.doc
    items = [(f"cameras.sets[{i}].cameras[{j}]", c) for i, cs in enumerate((doc.get("cameras") or {}).get("sets", []))
             for j, c in enumerate(cs.get("cameras", []))]
    items += [(f"audio.emitters[{i}]", e) for i, e in enumerate((doc.get("audio") or {}).get("emitters", []))]
    for p, item in items:
        ref = item.get("position_ref")
        if ref is None:
            continue
        if "position" in item:
            rep.warn(p, "both position and position_ref: give one", code="both-position-and-position-ref")
        where = ref["reference"]
        kind, _, ident = where.partition(":")
        if where == "world":
            if "x" not in ref or "y" not in ref:
                rep.error(f"{p}.position_ref", "world needs x and y", code="world-needs-x-and-y")
            continue
        if "s" not in ref:
            rep.error(f"{p}.position_ref", f"{kind} needs s", code="needs-s")
            continue
        if kind == "road":
            if ident != "reference" and not any(r.get("id") == ident for r in doc.get("roads", [])):
                rep.error(f"{p}.position_ref", f"unknown road '{ident}'", code="unknown-road")
                continue
            if ident == "reference" and not ctx.line:
                rep.error(f"{p}.position_ref", "no reference line", code="no-reference-line")
                continue
        elif not any(r.get("id") == ident for r in doc.get("routes", [])):
            rep.error(f"{p}.position_ref", f"unknown route '{ident}'", code="unknown-route")
            continue
        if core.resolve_position(doc, ref) is None:
            rep.error(f"{p}.position_ref", f"{where} does not resolve to a point", code="does-not-resolve-to-a")


def check_conformance(ctx):
    """_metadata.conformance: the file holds what each declared profile needs (spec 3.7)."""
    rep, doc = ctx.rep, ctx.doc
    declared = (doc.get("_metadata") or {}).get("conformance")
    if not declared:
        return
    tm = doc.get("timing") or {}
    race = doc.get("race") or {}
    lib = (doc.get("surfaces") or {}).get("library") or {}
    lib = {k: v for k, v in lib.items() if not k.startswith(("x_", "_"))}
    met = []

    def need(profile, ok, what):
        if not ok:
            rep.error("_metadata.conformance", f"'{profile}' needs {what}", code="needs")
        return ok
    for profile in declared:
        ok = True
        if profile == "core":
            ok = need(profile, ctx.line is not None, "reference.centerline")
        elif profile == "race":
            ok = need(profile, ctx.line is not None, "reference.centerline")
            ok &= need(profile, "start_finish" in tm or ("start" in tm and "finish" in tm), "timing.start_finish (or start and finish)")
            ok &= need(profile, bool(race.get("grid")), "race.grid")
            ok &= need(profile, ctx.lapped(), "a closed reference line or a lapped track type")
        elif profile == "rally":
            ok = need(profile, "start" in tm and "finish" in tm, "timing.start and timing.finish")
            ok &= need(profile, ctx.line is not None or bool(doc.get("routes")), "a reference line or routes")
        elif profile == "physics":
            ok = need(profile, bool(lib), "surfaces.library")
            ok &= need(profile, "default" in (doc.get("surfaces") or {}), "surfaces.default")
            for sid, sv in lib.items():
                if "mf_scaling" not in sv and "by_tyre_class" not in sv:
                    rep.warn(f"surfaces.library.{sid}", "physics profile: no mf_scaling or by_tyre_class (grip is the STJ-REF value)", code="physics-profile-no-mf-scaling")
        if ok:
            met.append(profile)
    if met:
        rep.note("_metadata.conformance", "meets: " + ", ".join(met), code="meets")


def check_surface_quality(ctx):
    surf = (ctx.doc.get("surfaces") or {}).get("library") or {}
    for sid, sv in surf.items():
        if sid.startswith(("x_", "_")) or not isinstance(sv, dict):
            continue
        q = sv.get("quality") or {}
        if q.get("basis") == "measured" and any(k.startswith("_est") for k in sv):
            ctx.rep.warn(f"surfaces.library.{sid}.quality", "measured, but the surface has an _est annotation", code="measured-but-the-surface-has")
        if q.get("basis") == "default" and q.get("confidence", 0) > 0.5:
            ctx.rep.warn(f"surfaces.library.{sid}.quality", "a default value with confidence above 0.5", code="a-default-value-with-confidence")


def check_version(ctx):
    """Keys newer than the declared version."""
    doc = ctx.doc
    ver = (doc.get("_metadata") or {}).get("version")
    if ver in ("0.1", "0.2", "0.3"):
        # an older reader would load every mesh and every set: the failure is physical, so this is an error
        new = [f"geometry.meshes[{i}].layout_only" for i, m in enumerate((doc.get("geometry") or {}).get("meshes", []))
               if m.get("layout_only")]
        new += [f"scenery.instances[{i}].with_mesh" for i, e in enumerate((doc.get("scenery") or {}).get("instances", []))
                if "with_mesh" in e]
        if new:
            ctx.rep.error("_metadata.version", f"declares {ver} but uses {', '.join(new[:4])}, which needs 0.4 (a reader of "
                          "an earlier version would load every mesh: spec 3.5)", code="declares-but-uses-which-needs")
    if ver not in ("0.1", "0.2"):
        return
    geo = doc.get("geometry") or {}
    found = [k for k in V03_KEYS if k in doc]
    found += [f"geometry.{k}" for k in ("chunks", "tiles", "terrains") if k in geo]
    found += [f"environment.{k}" for k in ("probes", "climate") if k in (doc.get("environment") or {})]
    found += ["scenery.crowds"] * ("crowds" in (doc.get("scenery") or {}))
    terrains = ([geo["terrain"]] if geo.get("terrain") else []) + list(geo.get("terrains", []))
    found += ["geometry.terrain.macro"] * any("macro" in t for t in terrains)
    found += ["scan sources"] * bool((((doc.get("_metadata") or {}).get("provenance") or {}).get("scan") or {}).get("sources"))
    found += ["heightmap nodata"] * any("nodata" in (t.get("heightmap") or {}) for t in terrains)
    found += ["ground macro encoding 'colour'"] * any(
        m.get("encoding") == "colour" for gm in (doc.get("ground") or {}).get("materials", [])
        for m in gm.get("macro", []))
    if found:
        ctx.rep.warn("_metadata.version", f"declares {ver} but uses v0.3 features: {', '.join(found[:4])}", code="declares-but-uses-v-features-2")


def _usd_stage(ctx, mid):
    """Cached USD stage of a mesh entry (only for meshes whose file was read)."""
    cache = ctx.__dict__.setdefault("_usd_stages", {})
    if mid not in cache:
        cache[mid] = core.usd_stage(ctx.file(ctx.meshes[mid]["uri"]))
    return cache[mid]


def check_usd_palette(ctx, p, mid, material, weights, n_palette, texcoords=()):
    """Weights and UV sets of a USD material for ground materials and surface maps (spec §7.2)."""
    rep = ctx.rep
    stage = _usd_stage(ctx, mid)
    hits = core.usd_material_meshes(stage, material)
    if not hits:
        rep.error(f"{p}.material", f"no mesh uses material '{material}' in {ctx.meshes[mid]['uri']}", code="no-mesh-uses-material-in")
        return
    enc = weights["encoding"]
    for mesh, faces in hits:
        uv = core.usd_texcoord_names(mesh)
        for tc in texcoords:
            if tc not in uv:
                rep.error(p, f"UV primvar '{tc}' missing on {mesh.GetPath()}", code="uv-primvar-missing-on")
        if enc != "vertex_top3":
            continue
        raw_ids = weights.get("indices", "_STJ_SURF_LAYERS")
        w_name = core.usd_attr_name(weights.get("weights", "_STJ_SURF_WEIGHTS"))
        if isinstance(raw_ids, list):
            # three uniform int primvars: the form Blender can write and read (it has no int3 attribute)
            parts = [core.usd_primvar(mesh, core.usd_attr_name(n)) for n in raw_ids]
            for n, part in zip(raw_ids, parts):
                if part is None:
                    rep.error(p, f"primvar '{core.usd_attr_name(n)}' missing on {mesh.GetPath()}", code="primvar-missing-on")
            ids = None if None in parts else (parts[0][0], [tuple(v[0] for v in vs) for vs in zip(*(q[1] for q in parts))])
            ids_name = ", ".join(core.usd_attr_name(n) for n in raw_ids)
        else:
            ids_name = core.usd_attr_name(raw_ids)
            ids = core.usd_primvar(mesh, ids_name)
            if ids is None:
                rep.error(p, f"primvar '{ids_name}' missing on {mesh.GetPath()}", code="primvar-missing-on")
        ws = core.usd_primvar(mesh, w_name)
        if ws is None:
            rep.error(p, f"primvar '{w_name}' missing on {mesh.GetPath()}", code="primvar-missing-on")
        if ids is None or ws is None:
            continue
        interp, vals = ids
        if interp != "uniform":
            rep.error(p, f"'{ids_name}' must be uniform (one value per face), not {interp}", code="must-be-uniform-one-value")
        sel = vals if faces is None else [vals[f] for f in faces if f < len(vals)]
        bad = [v for v in sel if len(v) != 3 or any(x < 0 or x >= n_palette for x in v)]
        if bad:
            rep.error(f"{p}.weights.indices", f"{len(bad)} faces with indices outside the palette (0..{n_palette - 1}), e.g. {bad[0]}", code="faces-with-indices-outside-the")
        badw = [w for w in ws[1] if len(w) != 2 or w[0] < -1e-4 or w[1] < -1e-4 or w[0] + w[1] > 1 + 1e-3]
        if badw:
            rep.error(f"{p}.weights.weights", f"{len(badw)} values with wa, wb outside 0..1 or wa + wb > 1", code="values-with-wa-wb-outside")


def check_usd(ctx, path):
    """USD-specific rules: animations by time range, variant sets, payloads, authoring source (spec §7.7, §7.8)."""
    rep, doc = ctx.rep, ctx.doc
    usd_meshes = [mid for mid in ctx.meshes if mid in ctx.mesh_names]
    sets = {}
    for mid in usd_meshes:
        for k, v in core.usd_variant_sets(ctx.file(ctx.meshes[mid]["uri"])).items():
            sets.setdefault(k, set()).update(v)
    for i, v in enumerate(doc.get("variants", [])):
        for vset, name in (v.get("usd_variants") or {}).items():
            if not usd_meshes:
                rep.note(f"variants[{i}].usd_variants", "no USD mesh was read, so the variant sets are not checked", code="no-usd-mesh-was-read")
            elif vset not in sets:
                rep.error(f"variants[{i}].usd_variants.{vset}", f"no variant set '{vset}' in the USD meshes", code="no-variant-set-in-the")
            elif name not in sets[vset]:
                rep.error(f"variants[{i}].usd_variants.{vset}", f"variant '{name}' not in set '{vset}' ({', '.join(sorted(sets[vset]))})", code="variant-not-in-set")
    for i, c in enumerate((doc.get("geometry") or {}).get("chunks", [])):
        if "payload" in c:
            if not core.is_usd(c["payload"]):
                rep.error(f"geometry.chunks[{i}].payload", "a payload is a USD file", code="a-payload-is-a-usd")
            elif not ctx.file(c["payload"]).is_file():
                rep.warn(f"geometry.chunks[{i}].payload", f"file not found: {c['payload']}", code="file-not-found")
    # D2: the STJ JSON is normative; USD-native physics that disagrees is reported
    for pid, pr in ((doc.get("scenery") or {}).get("prototypes") or {}).items():
        m, ph = (pr.get("mesh"), pr.get("physics")) if isinstance(pr, dict) else (None, None)
        if not (m and ph and "mass" in ph and m.get("prim", "").startswith("/") and m["mesh_ref"] in usd_meshes):
            continue
        from pxr import UsdPhysics
        prim = _usd_stage(ctx, m["mesh_ref"]).GetPrimAtPath(m["prim"])
        if prim and prim.HasAPI(UsdPhysics.MassAPI):
            usd_mass = UsdPhysics.MassAPI(prim).GetMassAttr().Get()
            if usd_mass and abs(usd_mass - ph["mass"]) > 1e-6:
                rep.warn(f"scenery.prototypes.{pid}.physics.mass", f"{ph['mass']} kg, but UsdPhysics on {m['prim']} says {usd_mass} kg; "
                                                                   "the STJ JSON is normative (spec §7.2)", code="kg-but-usdphysics-on-says")
    src = (doc.get("_metadata") or {}).get("authoring_source")
    if src and not ctx.file(src["uri"]).is_file():
        rep.note("_metadata.authoring_source", f"{src['uri']} is not shipped with this package", code="is-not-shipped-with-this")


def check_metadata(ctx):
    rep = ctx.rep
    md = ctx.doc.get("_metadata") or {}
    lic = md.get("licence") or {}
    if lic.get("redistributable") is False:
        rep.note("_metadata.licence.redistributable", "false: keep this file to yourself; do not publish or upload it", code="false-keep-this-file-to")
    if not lic:
        rep.note("_metadata.licence", "no licence stated", code="no-licence-stated")
    prov = md.get("provenance") or {}
    if prov.get("type") == "converted" and not prov.get("converted_from"):
        rep.warn("_metadata.provenance", "type 'converted' without converted_from", code="type-converted-without-converted-from")
    summary = core.licence_summary(ctx.doc)
    if summary["not_redistributable"] and lic.get("redistributable") is True:
        rep.warn("_metadata.licence.redistributable",
                 f"true, but source {', '.join(repr(i) for i in summary['not_redistributable'])} is not redistributable", code="true-but-source-is-not")
    elif summary["not_redistributable"] and "redistributable" not in lic:
        rep.note("_metadata.licence.redistributable",
                 f"not stated, and source {', '.join(repr(i) for i in summary['not_redistributable'])} is not redistributable: it should be false", code="not-stated-and-source-is")
    if summary["share_alike"] and lic.get("redistributable") is not False:
        rep.note("_metadata.licence", f"source {', '.join(repr(i) for i in summary['share_alike'])} is share-alike: "
                                      "the track data made from it must carry the same terms", code="source-is-share-alike-the")
    if summary["non_commercial"]:
        rep.note("_metadata.licence", f"source {', '.join(repr(i) for i in summary['non_commercial'])} forbids commercial use: "
                                      "the same holds for what is made from it", code="source-forbids-commercial-use-the")
    for sid in summary["missing_attribution"]:
        rep.warn("_metadata.provenance", f"source '{sid}' has a licence that asks for attribution, and no licence.attribution", code="source-has-a-licence-that")


def _derived_blocks(doc):
    """(path, derived block, owner) for every product that says which scan it came from (spec §5.2)."""
    geo = doc.get("geometry") or {}
    terrains = ([("geometry.terrain", geo["terrain"])] if geo.get("terrain") else []) + \
        [(f"geometry.terrains[{i}]", t) for i, t in enumerate(geo.get("terrains", []))]
    for tp, ter in terrains:
        hm = ter.get("heightmap") or {}
        if "derived" in hm:
            yield f"{tp}.heightmap.derived", hm["derived"], hm
    for kind in ("crg", "meshes"):
        for i, item in enumerate(geo.get(kind, [])):
            if "derived" in item:
                yield f"geometry.{kind}[{i}].derived", item["derived"], item
    lines = [("reference.centerline", (doc.get("reference") or {}).get("centerline"))] + \
        [(f"roads[{i}].centerline", r.get("centerline")) for i, r in enumerate(doc.get("roads", []))]
    for lp, cl in lines:
        if not isinstance(cl, dict):
            continue
        if "derived" in cl:
            yield f"{lp}.derived", cl["derived"], cl
        xs = cl.get("cross_section")
        if isinstance(xs, dict) and "derived" in xs:
            yield f"{lp}.cross_section.derived", xs["derived"], xs
    sc = doc.get("scenery") or {}
    for kind in ("instances", "scatter"):
        for i, item in enumerate(sc.get(kind, [])):
            if "derived" in item:
                yield f"scenery.{kind}[{i}].derived", item["derived"], item


def check_scan(ctx):
    """Scan sources and the products derived from them (spec §5.2)."""
    rep, doc = ctx.rep, ctx.doc
    scan = ((doc.get("_metadata") or {}).get("provenance") or {}).get("scan") or {}
    sources = scan.get("sources", [])
    others = ((doc.get("_metadata") or {}).get("provenance") or {}).get("sources", [])
    _dups(rep, "_metadata.provenance.scan.sources", sources, "scan source")
    _dups(rep, "_metadata.provenance.sources", others, "data source")
    by_id = {src["id"]: src for src in sources}
    for i, src in enumerate(others):
        p = f"_metadata.provenance.sources[{i}]"
        if src["id"] in by_id:
            rep.error(f"{p}.id", f"'{src['id']}' is also a scan source: ids are shared", code="is-also-a-scan-source")
        by_id.setdefault(src["id"], src)
        if "reference" not in src:
            rep.note(p, "no reference: nothing says where this data came from", code="no-reference-nothing-says-where")
    for i, src in enumerate(sources):
        p = f"_metadata.provenance.scan.sources[{i}]"
        if "uri" in src and not ctx.file(src["uri"]).is_file():
            rep.warn(f"{p}.uri", f"file not found: {src['uri']}", code="file-not-found")
        if "uri" not in src and "reference" not in src:
            rep.note(p, "neither a uri nor a reference: nothing says where this survey came from", code="neither-a-uri-nor-a")
    for path, d, owner in _derived_blocks(doc):
        ids = ([d["source"]] if "source" in d else []) + list(d.get("sources") or [])
        if "source" in d and d["source"] in (d.get("sources") or []):
            rep.warn(f"{path}.sources", f"'{d['source']}' is given as source and again in sources", code="is-given-as-source-and")
        for key, sid in [("source" if i == 0 and "source" in d else "sources", x) for i, x in enumerate(ids)] + \
                ([("void_source", d["void_source"])] if "void_source" in d else []):
            if sid not in by_id:
                rep.error(f"{path}.{key}", f"unknown source '{sid}'", code="unknown-source")
        if d.get("void_fill") == "from_other_source" and "void_source" not in d:
            rep.note(path, "void_fill is from_other_source, but void_source does not say which", code="void-fill-is-from-other")
        elif "void_source" in d and d.get("void_fill") != "from_other_source":
            rep.note(f"{path}.void_source", "given, but void_fill is not from_other_source", code="given-but-void-fill-is")
        is_line = path.endswith("centerline.derived") or path.endswith("cross_section.derived")
        for sid in ids + ([d["void_source"]] if "void_source" in d else []):
            src = by_id.get(sid)
            if src is None:
                continue
            if "crs" not in src:
                rep.warn(path, f"source '{src['id']}' has no crs: the reprojection into this track cannot be checked", code="source-has-no-crs-the")
            if src.get("classified") is False and d.get("classes"):
                rep.warn(f"{path}.classes", f"classes given, but source '{src['id']}' is not classified", code="classes-given-but-source-is")
            if (src.get("licence") or {}).get("redistributable") is False:
                rep.note(path, f"source '{src['id']}' is not redistributable: check this product may be published", code="source-is-not-redistributable-check")
        main = by_id.get(ids[0]) if ids else None
        density = (main or {}).get("point_density")
        cell = d.get("cell_size")
        if cell is None and "size" in owner and "extent" in owner:     # a heightmap
            cell = (owner["extent"][2] - owner["extent"][0]) / (owner["size"][0] - 1)
        if density and cell and cell < 2.0 / math.sqrt(density) * 0.999:
            rep.note(path, f"cell size {cell:g} m is finer than about 2/sqrt(point density) = "
                           f"{2.0 / math.sqrt(density):.2f} m: detail below that is interpolated", code="cell-size-m-is-finer")
        if d["product"] in ("dtm", "dsm", "chm") and "cell_size" not in d and "size" not in owner and not is_line:
            rep.note(path, "no cell_size: the grid spacing of this product is not recorded", code="no-cell-size-the-grid")


def _range_ok(rep, p, a, b, length, closed, what="s_end", where="the line"):
    """One s range: on an open line s_end must be above s_start; on a closed line a range with s_end below
    s_start crosses s = 0 (spec §7.1, as for surface bands). Returns whether it can be used."""
    if abs(b - a) < 1e-9:
        rep.error(p, f"{what} equals s_start" + (" (a full lap is s_start 0 and s_end = the lap length)" if closed else ""), code="equals-s-start-a-full")
        return False
    if b < a and not closed:
        rep.error(p, f"{what} must be greater than s_start (only a closed line may cross s = 0)", code="must-be-greater-than-s")
        return False
    if length is not None and max(a, b) > length + TOL:
        rep.error(p, f"{what} = {max(a, b):.1f} m is beyond {where} ({length:.1f} m)", code="m-is-beyond-m")
        return False
    return True


def _sections_ok(rep, path, secs, length, closed=False):
    """Section ranges inside the line and not overlapping, wrapping through s = 0 on a closed line."""
    lap = length if closed else None
    for i, sec in enumerate(secs):
        sp = f"{path}[{i}]"
        if not _range_ok(rep, sp, sec["s_start"], sec["s_end"], length, closed):
            continue
        for j in range(i):
            o = secs[j]
            if o["s_start"] != o["s_end"] and core.s_overlap((o["s_start"], o["s_end"]), (sec["s_start"], sec["s_end"]), lap, TOL):
                rep.error(sp, "overlaps the previous section" if j == i - 1 else f"overlaps section {j}", code="overlaps-the-previous-section-overlaps")
                break


def check_cross_section_of(ctx, cl, p, line):
    """One centerline's cross_section and terrain rule (spec §7.1)."""
    rep, doc = ctx.rep, ctx.doc
    length = line.length if line is not None else None
    closed = bool(line is not None and line.closed)
    xs = cl.get("cross_section")
    if xs:
        templates = {k: v for k, v in (xs.get("templates") or {}).items() if not k.startswith(("x_", "_"))}
        for tid, tpl in templates.items():
            tp = f"{p}.cross_section.templates.{tid}"
            pts = tpl["points"]
            for j, (a, b) in enumerate(zip(pts, pts[1:])):
                if b["t"] <= a["t"]:
                    rep.error(f"{tp}.points[{j + 1}]", "t must increase", code="t-must-increase")
                elif abs(b["dz"] - a["dz"]) > 1.0:
                    rep.warn(f"{tp}.points[{j + 1}]", f"height jumps {abs(b['dz'] - a['dz']):.2f} m between neighbouring points: metres, not centimetres?", code="height-jumps-m-between-neighbouring")
            if "surface" in pts[0]:
                rep.warn(f"{tp}.points[0].surface", "no strip ends at the first point, so this surface is never used", code="no-strip-ends-at-the")
            for j, q in enumerate(pts):
                if "surface" in q:
                    ctx.used_surfaces.add(q["surface"])
                    if q["surface"] not in ctx.surface_ids:
                        rep.error(f"{tp}.points[{j}].surface", f"unknown surface '{q['surface']}'", code="unknown-surface")
        secs = xs.get("sections") or []
        _sections_ok(rep, f"{p}.cross_section.sections", secs, length, closed)
        for i, sec in enumerate(secs):
            sp = f"{p}.cross_section.sections[{i}]"
            if sec["template"] not in templates:
                rep.error(f"{sp}.template", f"unknown template '{sec['template']}'", code="unknown-template")
                continue
            blend = sec.get("blend", 0)
            if blend > 0:
                if i == 0:
                    rep.note(f"{sp}.blend", "the first section has nothing to blend from: ignored", code="the-first-section-has-nothing")
                elif secs[i - 1]["template"] in templates and \
                        len(templates[secs[i - 1]["template"]]["points"]) != len(templates[sec["template"]]["points"]):
                    rep.error(f"{sp}.blend", "the two templates have a different number of points, so they cannot be blended", code="the-two-templates-have-a")
                span = core.s_since(sec["s_end"], sec["s_start"], length if closed else None)
                if blend > span + TOL:
                    rep.warn(f"{sp}.blend", f"{blend:g} m is longer than the section ({span:g} m)", code="m-is-longer-than-the")
            hw = core.half_widths(doc, sec["s_start"]) if p == "reference.centerline" else None
            if hw:
                ts = [q["t"] for q in templates[sec["template"]]["points"]]
                if min(ts) > -hw[1] + 1e-6 or max(ts) < hw[0] - 1e-6:
                    rep.warn(sp, f"template '{sec['template']}' (t {min(ts):g} to {max(ts):g}) is narrower than the drivable width (-{hw[1]:g} to {hw[0]:g})", code="template-t-to-is-narrower")
        bank = xs.get("bank") or []
        for j, (a, b) in enumerate(zip(bank, bank[1:])):
            if b[0] <= a[0]:
                rep.error(f"{p}.cross_section.bank[{j + 1}]", "s must increase", code="s-must-increase")
        for j, row in enumerate(bank):
            if abs(row[1]) > 0.6:
                rep.warn(f"{p}.cross_section.bank[{j}]", f"{row[1]} rad is {math.degrees(row[1]):.0f} degrees: angles are in radians", code="rad-is-degrees-angles-are")
            if length is not None and row[0] > length + TOL:
                rep.error(f"{p}.cross_section.bank[{j}]", f"s = {row[0]:.1f} m is beyond the line ({length:.1f} m)", code="s-m-is-beyond-the")
        if "bank" in xs and not templates:
            rep.note(f"{p}.cross_section", "banking without templates: the road is flat across, tilted by the bank angle", code="banking-without-templates-the-road")
    rule = cl.get("terrain")
    if rule:
        _sections_ok(rep, f"{p}.terrain.sections", rule.get("sections") or [], length, closed)
        modes = {rule.get("mode", "free")} | {sec.get("mode", rule.get("mode", "free")) for sec in rule.get("sections", [])}
        geo = doc.get("geometry") or {}
        if modes & {"drape", "carve"} and not (geo.get("terrain") or geo.get("terrains")):
            rep.note(f"{p}.terrain", "drape or carve, but the track has no geometry.terrain: the rule has nothing to act on", code="drape-or-carve-but-the")
        if "carve" in modes and (rule.get("shoulder_blend", 0) == 0 and not any(
                sec.get("shoulder_blend") for sec in rule.get("sections", []))):
            rep.note(f"{p}.terrain", "carve with no shoulder_blend: the terrain steps up at the road edge", code="carve-with-no-shoulder-blend")


HEIGHT_STEP = 1.0               # m: roads that meet differ in height by more than this


def _road_end(lines, road, end):
    """(x, y, z) of the start or the end of a road, or None."""
    line = lines.get(road)
    if line is None:
        return None
    return line.frame(0.0 if end == "start" else line.length)[:3]


def check_joints(ctx, lines):
    """Junctions and continuations: the roads exist, meet where they say and agree in height (spec §7.1)."""
    rep, doc = ctx.rep, ctx.doc
    junctions = doc.get("junctions", [])
    _dups(rep, "junctions", junctions, "junction")
    for i, j in enumerate(junctions):
        p = f"junctions[{i}]"
        kind = j.get("kind", "at_grade")
        pts, seen, ranks = [], set(), {}
        through = j.get("through")
        for k, r in enumerate(j["roads"]):
            rp = f"{p}.roads[{k}]"
            if r["road"] in seen:
                rep.warn(rp, f"road '{r['road']}' appears twice in one junction", code="road-appears-twice-in-one")
            seen.add(r["road"])
            if "rank" in r:
                ranks[r["road"]] = r["rank"]
            if "join" in r and r["road"] == through:
                rep.note(f"{rp}.join", "the through road is not joined onto anything: join is ignored", code="the-through-road-is-not")
            if r.get("join", {}).get("mode") == "edge_snap" and "reach" not in r["join"]:
                rep.note(f"{rp}.join", "edge_snap without a reach: a tool decides how far the end may move", code="edge-snap-without-a-reach")
            if r["road"] not in lines:
                rep.error(f"{rp}.road", f"unknown road '{r['road']}'", code="unknown-road")
                continue
            line = lines[r["road"]]
            if line is None:
                rep.error(f"{rp}.road", f"road '{r['road']}' has no usable centerline", code="road-has-no-usable-centerline")
                continue
            if r["s"] > line.length + TOL:
                rep.error(f"{rp}.s", f"s = {r['s']:.1f} m is beyond road '{r['road']}' ({line.length:.1f} m)", code="s-m-is-beyond-road")
                continue
            end = r.get("end")
            if not line.closed:
                if end == "start" and r["s"] > 1.0:
                    rep.warn(f"{rp}.end", f"'start', but s = {r['s']:.1f} m is not at the start of road '{r['road']}'", code="start-but-s-m-is")
                elif end == "end" and line.length - r["s"] > 1.0:
                    rep.warn(f"{rp}.end", f"'end', but s = {r['s']:.1f} m is not at the end of road '{r['road']}' ({line.length:.1f} m)", code="end-but-s-m-is")
                elif end == "mid" and (r["s"] < 1.0 or line.length - r["s"] < 1.0):
                    rep.warn(f"{rp}.end", f"'mid', but s = {r['s']:.1f} m is at an end of road '{r['road']}'", code="mid-but-s-m-is")
            pts.append((r["road"], line.frame(r["s"])[:3]))
        if through is not None and through not in seen:
            rep.error(f"{p}.through", f"'{through}' is not a member of the junction", code="is-not-a-member-of")
        elif through is not None and through in ranks:
            above = [r for r, v in ranks.items() if r != through and v < ranks[through]]
            if above:
                rep.warn(f"{p}.through", f"road '{above[0]}' has a better rank than the through road", code="road-has-a-better-rank")
        if "mesh" in j and j["mesh"]["mesh_ref"] not in ctx.meshes:
            rep.error(f"{p}.mesh.mesh_ref", f"unknown mesh '{j['mesh']['mesh_ref']}'", code="unknown-mesh")
        height = j.get("height") or {}
        if height.get("mode") == "blend" and "radius" not in height:
            rep.note(f"{p}.height", "blend without a radius: a tool decides over what distance the heights are blended", code="blend-without-a-radius-a")
        for (ra, pa), (rb, pb) in zip(pts, pts[1:]):
            gap = math.dist(pa[:2], pb[:2])
            dz = abs(pa[2] - pb[2])
            if kind == "grade_separated":
                if gap <= core.JOINT_GAP and dz < HEIGHT_STEP:
                    rep.note(p, f"grade_separated, but roads '{ra}' and '{rb}' are only {dz:.1f} m apart in height: is it at_grade?", code="grade-separated-but-roads-and")
            elif gap > core.JOINT_GAP:
                rep.warn(p, f"roads '{ra}' and '{rb}' are {gap:.1f} m apart at their junction points", code="roads-and-are-m-apart")
            elif dz > HEIGHT_STEP:
                rep.warn(p, f"roads '{ra}' and '{rb}' differ by {dz:.1f} m in height at their junction points: "
                            "agree the heights, or use kind grade_separated", code="roads-and-differ-by-m")
    used = {}
    for i, c in enumerate(doc.get("continues", [])):
        p = f"continues[{i}]"
        ends = []
        for key in ("from", "to"):
            e = c[key]
            if e["road"] not in lines:
                rep.error(f"{p}.{key}.road", f"unknown road '{e['road']}'", code="unknown-road")
                continue
            q = _road_end(lines, e["road"], e["end"])
            if q is None:
                rep.error(f"{p}.{key}.road", f"road '{e['road']}' has no usable centerline", code="road-has-no-usable-centerline")
                continue
            ends.append(q)
            if used.get((e["road"], e["end"])) is not None:
                rep.warn(f"{p}.{key}", f"the {e['end']} of road '{e['road']}' already carries on in continues[{used[(e['road'], e['end'])]}]", code="the-of-road-already-carries")
            used[(e["road"], e["end"])] = i
        if c["from"] == c["to"]:
            rep.error(p, "joins a road end to itself", code="joins-a-road-end-to")
        elif len(ends) == 2:
            gap = math.dist(ends[0][:2], ends[1][:2])
            if gap > core.JOINT_GAP:
                rep.warn(p, f"the two road ends are {gap:.1f} m apart", code="the-two-road-ends-are")
            elif abs(ends[0][2] - ends[1][2]) > HEIGHT_STEP:
                rep.warn(p, f"the two road ends differ by {abs(ends[0][2] - ends[1][2]):.1f} m in height", code="the-two-road-ends-differ")


def check_routes(ctx, lines):
    """Routes: the steps lie on their roads and each one starts where the previous one ends (spec §7.1)."""
    rep, doc = ctx.rep, ctx.doc
    routes = doc.get("routes", [])
    _dups(rep, "routes", routes, "route")
    for i, rt in enumerate(routes):
        p = f"routes[{i}]"
        pieces = core.route_pieces(doc, rt)
        prev, first, prev_road = None, None, None
        for k, pc in enumerate(pieces):
            sp = f"{p}.steps[{k}]"
            line = pc["line"]
            if pc["road"] not in lines:
                rep.error(f"{sp}.road", f"unknown road '{pc['road']}'", code="unknown-road")
            elif line is None:
                rep.error(f"{sp}.road", f"road '{pc['road']}' has no usable centerline", code="road-has-no-usable-centerline")
            elif pc["b"] <= pc["a"]:
                rep.error(sp, "s_end must be greater than s_start (driving backwards is direction, not a reversed range)", code="s-end-must-be-greater-than")
            elif pc["a"] < -TOL or pc["b"] > line.length + TOL:
                rep.error(sp, f"{pc['a']:.1f} to {pc['b']:.1f} m is outside road '{pc['road']}' ({line.length:.1f} m)", code="to-m-is-outside-road")
            else:
                start, end = core.route_step_ends(pc)
                if prev is not None:
                    gap = math.dist(prev[:2], start[:2])
                    if gap > core.JOINT_GAP:
                        rep.error(sp, f"starts {gap:.1f} m from where the previous step ends", code="starts-m-from-where-the")
                    elif abs(prev[2] - start[2]) > HEIGHT_STEP:
                        rep.warn(sp, f"starts {abs(prev[2] - start[2]):.1f} m above or below where the previous step ends", code="starts-m-above-or-below")
                    elif not core.roads_linked(doc, prev_road, pc["road"]):
                        rep.note(sp, f"no junction or continuation joins roads '{prev_road}' and '{pc['road']}'", code="no-junction-or-continuation-joins")
                first = first or start
                prev, prev_road = end, pc["road"]
                continue
            prev, prev_road = None, None
        if rt.get("closed") and prev is not None and first is not None:
            gap = math.dist(prev[:2], first[:2])
            if gap > core.JOINT_GAP:
                rep.error(p, f"closed, but the last step ends {gap:.1f} m from where the first begins", code="closed-but-the-last-step")
            elif not core.roads_linked(doc, prev_road, pieces[0]["road"]):
                rep.note(p, f"no junction or continuation joins roads '{prev_road}' and '{pieces[0]['road']}' at the closing joint", code="no-junction-or-continuation-joins-roads")


def check_cross_section(ctx):
    """Cross-sections, banking and terrain rules of the reference line and of roads[] (spec §7.1)."""
    rep, doc = ctx.rep, ctx.doc
    cl = (doc.get("reference") or {}).get("centerline")
    if cl:
        if (doc.get("reference") or {}).get("opendrive") and (cl.get("cross_section") or cl.get("terrain")):
            rep.note("reference.centerline", "reference.opendrive is given: its lateral profile wins over cross_section and terrain", code="reference-opendrive-is-given-its")
        check_cross_section_of(ctx, cl, "reference.centerline", ctx.line)
    roads = doc.get("roads", [])
    _dups(rep, "roads", roads, "road")
    lines = {"reference": ctx.line}
    for i, road in enumerate(roads):
        p = f"roads[{i}]"
        if road["id"] == "reference":
            rep.error(f"{p}.id", "'reference' is the reference line's name", code="reference-is-the-reference-line")
        line = core.road_line(doc, road["id"])
        lines[road["id"]] = line
        check_cross_section_of(ctx, road["centerline"], f"{p}.centerline", line)
        if "surface" in road:
            ctx.used_surfaces.add(road["surface"])
            if road["surface"] not in ctx.surface_ids:
                rep.error(f"{p}.surface", f"unknown surface '{road['surface']}'", code="unknown-surface")
    check_joints(ctx, lines)
    check_routes(ctx, lines)
    ids = {j["id"] for j in doc.get("junctions", [])}
    for i, sr in enumerate((doc.get("timing") or {}).get("side_roads", [])):
        if "junction" in sr and sr["junction"] not in ids:
            rep.error(f"timing.side_roads[{i}].junction", f"unknown junction '{sr['junction']}'", code="unknown-junction")
    # authored versus generated scenery, and the stamp on a generated road mesh
    sc = doc.get("scenery") or {}
    for i, layer in enumerate(sc.get("scatter", [])):
        for k, z in enumerate(layer.get("exclude_zones", [])):
            if z["radius"] > 100:
                rep.warn(f"scenery.scatter[{i}].exclude_zones[{k}].radius", f"{z['radius']} m: radii are in metres", code="m-radii-are-in-metres")
    current = None
    for i, m in enumerate((doc.get("geometry") or {}).get("meshes", [])):
        gen = m.get("generated")
        if not gen:
            continue
        p = f"geometry.meshes[{i}].generated"
        if gen["rule"] != "reference.centerline.cross_section":
            rep.note(p, f"rule '{gen['rule']}' is not one STJ can check", code="rule-is-not-one-stj")
        elif "inputs_sha256" not in gen:
            rep.note(p, "no inputs_sha256: nothing says whether this mesh is stale", code="no-inputs-sha-nothing-says-whether")
        else:
            current = current or core.rule_hash(doc)
            if gen["inputs_sha256"] != current:
                rep.warn(p, "the centerline, cross-section or surface bands changed since this mesh was generated: it is stale", code="the-centerline-cross-section-or")


def check_assets(ctx):
    """The asset manifest: files, hashes and licences, against what the USD files name (spec §5.3)."""
    rep, doc = ctx.rep, ctx.doc
    assets = doc.get("assets") or []
    _dups(rep, "assets", assets, "asset")
    listed = {}
    for i, a in enumerate(assets):
        p = f"assets[{i}]"
        f = ctx.file(a["uri"])
        listed[Path(os.path.normpath(a["uri"])).as_posix()] = a
        if not f.is_file():
            rep.warn(f"{p}.uri", f"file not found: {a['uri']}", code="file-not-found")
        elif "sha256" in a and hashlib.sha256(f.read_bytes()).hexdigest() != a["sha256"]:
            rep.warn(f"{p}.sha256", f"{a['uri']} does not match its hash: the file changed", code="does-not-match-its-hash")
    md_lic = (doc.get("_metadata") or {}).get("licence") or {}
    blocked = [a["id"] for a in assets if (a.get("licence") or {}).get("redistributable") is False]
    if blocked and md_lic.get("redistributable") is not False:
        rep.warn("assets", f"{', '.join(blocked)} may not be redistributed, but _metadata.licence does not say the file is not", code="may-not-be-redistributed-but")
    if not assets or not core.have_pxr():
        return
    used = set()
    for m in (doc.get("geometry") or {}).get("meshes", []):
        f = ctx.file(m["uri"])
        if not f.is_file() or f.suffix.lower() == ".usdz":
            continue
        try:
            for ref in core.usd_asset_paths(f):
                used.add(Path(os.path.normpath(Path(os.path.relpath((f.parent / ref).resolve(), ctx.base_dir.resolve()))))
                         .as_posix())
        except Exception:    # noqa: BLE001  (an unreadable mesh is reported by check_geometry)
            continue
    for ref in sorted(used - set(listed)):
        rep.note("assets", f"'{ref}' is used by a USD mesh but not listed", code="is-used-by-a-usd")
    for ref in sorted(set(listed) - used):
        if listed[ref].get("role", "texture") == "texture":
            rep.note("assets", f"'{ref}' is listed as a texture but no USD mesh names it", code="is-listed-as-a-texture")


def check_collision_prims(ctx):
    """A file that is collision and something else must say which prims are the collision surface (spec §7.2)."""
    if not core.have_pxr():
        return
    for i, m in enumerate((ctx.doc.get("geometry") or {}).get("meshes", [])):
        roles = set(m.get("roles", []))
        if "collision" not in roles or roles == {"collision"} or m["id"] not in ctx.mesh_names:
            continue
        try:
            stage = _usd_stage(ctx, m["id"])
            marked = core.usd_collision_meshes(stage, roles)
        except Exception:    # noqa: BLE001
            continue
        if not marked:
            ctx.rep.warn(f"geometry.meshes[{i}]", f"'{m['id']}' has the roles {sorted(roles)} but no Mesh prim carries "
                         "stj:collision = true: no prim is collision surface (spec §7.2)", code="has-the-roles-but-no")


def check_collision_sidedness(ctx):
    """A one-sided collision prim whose ground faces point down is a hole (spec §7.2, Sidedness)."""
    if not core.have_pxr():
        return
    for i, m in enumerate((ctx.doc.get("geometry") or {}).get("meshes", [])):
        roles = set(m.get("roles", []))
        if "collision" not in roles or m["id"] not in ctx.mesh_names:
            continue
        try:
            stage = _usd_stage(ctx, m["id"])
            prims = core.usd_collision_sidedness(stage, roles)
        except Exception:    # noqa: BLE001
            continue
        for pr in prims:
            ground = pr["up"] + pr["down"]
            if pr["double_sided"] or ground <= 0:
                continue
            p = f"geometry.meshes[{i}] prim {pr['path']}"
            if pr["down"] / ground > 0.5:
                ctx.rep.warn(p, f"collision-sidedness: doubleSided is false or unauthored and {pr['down'] / ground:.0%} of the "
                             "ground-like face area points down, so a one-sided engine sees holes; write doubleSided = true "
                             "if the source game collides both sides, or fix the winding (spec §7.2)", code="collision-sidedness-doublesided-is-false")
            elif pr["down"] / ground > 0.05 and pr["up"] / ground > 0.05:
                ctx.rep.note(p, f"collision-sidedness: a one-sided collision prim whose ground-like faces mix up "
                             f"({pr['up'] / ground:.0%}) and down ({pr['down'] / ground:.0%}); the faces that point down are "
                             "holes for a one-sided engine (spec §7.2)", code="collision-sidedness-a-one-sided")


def check_background_prims(ctx):
    """`stj:background:*` attributes on the prims of a mesh file (spec §7.2): a known kind, ordered distances."""
    if not core.have_pxr():
        return
    for i, m in enumerate((ctx.doc.get("geometry") or {}).get("meshes", [])):
        if m["id"] not in ctx.mesh_names:
            continue
        try:
            stage = _usd_stage(ctx, m["id"])
            found = core.usd_background_prims(stage)
        except Exception:    # noqa: BLE001
            continue
        for path, b in found.items():
            p = f"geometry.meshes[{i}] prim {path}"
            if b.get("kind") not in core.BACKGROUND_KINDS:
                ctx.rep.error(p, f"stj:background:kind '{b.get('kind')}' is not one of {', '.join(core.BACKGROUND_KINDS)}", code="stj-background-kind-is-not")
            lo, hi = b.get("min_distance"), b.get("max_distance")
            if lo is not None and hi is not None and lo > hi:
                ctx.rep.error(p, f"stj:background:min_distance {lo} is greater than max_distance {hi}", code="stj-background-min-distance-is")
            if b.get("of") and b["of"] not in ctx.meshes:
                ctx.rep.error(p, f"stj:background:of names an unknown mesh '{b['of']}'", code="stj-background-of-names-an")
            if b.get("native_ok") and b.get("kind") != "terrain":
                ctx.rep.warn(p, "stj:background:native_ok only means something for kind 'terrain'", code="stj-background-native-ok-only")


def check_visual_materials(ctx):
    """The material profile of visual and decal meshes (spec §7.7): a UsdPreviewSurface fallback, cards two-sided."""
    rep = ctx.rep
    if not core.have_pxr():
        return
    for i, m in enumerate((ctx.doc.get("geometry") or {}).get("meshes", [])):
        if not set(m.get("roles", [])) & {"visual", "decal"} or m["id"] not in ctx.mesh_names:
            continue
        p = f"geometry.meshes[{i}]"
        try:
            stage = _usd_stage(ctx, m["id"])
            pairs = core.usd_mesh_materials(stage)
        except Exception:    # noqa: BLE001
            continue
        from pxr import UsdGeom
        reports = {}
        for mesh, mats in pairs:
            two_sided = bool(UsdGeom.Mesh(mesh).GetDoubleSidedAttr().Get())
            for mat in mats:
                key = str(mat.GetPath())
                if key not in reports:
                    reports[key] = (mat.GetName(), core.usd_material_report(mat))
                name, rp = reports[key]
                if rp["opacity_threshold"] > 0 and not two_sided:
                    rep.error(p, f"mesh '{mesh.GetPath()}' uses the cutout material '{name}' (a card) but is not doubleSided", code="mesh-uses-the-cutout-material")
        decal = "decal" in m.get("roles", [])
        for name, rp in reports.values():
            if rp["surface"] is None:
                rep.error(p, f"material '{name}' has no outputs:surface: a visual material needs a UsdPreviewSurface fallback", code="material-has-no-outputs-surface")
                continue
            if rp["surface"] != "UsdPreviewSurface":
                rep.warn(p, f"material '{name}': the default surface is '{rp['surface']}', not UsdPreviewSurface", code="material-the-default-surface-is")
            for path, declared in rp["textures"]:
                if not declared:
                    rep.warn(p, f"texture {path} of '{name}' declares no colour space (sourceColorSpace raw or sRGB)", code="texture-of-declares-no-colour")
            if rp["opacity_map"] and rp["opacity_threshold"] <= 0 and not decal:
                rep.warn(p, f"material '{name}': opacity comes from a texture without opacityThreshold; a cutout needs one (0.5 when the source gives none)", code="material-opacity-comes-from-a")
            if rp["baked"] is not None:
                why = rp["baked"].get("reason", "no reason given")
                rep.note(p, f"material '{name}' is a bake ({why})", code="material-is-a-bake")
                if not rp["mtlx"] and not rp["source_data"]:
                    rep.warn(p, f"material '{name}' is baked and keeps no source: attach the recipe (a MaterialX network on "
                                "outputs:mtlx:surface, or the source shader and parameters under x_<engine> in customData), "
                                "or keep the unbaked material (spec §7.7)", code="material-is-baked-and-keeps")
                elif not rp["baked"].get("source"):
                    rep.warn(p, f"material '{name}' is baked but stj:baked has no 'source' naming what it was baked from", code="material-is-baked-but-stj")
            rep.note(p, f"material '{name}' carries: " + ("+".join(rp["maps"]) if rp["maps"] else "no texture maps (constants only)"), code="material-carries-no-texture-maps")


def check_material_drives(ctx):
    """Signal-driven material inputs (spec §11.1); the bindings themselves are checked with the other signals."""
    rep, doc = ctx.rep, ctx.doc
    seen = set()
    for i, md in enumerate(doc.get("materials", [])):
        p = f"materials[{i}]"
        key = (md["material"], md["input"])
        if key in seen:
            rep.error(p, f"material '{md['material']}' input '{md['input']}' is driven twice", code="material-input-is-driven-twice")
        seen.add(key)
        if "mesh_ref" in md and md["mesh_ref"] not in ctx.meshes:
            rep.error(f"{p}.mesh_ref", f"unknown mesh '{md['mesh_ref']}'", code="unknown-mesh")
            continue
        if not core.have_pxr():
            continue
        mids = [md["mesh_ref"]] if "mesh_ref" in md else [mid for mid in ctx.mesh_names]
        found = []
        for mid in mids:
            if mid not in ctx.mesh_names:
                continue
            try:
                found += core.usd_material_inputs(_usd_stage(ctx, mid), md["material"])
            except Exception:    # noqa: BLE001
                continue
        if not mids or not ctx.mesh_names:
            continue
        if not found:
            rep.error(f"{p}.material", f"no material '{md['material']}' in the USD meshes", code="no-material-in-the-usd")
        elif not any(md["input"] in inputs for inputs in found):
            rep.warn(f"{p}.input", f"material '{md['material']}' has no interface input '{md['input']}' (inputs:{md['input']}): nothing reads it", code="material-has-no-interface-input")


def check_baked_layers(ctx):
    """`geometry.meshes[].baked.material_layers` (spec §7.2): the material, its strength input and the layer's data."""
    rep = ctx.rep
    for i, m in enumerate((ctx.doc.get("geometry") or {}).get("meshes", [])):
        layers = (m.get("baked") or {}).get("material_layers") or []
        if not layers:
            continue
        kinds = {}
        for e in layers:
            kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
        inferred = sum(1 for e in layers if e["basis"] == "inferred")
        rep.note(f"geometry.meshes[{i}].baked.material_layers", "baked lighting layers: "
                 + ", ".join(f"{n} {k}" for k, n in sorted(kinds.items())) + f"; {inferred} inferred", code="baked-lighting-layers-inferred")
        seen = set()
        for j, e in enumerate(layers):
            p = f"geometry.meshes[{i}].baked.material_layers[{j}]"
            name, inp = e["material"], e.get("input", "stj_baked_strength")
            if (name, inp) in seen:
                rep.error(p, f"material '{name}' input '{inp}' is declared twice: one input removes one layer", code="material-input-is-declared-twice")
            seen.add((name, inp))
            if not ctx.file(e["layer"]["uri"]).is_file():
                rep.warn(f"{p}.layer.uri", f"file not found: {e['layer']['uri']}", code="file-not-found")
            if not core.have_pxr() or m["id"] not in ctx.mesh_names:
                continue
            try:
                stage = _usd_stage(ctx, m["id"])
                materials = core.usd_material_input_values(stage, name)
                hits = core.usd_material_meshes(stage, name)
            except Exception:    # noqa: BLE001
                continue
            if not materials:
                rep.error(f"{p}.material", f"no material '{name}' in {m['uri']}", code="no-material-in")
                continue
            for inputs in materials:
                if inp not in inputs:
                    rep.warn(f"{p}.input", f"material '{name}' has no interface input '{inp}' (inputs:{inp}): the layer cannot be removed", code="material-has-no-interface-input-inputs")
                elif inputs[inp] is None or abs(float(inputs[inp]) - 1.0) > 1e-6:
                    rep.warn(f"{p}.input", f"inputs:{inp} of '{name}' defaults to {inputs[inp]}, not 1 (the picture of the source)", code="inputs-of-defaults-to-not")
            needed = [e["layer"]["texcoord"]] + ([e["layer"]["weight_primvar"]] if "weight_primvar" in e["layer"] else [])
            for mesh, _faces in hits:
                for pv in needed:
                    if core.usd_primvar(mesh, pv) is None:
                        rep.warn(f"{p}.layer", f"primvar '{pv}' missing on {mesh.GetPath()}", code="primvar-missing-on")


def _ring_findings(rep, path, ring, what):
    if ring[0] == ring[-1]:
        rep.note(path, f"{what} repeats its first point at the end: a ring is closed without it", code="repeats-its-first-point-at")
        ring = ring[:-1]
    if len(ring) < 3 or abs(core.ring_area(ring)) < 1e-6:
        rep.warn(path, f"{what} has no area", code="has-no-area")
        return None
    if len(ring) <= 5000 and core.ring_crosses_itself(ring):
        rep.warn(path, f"{what} crosses itself", code="crosses-itself")
    return ring


def check_places(ctx):
    """Names, tags and sources of real-world things, and buildings and areas (spec §7.9)."""
    rep, doc = ctx.rep, ctx.doc
    prov = (doc.get("_metadata") or {}).get("provenance") or {}
    known = {s["id"]: s for s in (prov.get("scan") or {}).get("sources", [])}
    known.update({s["id"]: s for s in prov.get("sources", [])})
    holders = [("roads", doc.get("roads", [])), ("structures", doc.get("structures", [])),
               ("junctions", doc.get("junctions", [])), ("edges", doc.get("edges", [])),
               ("buildings", doc.get("buildings", [])), ("areas", doc.get("areas", []))]
    for key, items in holders:
        for i, item in enumerate(items):
            src = item.get("source") if isinstance(item, dict) else None
            if not src:
                continue
            p = f"{key}[{i}].source"
            if src["id"] not in known:
                rep.error(f"{p}.id", f"unknown source '{src['id']}'", code="unknown-source")
            elif "osm_id" in src and known[src["id"]].get("kind") not in (None, "osm"):
                rep.note(p, f"osm_id given, but source '{src['id']}' is of kind '{known[src['id']].get('kind')}', not osm", code="osm-id-given-but-source")
    _dups(rep, "buildings", doc.get("buildings", []), "building")
    _dups(rep, "areas", doc.get("areas", []), "area")
    mesh_ids = {m["id"] for m in (doc.get("geometry") or {}).get("meshes", [])}
    for i, b in enumerate(doc.get("buildings", [])):
        p = f"buildings[{i}]"
        outer = _ring_findings(rep, f"{p}.footprint", b["footprint"], "footprint")
        for k, hole in enumerate(b.get("holes", [])):
            ring = _ring_findings(rep, f"{p}.holes[{k}]", hole, "hole")
            if ring and outer and not core.point_in_polygon(outer, *ring[0]):
                rep.warn(f"{p}.holes[{k}]", "hole lies outside the footprint", code="hole-lies-outside-the-footprint")
        if not any(k in b for k in ("height", "levels", "mesh")):
            rep.note(p, "no height, levels or mesh: an engine has to guess how tall this is", code="no-height-levels-or-mesh")
        if "height" in b and "levels" in b and not 1.5 <= b["height"] / b["levels"] <= 8.0:
            rep.note(p, f"{b['height']} m for {b['levels']} level(s): {b['height'] / b['levels']:.1f} m a level", code="m-for-level-s-m")
        if b.get("mesh") and b["mesh"]["mesh_ref"] not in mesh_ids:
            rep.error(f"{p}.mesh.mesh_ref", f"unknown mesh '{b['mesh']['mesh_ref']}'", code="unknown-mesh")
        floors = b.get("floors", [])
        _dups(rep, f"{p}.floors", floors, "floor")
        indexes = [f["index"] for f in floors if "index" in f]
        for dup in {x for x in indexes if indexes.count(x) > 1}:
            rep.warn(f"{p}.floors", f"two floors with index {dup}", code="two-floors-with-index")
        pit_ids = {x["id"] for x in (doc.get("race") or {}).get("pit_boxes", [])}
        space_ids = []
        for k, fl in enumerate(floors):
            fp = f"{p}.floors[{k}]"
            if "z" not in fl and "index" not in fl:
                rep.note(fp, "no z and no index: the floor's place in the building is not stated", code="no-z-and-no-index")
            for m, sp in enumerate(fl.get("spaces", [])):
                sp_p = f"{fp}.spaces[{m}]"
                space_ids.append(sp["id"])
                ring = _ring_findings(rep, f"{sp_p}.polygon", sp["polygon"], "polygon")
                if ring and outer and not all(core.point_in_polygon(outer, *q) or q in outer for q in ring):
                    rep.warn(f"{sp_p}.polygon", "the space reaches outside the building's footprint", code="the-space-reaches-outside-the")
                if "pit_box" in sp:
                    if sp["class"] != "garage":
                        rep.warn(f"{sp_p}.pit_box", f"pit_box on a {sp['class']}: it belongs to a garage", code="pit-box-on-a-it")
                    if sp["pit_box"] not in pit_ids:
                        rep.error(f"{sp_p}.pit_box", f"unknown pit box '{sp['pit_box']}'", code="unknown-pit-box")
                if sp["class"] == "garage" and "vehicle_access" not in sp:
                    rep.note(sp_p, "a garage without vehicle_access: say whether a car can drive in", code="a-garage-without-vehicle-access")
        for dup in {x for x in space_ids if space_ids.count(x) > 1}:
            rep.error(f"{p}.floors", f"duplicate space id '{dup}'", code="duplicate-space-id")
        parts = b.get("parts", [])
        _dups(rep, f"{p}.parts", parts, "building part")
        for k, part in enumerate(parts):
            pp = f"{p}.parts[{k}]"
            ring = _ring_findings(rep, f"{pp}.footprint", part["footprint"], "footprint")
            for h, hole in enumerate(part.get("holes", [])):
                hr = _ring_findings(rep, f"{pp}.holes[{h}]", hole, "hole")
                if hr and ring and not core.point_in_polygon(ring, *hr[0]):
                    rep.warn(f"{pp}.holes[{h}]", "hole lies outside the footprint", code="hole-lies-outside-the-footprint")
            if ring and outer and not all(core.point_in_polygon(outer, *q) or q in outer for q in ring):
                rep.warn(f"{pp}.footprint", "the part reaches outside the building's footprint", code="the-part-reaches-outside-the")
            if not any(key in part for key in ("height", "levels")):
                rep.note(pp, "no height or levels: an engine has to guess how tall this part is", code="no-height-or-levels-an")
        if (b.get("roof") or {}).get("shape") == "flat" and (b["roof"].get("height") or 0) > 0:
            rep.note(f"{p}.roof", "a flat roof with a height", code="a-flat-roof-with-a")
    for i, a in enumerate(doc.get("areas", [])):
        p = f"areas[{i}]"
        outer = _ring_findings(rep, f"{p}.polygon", a["polygon"], "polygon")
        for k, hole in enumerate(a.get("holes", [])):
            ring = _ring_findings(rep, f"{p}.holes[{k}]", hole, "hole")
            if ring and outer and not core.point_in_polygon(outer, *ring[0]):
                rep.warn(f"{p}.holes[{k}]", "hole lies outside the polygon", code="hole-lies-outside-the-polygon")


def check_structures(ctx):
    """Bridges, tunnels, underpasses and galleries (spec §7.1)."""
    rep, doc = ctx.rep, ctx.doc
    structs = doc.get("structures", [])
    _dups(rep, "structures", structs, "structure")
    ids = {st["id"]: st for st in structs}
    roads = {"reference": ctx.line}
    roads.update({r["id"]: core.road_line(doc, r["id"]) for r in doc.get("roads", [])})
    cl = (doc.get("reference") or {}).get("centerline") or {}
    for i, st in enumerate(structs):
        p = f"structures[{i}]"
        road = st.get("road", "reference")
        if road not in roads:
            rep.error(f"{p}.road", f"unknown road '{road}'", code="unknown-road")
            continue
        line = roads[road]
        if road == "reference":              # an OpenDRIVE-only reference has no line object: use the checks' own view
            closed, road_length = ctx.lapped(), ctx.length
        else:
            closed, road_length = bool(line is not None and line.closed), line.length if line is not None else None
        _range_ok(rep, p, st["s_start"], st["s_end"], road_length, closed, where=f"road '{road}'")
        if st["kind"] in ("tunnel", "underpass", "gallery") and "clearance" not in st:
            rep.warn(p, f"a {st['kind']} without clearance: the free height above the road is not stated", code="a-without-clearance-the-free")
        if "mesh" in st:
            if st["mesh"]["mesh_ref"] not in ctx.meshes:
                rep.error(f"{p}.mesh.mesh_ref", f"unknown mesh '{st['mesh']['mesh_ref']}'", code="unknown-mesh")
            else:
                _mesh_has(ctx, rep, f"{p}.mesh", st["mesh"]["mesh_ref"], nodes=[st["mesh"]["prim"]])
        for end, portal in (st.get("portals") or {}).items():
            pp = f"{p}.portals.{end}"
            if st["kind"] not in ("tunnel", "underpass", "gallery"):
                rep.warn(pp, f"portals belong to a tunnel, underpass or gallery, not a {st['kind']}", code="portals-belong-to-a-tunnel")
            if "height" in portal and "clearance" in st and portal["height"] < st["clearance"] - 0.01:
                rep.warn(f"{pp}.height", f"opening {portal['height']} m is lower than the clearance {st['clearance']} m", code="opening-m-is-lower-than")
            pm = portal.get("mesh")
            if pm:
                if pm["mesh_ref"] not in ctx.meshes:
                    rep.error(f"{pp}.mesh.mesh_ref", f"unknown mesh '{pm['mesh_ref']}'", code="unknown-mesh")
                elif "prim" in pm:
                    _mesh_has(ctx, rep, f"{pp}.mesh", pm["mesh_ref"], nodes=[pm["prim"]])
        if "carried_by" in st:
            if st["carried_by"] not in ids:
                rep.error(f"{p}.carried_by", f"unknown structure '{st['carried_by']}'", code="unknown-structure")
            elif st["kind"] != "underpass":
                rep.warn(f"{p}.carried_by", f"only an underpass passes under a structure; this is a {st['kind']}", code="only-an-underpass-passes-under")
        lap = road_length if closed else None
        for j in range(i):
            o = structs[j]
            if (o.get("road", "reference") == road and o["s_start"] != o["s_end"] and st["s_start"] != st["s_end"]
                    and core.s_overlap((o["s_start"], o["s_end"]), (st["s_start"], st["s_end"]), lap)
                    and "underpass" not in (o["kind"], st["kind"])):
                rep.warn(p, f"overlaps structure '{o['id']}' on the same road", code="overlaps-structure-on-the-same")
        if road == "reference" and cl and (st["kind"] != "other") and st["s_start"] != st["s_end"]:
            a, b = st["s_start"], st["s_end"]
            mid = 0.5 * (a + b) if a <= b else (a + 0.5 * (b + (lap or 0.0) - a)) % (lap or 1.0)
            mode = core.terrain_rule_at(cl, mid, lap)[0]
            if mode != "free":
                rep.warn(p, f"the terrain rule is '{mode}' under this {st['kind']}: a structure stands apart from the ground, so it should be free", code="the-terrain-rule-is-under")
    for i, sh in enumerate((doc.get("water") or {}).get("shelter", [])):
        if sh.get("kind") in ("tunnel", "bridge") and "band" in sh:
            if not any(st.get("road", "reference") == "reference"
                       and core.s_overlap((st["s_start"], st["s_end"]), (sh["band"]["s_start"], sh["band"]["s_end"]),
                                          ctx.length if ctx.lapped() else None)
                       for st in structs):
                rep.note(f"water.shelter[{i}]", f"kind '{sh['kind']}', but no structure covers it: say so in structures[]", code="kind-but-no-structure-covers")
    notes = ((doc.get("race") or {}).get("pacenotes") or {}).get("notes", [])
    for i, n in enumerate(notes):
        p = f"race.pacenotes.notes[{i}]"
        if "structure" in n:
            st = ids.get(n["structure"])
            if st is None:
                rep.error(f"{p}.structure", f"unknown structure '{n['structure']}'", code="unknown-structure")
            elif n["kind"] in ("bridge", "tunnel") and st["kind"] != n["kind"] and not (n["kind"] == "bridge" and st["kind"] == "other"):
                rep.warn(f"{p}.structure", f"a {n['kind']} note, but '{st['id']}' is a {st['kind']}", code="a-note-but-is-a")
        elif n["kind"] in ("bridge", "tunnel") and structs and core.structure_at(doc, n["s"], slack=30.0) is None:
            rep.note(p, f"a {n['kind']} note at s = {n['s']:g} m with no structure there", code="a-note-at-s-m")


def check_instance_primvars(ctx, p, g):
    """Per-instance variation primvars named on a PointInstancer (spec §8.2)."""
    rep = ctx.rep
    names = [pv["name"] for pv in g["primvars"]]
    for dup in sorted({n for n in names if names.count(n) > 1}):
        rep.error(f"{p}.primvars", f"primvar '{dup}' is listed twice", code="primvar-is-listed-twice")
    try:
        types = core.usd_primvar_types(_usd_stage(ctx, g["mesh_ref"]), g["prim"])
    except Exception:    # noqa: BLE001
        return
    for j, pv in enumerate(g["primvars"]):
        pp = f"{p}.primvars[{j}]"
        if pv["name"] not in types:
            rep.error(f"{pp}.name", f"primvar '{pv['name']}' is not on {g['prim']}", code="primvar-is-not-on")
            continue
        kind = types[pv["name"]]
        if pv["role"] == "tint" and kind not in ("color3f", "float3", "color3d", "double3", "color4f", "float4", "color4d", "double4"):
            rep.warn(pp, f"the role 'tint' needs 3 components (or 4, the last ignored), but '{pv['name']}' is {kind}", code="the-role-tint-needs-components")
        elif pv["role"] in ("age", "scale_jitter", "phase") and kind not in ("float", "double"):
            rep.warn(pp, f"the role '{pv['role']}' is one number, but '{pv['name']}' is {kind}", code="the-role-is-one-number")


def check_unused_surfaces(ctx):
    sc = ctx.doc.get("scenery") or {}
    for layer in sc.get("scatter", []):
        ctx.used_surfaces.update(layer["area"].get("surfaces", []))
    for sid in sorted(ctx.surface_ids - ctx.used_surfaces):
        ctx.rep.note(f"surfaces.library.{sid}", "not referenced by a default, binding, band, mesh material or base_surface", code="not-referenced-by-a-default")


class PrefixReport(Report):
    """Writes into another report with a path prefix (for layouts and variants)."""

    def __init__(self, target, prefix):
        super().__init__()
        self.target, self.prefix = target, prefix

    def add(self, level, path, msg, code=None):
        self.target.add(level, f"{self.prefix}.{path}" if path and not path.startswith("(") else f"{self.prefix} {path}", msg, code)


def check_layout_geometry(ctx):
    """`layout_only` meshes and `with_mesh` sets (spec §3.5): named by a layout, known, and no layout left without ground."""
    rep, doc = ctx.rep, ctx.doc
    meshes = (doc.get("geometry") or {}).get("meshes", [])
    layouts = doc.get("layouts", [])
    named = {mid for lay in layouts for mid in lay.get("include_meshes", [])}
    for i, m in enumerate(meshes):
        if m.get("layout_only") and m["id"] not in named:
            rep.warn(f"geometry.meshes[{i}].layout_only", f"no layout includes '{m['id']}': it is never loaded", code="no-layout-includes-it-is")
    for i, e in enumerate((doc.get("scenery") or {}).get("instances", [])):
        if "with_mesh" in e:
            if e["with_mesh"] not in ctx.meshes:
                rep.error(f"scenery.instances[{i}].with_mesh", f"unknown mesh '{e['with_mesh']}'", code="unknown-mesh")
            if "usd" in e:
                rep.warn(f"scenery.instances[{i}].with_mesh", "with_mesh is for sets with transforms; a usd set already "
                         "goes with its own mesh", code="with-mesh-is-for-sets")

    def has_collision(ids):
        return any("collision" in ctx.meshes[i].get("roles", []) for i in ids if i in ctx.meshes)
    if has_collision(core.selected_mesh_ids(doc)):
        for i, lay in enumerate(layouts):
            if not has_collision(core.selected_mesh_ids(doc, lay)):
                rep.warn(f"layouts[{i}]", "its meshes hold no collision, though the default layout has one", code="its-meshes-hold-no-collision")


def check_usd_layout_prims(ctx, path):
    """In a USD root layer, the prim that brings in a `layout_only` mesh is inactive (spec §7.8)."""
    if path is None or Path(path).suffix.lower() not in (".usd", ".usda", ".usdc") or not core.have_pxr():
        return
    only = {m["uri"].lstrip("./"): m["id"] for m in (ctx.doc.get("geometry") or {}).get("meshes", []) if m.get("layout_only")}
    if not only:
        return
    try:
        stage = core.usd_stage(path)
        refs = core.usd_referencing_prims(stage)
    except Exception:    # noqa: BLE001
        return
    for prim, uris in refs.items():
        spec = stage.GetRootLayer().GetPrimAtPath(prim)
        for u in uris:
            if u.lstrip("./") in only and not (spec.HasActive() and not spec.active):
                ctx.rep.warn("geometry.meshes", f"the root layer brings in the layout_only mesh '{only[u.lstrip('./')]}' with an "
                             f"active prim {prim}: a USD viewer shows it with the default layout; author active = false (spec §7.8)", code="the-root-layer-brings-in")


def check_layouts(ctx):
    """Each layout: timing, race and edges on the layout's own reference line (spec §3.5)."""
    rep, doc = ctx.rep, ctx.doc
    layouts = doc.get("layouts", [])
    ids = [l["id"] for l in layouts]
    for dup in {x for x in ids if ids.count(x) > 1}:
        rep.error("layouts", f"duplicate layout id '{dup}'", code="duplicate-layout-id")
    for i, lay in enumerate(layouts):
        p = f"layouts[{i}]"
        for k in ("include_meshes", "exclude_meshes"):
            for j, mid in enumerate(lay.get(k, [])):
                if mid not in ctx.meshes:
                    rep.error(f"{p}.{k}[{j}]", f"unknown mesh '{mid}'", code="unknown-mesh")
        if lay.get("direction") == "reverse" and "reference" not in lay and not (doc.get("reference") or {}).get("centerline") \
                and not ((doc.get("reference") or {}).get("opendrive") or {}).get("route"):
            rep.error(p, "a reverse layout without its own reference needs a base centerline or an OpenDRIVE route", code="a-reverse-layout-without-its")
        if "route" in lay:
            if "reference" in lay or lay.get("direction") == "reverse":
                rep.error(f"{p}.route", "a route is the layout's reference line: not together with reference or direction 'reverse'", code="a-route-is-the-layout")
            known = {r["id"]: r for r in doc.get("routes", [])}
            if lay["route"] not in known:
                rep.error(f"{p}.route", f"unknown route '{lay['route']}'", code="unknown-route")
                continue
            if sum(1 for pc in core.route_pieces(doc, known[lay["route"]]) if pc["line"] is not None and pc["length"] > 0) == 0:
                rep.error(f"{p}.route", f"route '{lay['route']}' has no usable step", code="route-has-no-usable-step")
                continue
        own_line = "reference" in lay or "route" in lay or lay.get("direction") == "reverse"
        if own_line and "timing" not in lay:
            rep.note(p, "own reference line but no timing: nothing timed in this layout", code="own-reference-line-but-no")
        ldoc = core.layout_document(doc, lay, merge_edges=False, ground="layout")
        lrep = PrefixReport(rep, f"{p}({lay['id']})")
        lctx = Ctx(ldoc, ctx.base_dir, lrep)
        lctx.mesh_names = ctx.mesh_names
        # reference problems of an inherited line were already reported for the base
        lctx.rep = lrep if "reference" in lay or "route" in lay else Report()
        check_reference(lctx)
        lctx.rep = lrep
        origin = check_timing(lctx)
        check_race(lctx, origin)
        check_edges(lctx)
        ctx.used_surfaces |= lctx.used_surfaces


def check_variants(ctx, path):
    """Each variant is an override of this very file and validates (spec §3.6)."""
    rep = ctx.rep
    variants = ctx.doc.get("variants", [])
    ids = [v["id"] for v in variants]
    for dup in {x for x in ids if ids.count(x) > 1}:
        rep.error("variants", f"duplicate variant id '{dup}'", code="duplicate-variant-id")
    for i, v in enumerate(variants):
        p = f"variants[{i}]"
        if "override" not in v:
            continue
        vpath = ctx.file(v["override"])
        if not vpath.is_file():
            rep.error(f"{p}.override", f"file not found: {v['override']}", code="file-not-found")
            continue
        raw = core.load_document(vpath)
        if not core.is_override(raw):
            rep.error(f"{p}.override", "not an STJ-OVERRIDE file", code="not-an-stj-override-file")
            continue
        base = (vpath.parent / str(raw["_metadata"].get("base", ""))).resolve()
        if path is not None and base != Path(path).resolve():
            rep.error(f"{p}.override", f"its base is {raw['_metadata'].get('base')}, not this file", code="its-base-is-not-this")
            continue
        sub = validate(vpath, check_variants=False)
        target = PrefixReport(rep, f"{p}({v['id']})")
        seen = set(rep.items)       # report only what the variant adds
        for (level, sp, msg), code in zip(sub.items, sub.codes):
            if sp != "(override)" and (level, sp, msg) not in seen:
                target.add(level, sp, msg, code)


def cross_check(doc, base_dir, rep, path=None, variants=True):
    ctx = Ctx(doc, base_dir, rep)
    check_metadata(ctx)
    check_reference(ctx)
    check_geometry(ctx)
    check_surfaces(ctx)
    origin = check_timing(ctx)
    check_race(ctx, origin)
    check_edges(ctx)
    check_markings(ctx)
    check_cameras(ctx)
    check_environment(ctx)
    check_scenery(ctx)
    check_terrain(ctx)
    check_ground(ctx)
    check_chainage(ctx)
    check_scan(ctx)
    check_cross_section(ctx)
    check_structures(ctx)
    check_places(ctx)
    check_position_refs(ctx)
    check_conformance(ctx)
    check_surface_quality(ctx)
    check_assets(ctx)
    check_layout_geometry(ctx)
    check_usd_layout_prims(ctx, path)
    check_baked_layers(ctx)
    check_collision_prims(ctx)
    check_background_prims(ctx)
    check_collision_sidedness(ctx)
    check_visual_materials(ctx)
    check_material_drives(ctx)
    check_surface_maps(ctx)
    check_mu(ctx)
    check_rbr_lessons(ctx)
    check_marshals(ctx)
    check_dynamic(ctx)
    check_worlds(ctx)
    check_presentation(ctx)
    check_version(ctx)
    check_usd(ctx, path)
    check_water(ctx)
    check_surfaces_v02(ctx)
    check_props(ctx)
    check_animated(ctx)
    check_audio(ctx)
    check_track_info(ctx)
    check_signals(ctx)
    check_v02_extras(ctx)
    check_layouts(ctx)
    check_unused_surfaces(ctx)
    if variants:
        check_variants(ctx, path)
    return ctx


# ── driver ───────────────────────────────────────────────────────────────────

def usdz_package_rules(path, rep):
    """OpenUSD's own package validators (allowed file types, encapsulation, alignment), when available."""
    try:
        from pxr import Usd, UsdValidation
    except ImportError:
        return
    vals = [v for v in UsdValidation.ValidationRegistry().GetOrLoadAllValidators()
            if v.GetMetadata().name.startswith("usdUtilsValidators:")]
    stage = Usd.Stage.Open(str(path))
    for err in UsdValidation.ValidationContext(vals).Validate(stage):
        level = rep.error if err.GetType() == UsdValidation.ValidationErrorType.Error else rep.warn
        level("(usdz)", f"{err.GetName()}: {err.GetMessage()}")


def validate(path, schema=None, check_variants=True):
    """Validate one file. Returns a Report. Variants listed in a base file are validated too."""
    rep = Report()
    path = Path(path)
    schema = schema or core.load_json(SCHEMA)
    try:
        raw = core.load_document(path)
    except (OSError, json.JSONDecodeError, core.StjLoadError) as e:
        rep.error("(file)", f"cannot load: {e}", code="cannot-load")
        return rep
    if path.suffix.lower() == ".usdz":
        usdz_package_rules(path, rep)
    if core.is_override(raw):
        before = len(rep.items)
        schema_errors(raw, core.load_json(OVERRIDE_SCHEMA), rep)
        if len(rep.items) > before:
            return rep
    try:
        doc, chain = core.resolve(path)
    except core.StjLoadError as e:
        rep.error("(file)", str(e), code="file-load-error")
        return rep
    if len(chain) > 1:
        rep.note("(override)", "resolved " + " <- ".join(p.name for p in chain), code="resolved")
    schema_errors(doc, schema, rep)
    if rep.count("ERROR") == 0:
        # base_dir: relative URIs in the merged document are those of the base file (spec §3.3)
        # an override's merged document carries its base's variants list; those are checked with the base
        # a USD file's document resolves URIs next to its layer (inside an unpacked .usdz, chain[0] is that layer)
        cross_check(doc, chain[0].parent, rep, path=chain[0], variants=check_variants and len(chain) == 1)
    return rep


def json_pointer(path):
    """Best-effort RFC 6901 JSON Pointer for a finding's dotted path (`roads[0].centerline` -> `/roads/0/centerline`).

    Labels in brackets such as `sector (s1)` are dropped, and the pointer stops at the first segment that is not a plain
    key or index, so a message about `(override)` or a free-text place gives the pointer of what it could place ('' = the
    whole document). The text in `path` stays exact; the pointer is for tools."""
    path = re.sub(r"\s*\([^)]*\)", "", path or "")
    parts = []
    for seg in path.replace("[", ".").replace("]", "").split("."):
        if not seg:
            continue
        if not re.fullmatch(r"[\w:\-]+", seg):
            break
        parts.append(seg.replace("~", "~0").replace("/", "~1"))
    return "".join("/" + q for q in parts)


def diagnostics(rep):
    """The findings of a report as a list of {severity, code, path, pointer, message}, in report order."""
    return [{"severity": level, "code": code, "path": path, "pointer": json_pointer(path), "message": msg}
            for (level, path, msg), code in zip(rep.items, rep.codes)]


def main(argv):
    if "-h" in argv or "--help" in argv or not argv:
        print(__doc__)
        return 0 if argv else 2
    strict = "--strict" in argv
    as_json = "--json" in argv
    schema_path = SCHEMA
    files = []
    it = iter(argv)
    for a in it:
        if a in ("--strict", "--json"):
            continue
        if a == "--schema":
            schema_path = Path(next(it))
            continue
        files.append(a)
    schema = core.load_json(schema_path)
    failed = False
    results = []
    for f in files:
        rep = validate(f, schema)
        e, w, n = rep.count("ERROR"), rep.count("WARN"), rep.count("NOTE")
        ok = e == 0 and (w == 0 or not strict)
        failed |= not ok
        if as_json:
            results.append({"file": f, "result": "PASS" if ok else "FAIL", "errors": e, "warnings": w, "notes": n,
                            "diagnostics": diagnostics(rep)})
            continue
        print(f"\nValidating: {f}")
        print("=" * 60)
        for level, path, msg in rep.items:
            print(f"  {level:<5}  {path}: {msg}")
        print(f"  {'PASS' if ok else 'FAIL'}  {e} error(s), {w} warning(s), {n} note(s)")
    if as_json:
        print(json.dumps(results if len(results) != 1 else results[0], indent=2, ensure_ascii=False))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
