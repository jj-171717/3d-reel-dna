# Sound design

All sound is generated (`sfx.py`, `music.py`), so there's nothing to license.

## Levels (mix.py defaults)
- Voice: normalised to about -1 dBFS peak. It always wins.
- Music: `--music-db -20`, ducked another 9 dB under speech (`--duck-db`). Without a voice, use `--music-db -12`.
- SFX: `--sfx-db -9`; per-event `gain` 0.4-1.0.

## Which effect where
| moment | sfx |
|---|---|
| cut to a new point | `whoosh`, `swoosh_down` |
| text or icon appears | `pop`, `bubble`, `click` |
| big reveal / number | `impact`, `boom`, `ding` |
| build-up before payoff | `riser` (start it 1.5 s before), `drumroll` |
| correct / win | `success`, `chime`, `cash` |
| wrong / myth | `buzz_wrong`, `record_scratch` |
| glitchy / techy | `glitch`, `typing`, `tick` |
| tension | `heartbeat` |
| comedy beat | `laugh_boing` |

Use 1 effect every 1-3 s at most; more turns into noise. Let the payoff breathe: drop the music for 0.5 s before it.

## Music mood
| reference feel | `--mood` | bpm |
|---|---|---|
| hype facts, lists | `upbeat` | 110-125 |
| storytime, cosy | `chill` | 80-90 |
| suspense, true-crime-lite | `tense` | 95-105 |
| weird facts, space, mystery | `mystery` | 85-95 |
| motivation, big reveal | `epic` | 120-130 |
Match the reference's `bpm_guess` with `--bpm` when it sounds right. Change `--seed` for a different tune.
