# Camera grammar → storyboard moves

| effect in the reference | 2D `camera.move` | 3D `camera.move` | typical `amount` |
|---|---|---|---|
| slow tension build | `push_in` | `push_in` | 2D 0.1-0.25, 3D 0.2-0.4 |
| reveal / context | `pull_out` | `pull_out`, `crane_up` | same |
| emphasis on a word | `snap_zoom` (`at` s) | `snap_zoom` (`at` s) | 0.3-0.6 |
| travel / list progression | `pan_left` / `pan_right` | `truck_left` / `truck_right` | 0.1-0.3 |
| reveal something tall | `tilt_up` / `tilt_down` | `crane_up` / `crane_down` | 0.1-0.3 |
| chaos, impact, panic | `shake` (or `"shake": 0.3` with any move) | same | 0.2-0.5 |
| hero moment, product spin | (n/a) | `orbit` (±60°), `orbit_full` | 0.3-1.0 |
| dread / realisation | (n/a) | `dolly_zoom` | 0.3-0.5 |
| power / small-vs-big | (n/a) | `low_angle`, `top_down` | (n/a) |
| calm filler | `drift`, `static` | `drift`, `static` | (n/a) |

3D camera extras: `target` [x,y,z], `dist` (default 6 m), `height` (1.6), `yaw` degrees, `fov` (40).
2D extras: `zoom` (base zoom), `center` [x,y].

## Transitions
- `cut`: default. Fast shorts are mostly cuts.
- `zoom` (punch-in): start of a new point; pairs with the `impact` SFX.
- `whip`: topic change; pairs with `whoosh`.
- `flash`: reveal or "snap"; pairs with `camera_shutter` or `ding`.
- `fade`: endings, time skips. Rare in shorts.

## Pacing rules of thumb
- Hook scenes: 0.8-1.5 s. Body: 1.5-3 s. Payoff: hold 2-3 s so it lands.
- Change *something* at least every 2 s: a cut, a camera move, a text pop or an expression change.
- Mirror the reference's `cuts_per_10s` within ±25%.
