# Voices

Three free offline engines, best first:

- **Chatterbox (default when installed, most realistic)**: Resemble AI, MIT licence. Natural, emotional delivery. `python scripts/setup_voices.py` installs it in its own environment. Cast options: `"voice"` (Kokoro id used to make the voice sample), or `"ref": "my_sample.wav"` (6-10 s of a voice you have the rights to; never clone a real person without their consent), `"emotion"` 0.3-0.9, `"cfg"` 0.3-0.5 (lower = slower, more deliberate), `"speed"`. About 4x real time on a laptop CPU, much faster on a GPU. Output carries Resemble's inaudible Perth watermark.

- **Kokoro-82M (voice samples for Chatterbox; also a fast fallback engine)**: natural, expressive neural voices. The model and voices are Apache-2.0, so publishing and monetising are fine and no credit is needed. Install: `python -m pip install kokoro-onnx`. The model (about 310 MB) and voices download on first use. About 0.5 s of CPU per second of speech.
- **Piper (fallback)**: smaller and faster, more robotic. `python -m pip install piper-tts`.

## Kokoro voices
| id | accent | best for |
|---|---|---|
| af_heart | US | warm, the most human; default narrator |
| am_michael | US | warm, trustworthy male narrator |
| af_bella | US | energetic, expressive; hype and comedy |
| af_nicole | US | soft and close; calm explainers |
| af_sky | US | young and bright; characters |
| am_puck | US | playful, cartoonish; comic sidekick |
| am_fenrir | US | deep and punchy; drama, trailers |
| am_onyx | US | low and serious; mystery |
| bf_emma | UK | refined British narrator |
| bm_george | UK | classic British documentary voice |
| bm_lewis | UK | deep British |
Plus af_sarah, af_nova, af_aoede, af_kore, af_jessica, af_river, af_alloy, am_echo, am_eric, am_liam, am_adam, am_santa, bf_isabella, bf_alice, bf_lily, bm_fable and bm_daniel, and voices in Spanish, French, Hindi, Italian, Japanese, Portuguese and Mandarin (`voices.py list`).

**Blends** make a voice nobody else has: `"af_sky*0.7+af_bella*0.3"`, `"am_michael*0.6+am_puck*0.4"`. Use one blend per character and keep it for the series.

## Piper voices (fallback, publishable)
Every curated voice has a public domain, CC0, CC BY, CC BY-SA or Apache-2.0 dataset licence, so the audio can go in videos that are published and monetised. CC BY/BY-SA voices (alba, northern, cast_us, cast_uk) need a credit line in the video description, e.g. `Voice: Piper "alba" (CSTR, CC BY 4.0)`.

| name | accent | pitch | best for |
|---|---|---|---|
| narrator | US | higher | clear, calm narrator; explainers |
| kristin | US | mid | warm storyteller |
| kathleen | US | higher | bright, casual tips |
| joe | US | lower | friendly, comedy, hype |
| bryce | US | lower | confident, reveals |
| john | US | lower | audiobook, history, mystery |
| norman | US | lower | deep, serious, drama |
| sam | US | mid | gender-neutral |
| cori | UK | higher | documentary |
| alba | Scottish | higher | characters, travel |
| northern | Northern English | lower | characters, comedy |
| cast_us | US | 904 speakers | a whole cast: lower 132, 22, 594, 484; higher 220, 154, 748, 440 |
| cast_uk | British Isles | 109 speakers | lower 76, 32, 20, 24; higher 30, 42, 8, 18 |

`python scripts/voices.py list` shows these plus what's downloaded. `voices.py list --all` lists all 188 Piper voices in ~40 languages. **Check each non-curated voice's MODEL_CARD**: some (ryan, lessac, hfc_*) are non-commercial.

## Auditioning
`python scripts/voices.py samples auditions/` writes one sample per voice. Play them for the user, or describe them from the table, and let them pick. `voices.py sample cast_us --speaker 440 --text "..."` tries one speaker.

## Casting a dialogue
Script lines tagged `NAME:` are spoken by that character; untagged lines go to the narrator. Assign voices in the storyboard, either on the character or in a top-level `cast`:
```json
"cast": {"narrator": {"voice": "narrator"}},
...
{"type": "character", "id": "mia", "voice": {"voice": "cast_us", "speaker": 220, "pitch": 1}}
```
The `NAME:` tag must match the character `id` (case-insensitive). Then the character's mouth moves while its voice is heard, and its captions can use `captions.speaker_colors`.

Uncast speakers get contrasting voices automatically; tts.py prints the choice. Copy it into the storyboard to keep the voice the same in later videos.

## Shaping a voice
| key | range | use |
|---|---|---|
| `speed` | 0.7-1.4 | 1.1-1.2 suits hype shorts; 0.9 suits suspense |
| `pitch` | -6 to +6 semitones | +4 to +6 for a small creature, -3 to -5 for a giant |
| `fx` | `robot`, `radio`, `phone`, `echo`, `cave`, `megaphone` | robots, flashbacks, phone calls, inner voice, announcer |

Narrator options on the command line: `--voice`, `--speaker`, `--speed`, `--pitch`, `--fx`.

## Other voice sources
- The user's own recording: best for authenticity. Run `align.py script.txt words.json --audio rec.wav` for captions.
- The user's ElevenLabs, if connected to Claude: generate per line, then align as above.
- Without Piper, tts.py falls back to macOS `say`, Windows System.Speech or espeak-ng. These have one voice, so characters are told apart by pitch.
