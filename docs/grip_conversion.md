# Converting a game's grip data to STJ

Guidance for converters, not validator rules. The fields are in spec §6.2 to §6.7; the decisions are in `proposals/stj_surface_wear_and_wet_proposal.md`. All numbers here are invented.

## One thing to remember

A surface factor that is left out reads as 1 (§6.4 step 3), and 1 is dry asphalt. A converter that leaves a loose surface empty states that it grips like asphalt.

## What to write

| The source has | The converter writes |
|---|---|
| A value per tyre type and surface | `by_tyre_class.<class>` = value on the surface / value of **the same tyre** on dry asphalt |
| A factor that it applies to the tyre data on dry asphalt too (not 1 there) | The same ratios, and on the tyre side `reference.surface` with the inverse of that factor, so that it is neither lost nor counted twice |
| Absolute μ per tyre type and surface | `surfaces.reference_mu` and `by_tyre_class.<class>.mu` (§6.5) |
| One value per surface for every tyre | The generic fields only. No `by_tyre_class`: the source does not distinguish |
| Several tyres that fall in one class (compounds) | One of them for the class, named in a `_note`; all of them in `x_<engine>` |
| Several values whose difference is not understood | One in the STJ field, with a `_note`; all of them in `x_<engine>` |
| A value that is a default the source file leaves out | The value, marked `_est` |
| No value for a surface that clearly is not asphalt | An estimate marked `_est`, never an empty entry |
| Peak friction only | `LMUX`, `LMUY`. `LKX`, `LKY` only where the source says how stiffness or peak slip change |
| One wet factor, no depth | `wet_response: [[0, f]]`, with `f` = wet / dry on the same surface and, for a class, of the same class (§6.7) |
| A wear factor per surface | `tyre_wear`, relative to the source's dry asphalt (§6.3) |

## Example: a factor that is not 1 on asphalt

A game gives a gravel tyre 0.7 on dry asphalt and 1.0 on gravel, as factors on its tyre data.

- Track: asphalt has `by_tyre_class.gravel` 1 (it is the divisor); gravel has `1.0 / 0.7 = 1.4286`.
- Tyre: `reference.surface` with `mf_scaling` `LMUX = LMUY = 1 / 0.7 = 1.4286`.
- On gravel: `λ = 1.4286 / 1.4286 = 1`. On asphalt: `λ = 1 / 1.4286 = 0.7`. Both are the game's own factors.

## Check the result

`stj_core.contact_grip` gives the factors a tyre gets on a surface, dry or wet, and its `tyre_wear`. For a source with a table, evaluate each tyre class on each surface, multiply by the factor the source applies on dry asphalt, and compare with the table.
