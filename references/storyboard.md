# Storyboard format (shared by render2d.py and render3d.py)

```json
{
  "fps": 30, "width": 1080, "height": 1920,
  "auto_sfx": true,
  "cast": {"narrator": {"voice": "narrator", "speed": 1.05}},
  "captions": {"enabled": true, "y": 0.70, "size": 0.085, "color": "#FFFFFF",
               "highlight": "#FFD23F", "uppercase": true, "max_words": 3,
               "speaker_colors": {"mia": "#8EECF5"}},
  "scenes": [ { ...scene... }, ... ]
}
```

## Scene

| key | meaning |
|---|---|
| `dur` | seconds |
| `bg` | `"#hex"` or `["#top", "#bottom"]` gradient |
| `camera` | `{"move": ..., "amount": ..., "ease": "in_out\|in\|out\|linear\|back"}`; see camera.md |
| `transition` | how this scene starts: `cut` (default), `flash`, `whip`, `zoom` (punch-in), `fade` |
| `sfx` | `["whoosh", {"name": "pop", "at": 0.8, "gain": 0.7}]`, `at` = seconds into the scene |
| `actors` | list, drawn in `z` order in 2D, depth order in 3D |
| 2D only: `ground` | `{"y": 0.78, "color": "#3A3A55"}` |
| 3D only: `floor` | `{"color": "#hex", "color2": "#hex", "size": 24, "tiles": 16}` or `null` |
| 3D only: `fog`, `fog_color`, `ambient`, `light_dir` | `[near, far]` metres; 0-1; `[x, y, z]` |

## Actor types

All actors take: `id`, `start`/`end` (seconds into the scene), `anim`, `speed`, `to` + `ease` + `move_dur` (move from `pos` to `to`), `enter: "pop"`.

`anim` values: `idle`, `bounce`, `jump`, `float`, `spin`, `pop`, `shake`, `walk`, `wave` (characters).

### character
```json
{"type": "character", "id": "mia", "pos": [0.5, 0.75], "color": "#219EBC", "skin": "#FFD7B5",
 "hair": "#3D2C2E", "expr": "happy", "anim": "idle", "face": "right", "talking": true,
 "arms": "up|hips", "look": [0.3, 0], "say": "No way!", "scale": 1.0,
 "voice": {"voice": "cast_us", "speaker": 220, "speed": 1.1, "pitch": 0, "fx": "none"}}
```
- `expr`: `happy`, `sad`, `worried`, `angry`, `shock`, `smirk`, `neutral`.
- 2D: `pos` = feet position in frame fractions (x 0-1, y 0-1). `say` draws a speech bubble. `look` moves the pupils.
- 3D: `pos` = `[x, z]` in metres on the floor (x right, z toward the camera). `face`: `left|right|back` or degrees. Optional `y` lifts it. `"body": "octopus"` swaps the humanoid for an octopus (mantle, big eyes, eight waving tentacles; same `expr`, `talking`, `voice`).
- Keep the same `id`, colours and hair across scenes so viewers recognise the cast.
- `voice`: used by tts.py for lines tagged with this `id` (see voices.md). While that voice is heard, the mouth animates automatically (`talking` forces it on/off).

### prop
- 2D `shape`: `circle`, `rect` (`aspect`), `star`, `heart`, `arrow` (`rot` degrees), `bubble` (`text`), `image` (`src` PNG path). `size` is a fraction of frame width. `label` writes text on it.
- 3D `shape`: `box` (`dims` [w,h,d]), `sphere`, `cylinder`, `cone`, `torus`, `coin`, `tree`, `house` (`roof`). `size` in metres, `rot` degrees or `[x, y, z]`, `y` lifts it, `shadow: false` removes the blob shadow.

- Blender only, explainer objects: `planet`, `atom`, `molecule`, `dna`, `cell`, `gear`, `arrow`, `bars`, `model` (see explainer.md). `anim` also takes `reveal`, `hover`, `turntable`, `orbit`; `enter: "grow"`, `exit: "pop"`.

### label (Blender only: callout pointing at a part)
```json
{"type": "label", "text": "Nucleus", "target": "atom", "at": [0, 0, 0], "start": 0.8, "offset": [0.12, -0.05]}
```
`target` is an actor id or `[x, y, z]`; props with `"labels": true` make these automatically. Camera extras: `"focus": "<actor id>"`, `"move": "path"` with `"keys"`.

### text (screen-space overlay, both styles)
```json
{"type": "text", "text": "DID YOU KNOW?", "pos": [0.5, 0.15], "size": 0.08,
 "color": "#FFFFFF", "stroke": "#000000", "box": "#E63946", "anim": "pop|fade|slide|type|pulse",
 "count": [0, 9999], "count_dur": 1.2}
```
With `count`, `{n}` in `text` becomes an animated counter.

## Tips
- One idea per scene; 1.2-3 s per scene is typical for shorts. Match the reference's average shot length from probe.json.
- Keep text and faces between y = 0.12 and 0.78 (platform UI covers the rest).
- Captions sit at `captions.y`; don't put text actors there.
- Check stills with `--frame T` before rendering the whole video.
