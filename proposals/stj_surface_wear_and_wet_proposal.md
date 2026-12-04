# STJ proposal: tyre wear per surface, wet grip without a depth, and how to convert grip tables

Status: **adopted** 2026-12-04 as recommended (Q1 to Q4), into 0.4: spec §6.3, §6.4, §6.5, §6.7, schema, `stj_core.contact_grip`, validator, `docs/grip_conversion.md`. Source: reading the surface and tyre data of several games with the converters in mind. All numbers in this document are invented.

## 1. What the spec already covers

Grip per surface and per tyre class (`mf_scaling`, `by_tyre_class`, `reference_mu`, §6.3 to §6.5), the tyre's reference surface and the division by it (§6.2, §6.4), grip against water-film depth (`wet_response`, §6.4 step 4) and wetting and drying (§6.9). Nearly all the grip data found fits these.

## 2. What is left open

1. **Tyre wear per surface.** Several games give a wear factor per surface: a kerb or abrasive concrete wears a tyre faster than the road, wet grass slower. STJ has no field for it. The `wear` signal and `dynamic.wear` (§6.10) are the state of the *track* after N cars, not what a surface does to a tyre. Today a converter can only keep the number in `x_<engine>`.
2. **Wet grip given as one number.** Several games give a single "in the wet" factor per surface (or per tyre class and surface) with no water depth. `wet_response` is a curve over metres of film, so a converter that wants to write the number has to choose depths, and each one chooses differently.
3. **Two statements in the text.**
   - §6.7 and open question Q3 say that SVJ records no tread depth. It does: `construction.tread_depth_new`.
   - §6.5 says that RBR and rF2 organise grip as tyre-type × surface tables. For rF2 this has not been checked.
4. **No guidance for converting a grip table.** The fields exist, but nothing says what to divide by, what to do when a game does not distinguish tyres, or what to do with a value of unknown meaning. A surface factor that is left out reads as 1 (§6.4 step 3), so a converter that leaves a loose surface empty states that it grips like dry asphalt.

## 3. Proposal

### 3.1 `tyre_wear` on a surface

A new optional number on a surface and inside `by_tyre_class.<class>`:

| Field | Unit | Meaning |
|---|---|---|
| `tyre_wear` | factor ≥ 0 | Factor on the tyre's wear rate while the contact is on this surface, relative to STJ-REF. Absent is 1; 0 is no wear. |

- **Merge** (§6.3): a class value replaces the generic one, like `rolling_resistance`.
- **Blend** (§6.3 level 0): by weight; an entry without it counts as 1.
- **Use** (§6.4 step 5): an engine multiplies the wear rate of its own tyre model by it. An engine without tyre wear ignores it. It changes no force.
- **Name:** `tyre_wear`, not `wear`, which already means the state of the track.
- **Not covered:** how wear depends on temperature, slip or compound. That is the tyre's model.

```json
"kerb_example": {
  "class": "kerb",
  "mf_scaling": {"LMUX": 0.9, "LMUY": 0.9},
  "tyre_wear": 2.0,
  "by_tyre_class": {"wet": {"tyre_wear": 2.5}}
}
```

A `slick` tyre gets 2.0 and a `wet` tyre 2.5. On a contact that is 0.75 this kerb and 0.25 a surface without `tyre_wear`, the slick gets `0.75 · 2.0 + 0.25 · 1 = 1.75`.

### 3.2 One wet factor: a curve with one point at depth 0

No new field. Add to §6.7:

> A source that gives one wet factor and no depth writes it as a curve with the single point `[[0, f]]`. Since `wet_response(0)` is 1 by definition and the curve is clamped at its ends, this means: dry grip at `d = 0`, `f` at any depth above 0. A curve of this form states that no dependence on depth is known.

- `f` is **wet grip divided by dry grip on the same surface** (for a class value, of the same class), not by dry asphalt: step 4 multiplies on top of `mf_scaling`.
- A tyre that grips better wet than dry gives `f > 1` in its `by_tyre_class` block.
- The factor applies only where the effective film depth is above 0. A wet variant therefore has to set `water_depth` above the surfaces' storage depth (§6.9).
- `[[0, f]]` is already valid, passes the validator without a warning for `f` from 0 to 1.5, and `stj_core.contact_grip` evaluates it as described. Only the text is missing.

```json
"asphalt_example": {
  "class": "asphalt",
  "wet_response": [[0, 0.8]],
  "by_tyre_class": {"wet": {"wet_response": [[0, 0.95]]}}
}
```

