# Sound design

Three sources, all free to publish:
- **Built in** (`sfx.py`, `music.py`): generated, nothing to license or credit.
- **earshot** (`hear.py sfx "a door creaking open" door.wav`, or `{"earshot": "a door creaking open", "at": 1.0}` in a scene's `sfx`): 922 sound designs (foley, interface, ambience, film whooshes and hits) rendered fresh by code, offline; yours to use, no credit. Use it for anything the built-in list lacks, e.g. "a heavy metal gear clunk", "bubbles rising underwater", "a campfire" (`--dur 20` for beds).
- **Openverse** (`openverse.py`): real recordings and music under Creative Commons / public domain. Searches default to licences that allow commercial use and editing. `openverse.py search "thunder" --kind sfx --max-sec 15` lists candidates; `get <id> thunder.wav` downloads one; `pick "calm piano" music.wav --kind music --min-sec 30` does both. Each download adds a line to `credits.txt`: paste it into the description (needed for CC BY / BY-SA).

**Check the mix by ear:** `python scripts/hear.py mix final.mp4` (earshot) reports integrated loudness (aim -16 to -13 LUFS), true peak (keep it under -1 dBTP), clipping and long silences, and lists fixes.

## Levels (mix.py defaults)
- Voice: normalised to about -1 dBFS peak. It always wins.
- Music: `--music-db -20`, ducked another 9 dB under speech (`--duck-db`). Without a voice, use `--music-db -12`.
- SFX: `--sfx-db -9`; per-event `gain` 0.4-1.0. Files (`"file"`) and earshot effects are normalised first, so the same gains apply.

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
