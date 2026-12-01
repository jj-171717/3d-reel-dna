# 3D-reel-DNA (free, MIT)

Realistic 3D short videos from a reference or a topic: realistic people and animals in real scanned environments, natural AI voices, captions, music, all free and offline.

A Claude skill that studies one short-form video you like and makes an **original** animated vertical video with the same rhythm, in **2D** (flat vector cartoon) or **3D** (low-poly toy diorama).

Pipeline: DNA report → topic & sourced script → storyboard & look → voice → render, captions, music, SFX, mix → MP4 + 3:4 cover + SRT + title/hashtags. Claude stops for your approval at each stage.

Everything runs locally and offline: Python 3.9+, numpy, Pillow, FFmpeg. No GPU, no Blender, no paid APIs. **Voices included**: Kokoro (Apache-2.0), 28 natural-sounding English voices that you can blend into new ones, plus Piper voices as a light fallback, all with licences that allow publishing. Dialogue scripts (`MIA: ...`) get a voice per character, pitch/speed/effects (robot, radio, phone, echo...), speaker-coloured captions and automatic lip flaps. Or use your own recording or ElevenLabs. Music and 21 sound effects are generated from code, so there's nothing to license.

**Realistic 3D explainers** (new): lab, dark-studio and space sets with procedural explainer objects (planet cutaways with labelled layers, atoms, molecules, DNA, cells, meshing gears, growing arrows and bar charts), your own `.glb/.obj/.fbx` models with exploded views, x-ray and hologram materials, crisp part callouts timed to the voice, and camera paths that zoom from wide to macro. See `references/explainer.md` and `examples/storyboard_explainer.json`.

**Fast renders**: `--quality fast` (the default) renders at half resolution with 8 denoised samples and 15 frames per second: about 3-5 s per frame on a 4-core CPU, so a 30 s short takes about half an hour instead of a day. `draft` is twice as fast again for checking timing, `final` is the sharpest. `--gpu` is faster still.

**Voices and sound**: OpenVoice V2 (MIT) speaks every line, giving each character its own timbre (from a Kokoro voice or your own sample) in US, British, Australian or Indian English and 5 more languages. [earshot](https://github.com/Leonxlnx/earshot) (MIT) listens to the voiceover and the final mix and says what to fix, and makes any sound effect you describe. [Openverse](https://openverse.org) supplies openly licensed music and real recordings, with the credit lines written for you.

**Model library**: `library/` is a shared gallery of realistic models made with the skill (Earth cutaway, cell, DNA, atom, water molecule, machined gear so far), each as `.blend` + `.glb` + preview. Use one with `"lib": "<slug>"` in a storyboard, add yours with `scripts/library.py export` and a pull request. See the [model library gallery](library/README.md). Contributions welcome: see [Add your model](library/README.md#add-your-model).

## Install
- **Claude Code**: `git clone https://github.com/jj-171717/3d-reel-dna ~/.claude/skills/3d-reel-dna` (or clone into `.claude/skills/3d-reel-dna/` in a project). Then ask Claude for a video, e.g. "make a realistic 3D explainer about what's inside the Earth".
- **Claude app**: zip the folder and upload it in Settings → Capabilities → Skills.
- Then: `python -m pip install numpy pillow kokoro-onnx piper-tts` and install FFmpeg. For realistic voices and listening run `python scripts/setup_voices.py` once (OpenVoice V2 + MeloTTS, MIT; earshot, MIT). Install [Blender](https://www.blender.org/download/) 4.2+ (free), then run `python scripts/setup_realism.py` once: it installs MPFB (MakeHuman for Blender) and the CC0 MakeHuman/Poly Haven assets for the realistic default look. `python scripts/check_env.py` tells you what's missing.

## Try it without a reference
```
cd scripts
python render3d.py ../examples/storyboard_3d.json demo3d.mp4 --cover 1.0
python music.py music.wav --seconds 6
python mix.py demo3d.mp4 ../examples/storyboard_3d.json demo3d_final.mp4 --music music.wav
# realistic 3D explainer in Blender (still first, then the video):
python render_blender.py ../examples/storyboard_explainer.json still.png --frame 5 --quality draft
python render_blender.py ../examples/storyboard_explainer.json explainer.mp4 --frames-dir frames/   # --quality fast: ~30 min on a 4-core CPU
```

## Scripts
| script | does |
|---|---|
| probe.py | analyzes a reference: cuts, shot lengths, loudness, onsets, BPM, contact sheets |
| align.py | word-level caption timing from a voiceover (or estimated from text) |
| voices.py | list, download and audition the free voice library |
| tts.py | narrator or multi-character voiceover with effects + word timings |
| render2d.py / render3d.py | storyboard JSON → MP4 (with captions and a cover) |
| render_blender.py | the same storyboard rendered in Blender: SSS skin, glossy eyes, CC0 textures/rocks, DOF, caustics, explainer objects and labels |
| ensure_ready.py | installs everything; falls back to the `bpy` wheel from PyPI (`bpy_blender.py`) when blender.org is blocked |
| assets.py | fetch CC0 Poly Haven textures, HDRIs and scanned models |
| library.py | the shared model library: list, search, use, export your models, validate |
| music.py | original procedural music bed (5 moods) |
| sfx.py | 21 synthesized sound effects |
| hear.py | earshot: hears the voiceover and final mix and lists fixes; makes sound effects from a description |
| openverse.py | openly licensed music and sound effects from Openverse, with credit lines |
| mix.py | voice + ducked music + SFX → final MP4 |
| srt.py | captions file from word timings |
| check_env.py | dependency check |

Use it to learn a reference's formula, not to copy its content.