What this loses: a game that blends gradually from dry to wet becomes a step, so a barely damp contact gets the full wet factor. The alternative is Q3.

### 3.3 Text corrections

- §6.7, hydroplaning: SVJ records inflation pressure and tread depth (`construction.tread_depth_new`). What remains open is on the STJ side: `wet_response` assumes a new tread. Update Q3 in `docs/open_questions.md` the same way.
- §6.5: "the way RBR and rF2 organise grip internally" becomes "the way RBR organises grip internally".

### 3.4 Guidance: converting a game's grip data

A short document, `docs/grip_conversion.md`, linked from §6.5. Guidance, not validator rules.

| The source has | The converter writes |
|---|---|
| A value per tyre type and surface | `by_tyre_class.<class>` = value on the surface / value of **the same tyre** on dry asphalt |
| A factor that it applies to the tyre data on dry asphalt too (not 1 there) | The same ratios, and on the tyre side `reference.surface` with the inverse of that factor, so that it is neither lost nor counted twice |
| One value per surface for every tyre | The generic fields only. No `by_tyre_class`: the source does not distinguish |
| Several tyres that fall in one class (compounds) | One of them for the class, named in a `_note`; all of them in `x_<engine>` |
| Several values whose difference is not understood | One in the STJ field, with a `_note`; all of them in `x_<engine>` |
| A value that is a default the source file leaves out | The value, marked `_est` |
| No value for a surface that clearly is not asphalt | An estimate marked `_est`, never an empty entry, which reads as dry asphalt |
| Wet grip as one number | §3.2 |
| A wear factor per surface | §3.1 |
| Peak friction only | `LMUX`, `LMUY`. `LKX`, `LKY` only where the source says how stiffness or peak slip change |

Example (invented): a game gives a gravel tyre 0.7 on dry asphalt and 1.0 on gravel, as factors on its tyre data.

- Track: asphalt has `by_tyre_class.gravel` 1 (it is the divisor); gravel has `1.0 / 0.7 = 1.4286`.
- Tyre: `reference.surface.mf_scaling` `LMUX = LMUY = 1 / 0.7 = 1.4286`.
- On gravel: `λ = 1.4286 / 1.4286 = 1`. On asphalt: `λ = 1 / 1.4286 = 0.7`. Both are the game's own factors.

## 4. What it would change

| Part | Change |
|---|---|
| Spec | §6.3 (field table, merge, blend), §6.4 step 5, §6.5, §6.7 |
| Schema | `tyre_wear` (number, minimum 0) in the surface and in `surface_tyre_override`. Both reject unknown keys, so an older validator reports it |
| `tools/stj_core.py` | `contact_grip` also returns the blended `tyre_wear` |
| `tools/stj_validate.py` | WARN above 10 |
| Tests | Merge, blend and default of `tyre_wear`; the one-point wet curve, dry and wet |
| Docs | `docs/grip_conversion.md`; Q3 |
| Version | Additive: into 0.4 while it is a draft (Q4) |

The Blender profile keeps a surface's library entry as a whole, so no change is expected there; it needs a round-trip test.

## 5. Decisions

| Q | Recommendation |
|---|---|
| Q1 | A `tyre_wear` field, or leave wear in `x_<engine>`? Recommended: the field. More than one source has the number and it means the same in each. |
| Q2 | Should the tyre's reference surface divide `tyre_wear`, as it divides grip? Recommended: no for now. `reference.surface` carries only `mf_scaling`, and published wear data seldom says which road it was measured on. |
| Q3 | Wet factor without a depth: the one-point curve (§3.2), or a ramp `[[0, 1], [d_full, f]]` with one `d_full` that the document declares? Recommended: the one-point curve. It adds no field and no invented number. The ramp is worth it only if a consumer needs the gradual transition. |
| Q4 | 0.4 or 0.5? Recommended: 0.4, still a draft. |

## 6. Not part of this proposal

- **Sliding friction apart from peak friction, and friction against sliding speed.** Each engine models it its own way; it stays in `x_<engine>` (`mu.sliding` is already carried, §6.5).
- **Compounds finer than the tyre classes** (soft, medium, hard of one class). It matters when cars and tracks of different origins are mixed; it needs its own proposal, with SVJ.
- **The grip numbers of any game.** A converter writes what it reads from the user's own installation.
