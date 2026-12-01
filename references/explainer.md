# Realistic 3D explainers (Blender)

Use this when the video explains **how something works or what something is made of**: science, tech, the body, space, money, machines, "what's inside X". Everything below renders with `render_blender.py` and works offline (procedural models, no downloads), so it also runs on machines where Poly Haven or MPFB can't be fetched.

Start from `examples/storyboard_explainer.json` (Earth's layers, a water molecule, an atom, a bar chart, gears, DNA and a cell).

## The explainer formula

| beat | time | what's on screen |
|---|---|---|
| Hook question | 0-1.5 s | the whole object, big and beautiful, camera pushing in, one question as text ("What's inside Earth?") |
| Everyday anchor | 1.5-5 s | something familiar at human scale (a presenter, a kitchen object, a city) so the viewer has a size reference |
| Zoom in | 5-8 s | `"move": "path"` from wide to close, or a `zoom` transition to the next scale level (planet → layer, body → cell → DNA) |
| Mechanism, 2-4 steps | 8-40 s | one step per scene: cutaway, exploded view, arrows for flow, gears turning, bars growing. Label only what the voice names in that line |
| "So that's why" payoff | 70-85 % | the opening object again, now understood (same camera as the hook, reversed move) |
| Loop | last 2 s | last line leads back into the hook |

Rules that make explainers clear:
- **One new label per line of voice.** Labels appear when the narrator says the word (set `start`, or `label_delay` / `label_stagger` for auto labels). 1-3 words each, max 4 on screen.
- **Colour means something.** Pick one colour per concept (hot = orange, oxygen = red, data = blue) and keep it across scenes.
- **Show scale changes.** Cut from wide to close with `transition: "zoom"` or a camera path. Say the scale out loud ("a million times smaller").
- **Move only what matters.** Let the object hover or turn slowly (`anim: "hover"`, `"turntable"`) and let the one moving part (gear, electron, arrow, exploded part) carry the eye.
- **Facts need sources** (see script.md). Physical numbers on screen (temperatures, sizes) must come from the sources list.
- **Realistic, not cartoon:** keep the default materials, `lab`/`dark`/`space` sets, depth of field (`"fstop": 2.8`, lower for macro shots) and soft studio light. Use stylised looks only if the user asks.

## Sets (`"env"` on a scene)

| env | look | use for |
|---|---|---|
| `lab` | white seamless infinity cove, soft three-point light | products, molecules, charts, anatomy: the clean "museum" look |
| `dark` | black cove, rim light, soft top light; `"rim_color"`, `"accent"` (second coloured light) | tech, machines, dramatic reveals, atoms |
| `space` | stars and nebula (`bg` colours tint it), one hard sun | planets, the Moon, the Sun, satellites |
| `studio`, `outdoor`, `underwater` | existing sets | people and animals in a place |

`"floor": {"color": "#hex"}` recolours the cove. Characters (realistic MPFB presenters, animals) work in every set.

Realism built in: the `lab` and `dark` sets put soft "softbox" panels in the environment so metal, glass and glossy surfaces show real studio reflections, and hard-surface materials (plastic, metal, steel, copper, chrome, ceramic, rubber) get subtle roughness variation and micro bumps, like real objects. Add `"realism": "stylized"` at the top of the storyboard to turn that off.

## Explainer objects (prop `"shape"`)

All take the usual prop keys (`pos`, `y`, `size`, `anim`, `start`/`end`, `enter`, `exit`). `"labels": true` adds callouts on the named parts automatically (staggered by `label_stagger`, default 0.35 s, after `label_delay`, default 0.6 s).

| shape | keys | auto labels |
|---|---|---|
| `planet` | `"planet": "earth" \| "mars" \| "moon" \| "sun" \| "jupiter"`, `"cutaway": true` (wedge removed, layers inside), `"layers": [["Crust", 1.0, "#hex"], ["Mantle", 0.86, "#hex"], ...]` for other bodies, `"spin"` deg/s, `"tilt"`, `"cut_yaw"`, `"glow"` (inner heat), `"clouds"`, `"atmosphere"` | layer names (or the planet name) |
| `atom` | `"electrons"`, `"protons"`, `"neutrons"`, `"speed"` | Nucleus, Electron |
| `molecule` | `"preset": "h2o" \| "co2" \| "o2" \| "ch4" \| "nh3" \| "c2h5oh"` or `"atoms": [["O", x, y, z], ["H", ...]]` in ångström (bonds found automatically, CPK colours), `"spin"` | one per element (Oxygen, Hydrogen, ...) |
| `dna` | molecular look: sugar and phosphate beads on two strands, paired base slabs. `"turns"`, `"base_colors"` [A, T, G, C], `"color"` (phosphate), `"spin"`, `"style": "ribbon"` for smooth tubes | backbone, base pair |
| `cell` | textured, slightly lumpy membrane with subsurface scattering, granular cytoplasm with ribosomes and vesicles, nucleus with chromatin and envelope, mitochondria with cristae. `"cutaway"` (default true), `"mitochondria"`, `"color"`, `"seed"` | Nucleus, Mitochondrion, Membrane |
| `gear` | machined spur gear: tapered teeth, chamfered edges, lightening holes (`"holes": false` to skip), hub boss with bore and keyway, brushed steel. `"teeth"`, `"rpm"`, `"dir": -1` (meshing partner), `"phase"` deg, `"material"` | (use label actors) |
| `arrow` | `"dir": [x, y, z]`, `"grow_dur"`, `"color"`, `"glow"`; length = `size` | |
| `bars` | `"values"`, `"labels": ["2010", ...]` (tags above bars), `"colors"`, `"grow_dur"`, `"stagger"` | the `labels` list |
| `model` | the user's own file: `"src": "engine.glb"` (.glb .gltf .obj .fbx .stl .ply, path relative to the storyboard), `"explode": {"at": 1.0, "dur": 1.2, "amount": 0.6, "back": 3.5}`, `"highlight": ["piston"]` (named parts glow), `"material": "xray" \| "hologram"`, `"labels": true` (part names) | mesh names |

Meshing gears: keep `rpm × teeth` equal (`18 × 12 = 12 × 18`), give the second `"dir": -1` and half a tooth of `"phase"` (180 / teeth).

New materials for any prop: `xray` (see-through glowing edges), `hologram` (x-ray + scanlines), `ceramic`, `rubber`, `chrome`, besides `plastic`, `metal`, `copper`, `glass`, `gem`, `organic`, `emissive`.

**Other objects** (a heart, an engine, a phone): ask the user for a model or use a CC0 one they choose (Poly Haven, Smithsonian 3D, NASA 3D Resources: check the licence) with `"shape": "model"`. If nothing exists, build it from primitives (`sphere`, `cylinder`, `box`, `torus`) with realistic materials, or add a `build_<thing>(root, a)` to `blender_scene.py` next to the others and register it in `EXPLAINER_PROPS`.

## Labels and callouts

Explicit callout (screen-space tag with a leader line and a dot on the part, drawn crisp at full resolution and kept inside the safe area):
```json
{"type": "label", "text": "Outer core", "target": "earth", "at": [0.3, 0.2, 0.4], "start": 1.2, "end": 3.5,
 "offset": [0.12, -0.05], "accent": "#FFD23F", "size": 0.042}
```
- `target`: an actor id (anchor = its centre, plus `at` in metres) or a point `[x, y, z]`.
- `offset`: where the tag sits relative to the dot, in frame-width fractions. Leave it out to push the tag away from the object's centre.
- Style keys (`color`, `box` as `#RRGGBBAA`, `accent`, `size`) also work in `"label_style"` on a prop with `"labels": true`.
- Tags on the same side are spread apart automatically so they don't overlap.

Labels are a `render_blender.py` feature. `render2d.py` / `render3d.py` skip them.

## Camera for explainers

- `"focus": "earth"`: aim at an actor (follows it if it moves). Works with every move.
- `"move": "path"` with `"keys"`: a smooth camera move through poses, e.g. macro push from wide to close:
  ```json
  "camera": {"move": "path", "focus": "cell", "keys": [
    {"at": 0.0, "dist": 6, "yaw": -30, "height": 2.5},
    {"at": 2.5, "dist": 2.2, "yaw": 15, "height": 1.2, "fov": 30}]}
  ```
  Each key may set `target` or `focus`, `dist`, `height`, `yaw`, `fov`; values carry over from the previous key.
- Big objects need distance: frame height ≈ `2 × dist × tan(fov/2)`; at `fov` 40 that's 0.73 × dist. Keep the object at 50-70 % of the frame width (9:16 is narrow).
- Close-ups: lower `"fstop"` (1.4-2) for a macro-lens feel.

## Prop animation helpers

`anim`: `reveal` (grows in over `reveal_dur`), `hover` (gentle bob and turn), `turntable` (slow spin), `orbit` (circles `center` [x, z] every `period` s: moons, satellites). `enter: "grow"`, `exit: "pop"` (shrinks away at `end`).

## Checklist before the full render

1. Stills at the moment each label appears: `--frame T --quality draft`. Labels readable and not covering the subject? Object fully in frame?
2. Every label word is spoken in that scene's voice line.
3. Numbers on screen match the sources.
4. Glass/x-ray/cell scenes are the noisiest: if they sparkle, add `--samples 16` (or use `--quality final`).
