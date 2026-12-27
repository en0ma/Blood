# Lighting design (M36, #275)

Editable light groups with key/fill/rim/practical/ambient roles,
colour temperature, exposure zones, receiver and shadow links by
stable object ID, geographic sky and IES photometry. External
agents own creative choices; the engine measures. Nothing here
moves geometry or changes the shot.

## Operations (all read-only, reader role allowed)

- `lighting.design` — validate/normalize a design document:
  groups (≤16), lights (≤64) with name/group/role/kind
  (`point|directional|spot|sun`), position/direction transform,
  intensity with explicit unit (`candela` for point/spot,
  `lux|unitless` illuminance for directional/sun), colour
  temperature 1000–40000 K (Planckian fit to linear RGB, tint
  multiplied), spot inner/outer cone, `receiver_links` /
  `shadow_links` stable-ID sets, optional IES profile, optional
  geographic `sun` object. Returns the normalized design with
  linear colours, resolved sun altitude/azimuth (below-horizon
  flagged, not hidden), IES profile digests and a design digest.
  Invalid input rejects atomically; the shot is unchanged.
- `lighting.evaluate` — per-group linear passes at tracked
  receiver surfaces (`{name, region, object, point, normal,
  albedo}`, ≤512) with shared analytical sampling: inverse-square
  falloff, cosine, spot-cone smoothstep, IES lobe, receiver-link
  gating and selective shadow isolation against declared occluder
  spheres (only `shadow_links` IDs cast when declared; otherwise
  all occluders cast; a receiver never shadows itself). Reports
  per-receiver totals/group passes, exposure-zone histogram in
  stops vs `clip_level`, key-to-fill ratio + stops per region
  (undefined with reason when fill is zero), and clipped/unlit
  receiver names.
- `lighting.compare` — relight identical tracked geometry under
  two briefs/takes: per-surface drift in stops (undefined when a
  surface is unlit under one brief), max drift, incompatible IES
  profile swaps (same light name, different digest), and a
  geometry digest proving nothing moved.

## Photometry and sky

IES tables validate before any emitter exists: vertical angles
ascending in 0–180°, horizontal ascending in 0–360° with declared
symmetry (`none|bilateral|quadrant|axial`, range-checked), candela
grid matching, finite non-negative, positive peak. Sampling is
bilinear with symmetry folding, normalized to peak 1; the raw
peak and an FNV-1a profile digest travel with the design.

Solar position uses the NOAA approximation (fractional year,
equation of time, declination, hour angle) from latitude,
longitude, day of year, UTC hours, UTC offset and a north-axis
rotation. World convention: +Y up, north −Z, east +X before the
north rotation. Sun lights emit along −direction-to-sun.

## Limitations

- Receivers are tracked sample surfaces, not a full-frame render;
  per-group passes are analytical direct light only (no GI bounce,
  no area-light LTC, occluders are spheres). Full-frame group
  passes in `render.image` remain future work.
- Animation of light parameters rides the existing animation
  channels (#109); this slice measures takes via `lighting.compare`
  rather than adding light channels.
- No independent visual review or dedicated-hardware timing yet;
  no acceptance checkbox closes on this slice (Refs #275).


