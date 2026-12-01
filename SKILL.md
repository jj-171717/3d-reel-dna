---
name: 3d-reel-dna
description: "Use when the user wants a short vertical video (TikTok, Reel, YouTube Short, explainer reel, fun-fact video, animated or 3D short), wants a video like a reference clip they share, wants a talking character (person or animal) to explain something, wants a realistic 3D explainer (how something works or what's inside it: science, space, the body, machines, data), or asks why a short works. Covers realistic 3D people, animals, underwater, outdoor, lab and space scenes, explainer objects with labelled cutaways, AI voiceover, captions, music, cover and hashtags; also stylised 3D and 2D on request. Free and offline: Blender, Python, FFmpeg."
---

# 3D-reel-DNA: one reference in, your own realistic 3D (or 2D) short out

You learn the **formula** of a reference video (rhythm, structure, hook, camera grammar, sound), never its content. You never copy its script, characters, artwork, music or footage. Everything in the output is drawn, generated or written fresh.

Scripts live in `scripts/` next to this file. Call them as `python <skill_dir>/scripts/<name>.py`. Work in a project folder the user picks (default `./reel-<slug>/`) and keep every intermediate file there.

## Hard rules (read first)

- **Always use this skill's pipeline.** Render with `scripts/render_blender.py` (realistic, the default) and voice with `scripts/tts.py` (OpenVoice, the default). **Never** write your own renderer (three.js, Pillow drawings, matplotlib, etc.) and never skip the voiceover, even if a tool is missing: install it instead (Stage 0).
- **Realistic by default.** Realistic people (MPFB), realistic animals (e.g. `"body": "octopus"`) and real scanned environments. Use stylised/low-poly/2D only if the user asks for that look.
- **Explainers use the explainer kit.** When the video explains how something works or what it's made of, read `references/explainer.md` and build scenes from its sets (`lab`, `dark`, `space`), objects (planet cutaways, atoms, molecules, DNA, cells, gears, arrows, bar charts, the user's own models with exploded views) and labels. Don't fake diagrams with 2D text over an empty scene.
- **Voices are automatic.** Every video gets a realistic voiceover and word-synced captions without asking, unless the user says "no voice".
- **Voices: OpenVoice reads the lines; Kokoro ids pick the timbre.** In a cast, `"voice": "am_liam"` means "make a short Kokoro sample of am_liam and let OpenVoice speak every line in that timbre" (`"accent"` picks US/UK/AU/Indian English or another language). OpenVoice (on MeloTTS) is built to run in real time on a CPU; Chatterbox (`--engine chatterbox`) is more expressive but about 4x slower, so use it only when the user asks for maximum emotion.
- **Fast by default.** Render with the default `--quality fast` (half resolution, 8 denoised samples, 15 rendered fps: about 3-5 s per frame on a CPU, a 30 s short in about half an hour). Use `--quality draft` to check timing, `--quality final` only when the user asks for the sharpest version and has the time (6-8x slower). Never render full resolution at 48 samples: that is about 130 s per frame.
- **Hear before you deliver.** You can't listen, so run `scripts/hear.py` (earshot) on the voiceover and on `final.mp4`, and fix what it reports.
- **Autopilot by default.** Go from idea to finished `final.mp4` without stopping. Make sensible choices yourself (topic angle, cast, voices, music) and tell the user what you chose. Only stop at the 5 checkpoints below if the user asks to review each step ("step by step", "check with me").

## Cast quick reference (storyboard `"type": "character"`)

| on screen | settings | notes |
|---|---|---|
| realistic person | `"look": "real"` (default), optional `"phenotype"`, `"mpfb"`, `"arms": "up"`, `"scale"` | MPFB/MakeHuman; ARKit expressions via `"expr"` |
| child | person + `"phenotype": {"age": 0.12, "gender": 0.0}` (girl) or `1.0` (boy) | MakeHuman age 0 = 1 yr, 0.1875 = 11 yrs, 0.5 = 25 yrs; keep `"scale": 1.0` (age sets the height) |
| realistic octopus | `"body": "octopus"` | `"camo": {"at": s, "dur": s}` colour change, `"reach"` |
| realistic shark | `"body": "shark"`, `"y": 1.0` (it swims above the floor), `"face": 90` for a side view | jaw opens while it speaks, body swims |
| any other animal | not built in yet | see "Animals without a built-in body" |

All characters: `"id"` matches the `ID:` tag in script.txt, so the mouth/jaw moves on that character's lines.

## Explainer quick reference (prop `"shape"`, details in `references/explainer.md`)

| explain... | use | notes |
|---|---|---|
| what's inside a planet | `planet` + `"cutaway": true` | earth, mars, moon, sun, jupiter; custom `"layers"` |
| chemistry | `molecule` (`"preset": "h2o"`, or `"atoms"`), `atom` (`"electrons"`) | CPK colours, bonds found automatically |
| biology | `cell` (cutaway), `dna` | |
| machines, cause and effect | `gear` (`"teeth"`, `"rpm"`, `"dir": -1`), `arrow` (`"dir"`, grows in) | |
| numbers | `bars` (`"values"`, `"labels"`) | bars grow in one by one |
| a real product or organ | `model` with `"src": "file.glb"` | `"explode"`, `"highlight"`, `"material": "xray"` |
| names of parts | `"labels": true` on the prop, or `{"type": "label", "text", "target"}` | crisp callouts with leader lines, timed to the voice |
| set | scene `"env": "lab" \| "dark" \| "space"` | camera `"focus": id`, `"move": "path"` |

## Model library (shared models)

`library/` holds realistic models people made with this skill (gallery: `library/README.md`). Before building an object from scratch, check `python scripts/library.py search <word>`; use a hit with `{"type": "prop", "lib": "<slug>", ...}` (it acts like `"shape": "model"`: `explode`, `highlight`, `xray`, `labels` work). After a video, if you built a new object, offer once to add it: `python scripts/library.py export storyboard.json --actor <id> --slug ... --name ... --author ... --license CC0-1.0 --tags ...`, then `library.py validate`. Only share the user's own work, with their name and licence choice.

## Conditional rules

- **Animals without a built-in body (e.g. bear, dog, bird).** `render_blender.py` stops with "No built-in body" instead of drawing a human. Do not ask the user and do not swap in another animal: add `build_<animal>_real(a)` and `animate_<animal>_real(rig, a, lt, t, talking)` to `scripts/blender_scene.py` by copying the shark pattern (procedural mesh shaped by a profile, realistic material with colour pattern + bump, a jaw/mouth pivot that opens while talking, idle motion), register the body name in `build_character`/`animate_character`, check 2 stills, and mention the new body in your final message.
- **The user's deadline is shorter than the realistic render estimate** (`--quality fast` ≈ 3-5 s per frame on a CPU, `draft` ≈ 1.5 s; frames = seconds × 15). Say so in your first message with both times, then make a `--quality draft` version (or `render3d.py`) with real OpenVoice/Kokoro voices, and offer the better render afterwards. Never use espeak/OS voices to save time.
- **A background command hits the 2-hour limit during a render.** Run the exact same command again with the same `--frames-dir`; finished frames are skipped. Repeat until it finishes, giving the user a short progress note each time. Don't ask permission for each restart.
- **The user is on a phone / away from their computer.** Send `final.mp4` and `video_cover.jpg` with your file-sending tool (or an artifact/link if that's what you have) and say where the files are in the repo.

## Stage 0: make the machine ready (every session, automatic)

Run `python3 scripts/ensure_ready.py`. It installs whatever is missing (Blender 4.5 LTS, MPFB realistic humans and CC0 assets, OpenVoice and Kokoro voices, earshot) and skips what's already there. Then `export BLENDER=<path it prints>`. If blender.org is blocked (cloud sandboxes, CI), it installs the official `bpy` 4.5 wheel from PyPI instead with a `blender` launcher (`scripts/bpy_blender.py`); renders are the same. If Poly Haven or MPFB can't be downloaded, the explainer kit still works (it's all procedural); scenes with realistic humans then need MPFB from a machine that can reach it. If it reports NOT READY, show the user the error and fix it; do not fall back to a hand-made renderer.

## The 5 stages

In autopilot run them back to back and only report at the end (plus short progress notes during long renders). In step-by-step mode, show the result of each stage and wait for a go-ahead.

### 1. DNA report

1. No reference video? Skip this stage and go straight to the topic (the house formula: hook in 1.5 s, narrator + characters, change every 1-4 s, loop ending). Otherwise get the reference. If the user gives a file, use it. If they give a link, ask them to download it themselves (respect the platform's terms); do not scrape.
2. `python scripts/probe.py ref.mp4 dna/` gives cuts, shot lengths, loudness, onsets, BPM and two contact sheets.
3. **Look at** `dna/contact_cuts.jpg` and `dna/contact_time.jpg` with your image-reading tool. Open individual frames in `dna/frames/` around the hook (0-3 s) and the payoff.
4. If there is speech, listen via a transcript: ask the user for the captions or transcribe `dna/audio.wav` if a tool is available. Otherwise describe the audio from the loudness curve and onsets.
5. Fill `templates/dna_report.md` following `references/analysis.md`. Every claim gets a timestamp.

Checkpoint (step-by-step mode only): the report, plus "Which 2-3 things from this formula do you want to keep?"

### 2. Topic and script

1. Offer three original topic ideas that fit the formula (or use the user's topic). Use `templates/topic_sheet.md`.
2. Write the script with `references/script.md` (for explainers also the formula in `references/explainer.md`: hook question, everyday anchor, zoom in, 2-4 mechanism steps, "so that's why" payoff): hook in the first 1.5 s, one idea per beat, a loop-back ending. Write for the voice: "..." for dramatic pauses, "!" and "?!" on key lines (the voices follow punctuation). Default length 45-60 s. Match the reference's words-per-second (±15%).
3. Facts need sources. List them under the script with links. If you can't verify something, cut it or label it as opinion. Never invent statistics.
4. Save `script.txt` (spoken words only) and `script.md` (with beats, timing targets and sources).

Checkpoint (step-by-step mode only): the script with an estimated runtime (`python scripts/align.py script.txt words.json` prints it).

### 3. Style, storyboard and look

1. **Default: realistic 3D** with `render_blender.py` (realistic humans, animals and scanned sets). Run `python scripts/setup_realism.py` once if `check_env.py` says MPFB is missing. Offer the alternatives only if the user asks for a cartoon look or a fast draft: **stylised 3D** (`"realism": "stylized"` in the storyboard: clay/Pixar style), **quick low-poly 3D** (`render3d.py`, minutes) or **2D** (`render2d.py`). All use the same storyboard format. See `references/storyboard.md` and `references/3d.md`.
2. Write `storyboard.json`: one scene per beat, scene `dur` matched to the script timing, a camera move and transition chosen from `references/camera.md` to mirror the reference's pacing (cut frequency, punch-ins in the hook, etc.). Start from `examples/storyboard_3d.json`, `examples/storyboard_explainer.json` (explainers) or `examples/storyboard_2d.json`. In explainers, time each label's `start` to the word in `voice_words.json` that names it.
3. Render stills of key moments with the renderer you will use for the final, and look at them yourself:
   `python scripts/render_blender.py storyboard.json shot.png --frame 1.2 --quality draft --frames-dir check/`
   (`render3d.py` / `render2d.py storyboard.json shot.png --frame 1.2` for the non-realistic looks).
   Fix anything off-frame, overlapping, unreadable or wrongly sized before the full render.

Checkpoint (step-by-step mode only; in autopilot still look at the stills yourself and fix problems): 3-6 stills (or a contact sheet made with `probe.py preview.mp4 check/`) plus the preview path.

### 4. Voice

Read `references/voices.md`. **Default, no questions:** realistic OpenVoice voices via `tts.py` with this cast unless the user wants something else: narrator `am_michael` (emotion 0.5), main human character `am_liam` (0.65), second character / creature `af_bella` (0.7); more characters get distinct voices automatically. Mention the choice in your final message. Use the user's own recording or their ElevenLabs only if they ask. Never use espeak/OS voices for a final video; if OpenVoice is missing, run `scripts/setup_voices.py`.

Then **hear it**: `python scripts/hear.py voice voice.wav "a warm, clear male narrator"`. Fix anything under FIX (clipping, long silences, noise, a voice that doesn't fit) before rendering.

For dialogue, tag lines `NAME:` in script.txt (NAME = character `id`) and give characters a `voice` in the storyboard (voice, speaker, speed, pitch, fx). Then:
```
python scripts/tts.py script.txt voice.wav --cast storyboard.json   # defaults: OpenVoice, am_michael narrator, natural pacing
```
This writes `voice.wav`, `voice_words.json` (speaker-tagged word timings for captions) and `voice_lines.json`. Characters' mouths animate automatically while they speak. Re-time scene `dur`s so beats land on the lines they illustrate (scene totals ≈ `duration`). CC BY voices need a credit line in the description.

Checkpoint (step-by-step mode only): the voice file, who voices whom, and the scene-timing changes.

### 5. Render, sound, deliver

```
# default: realistic 3D (Blender), --quality fast (half res, 8 samples, 15 fps); --frames-dir lets an interrupted render resume:
python scripts/render_blender.py storyboard.json video.mp4 --words voice_words.json --cover 0.8 --frames-dir frames/
# alternatives: render2d.py / render3d.py storyboard.json video.mp4 --words voice_words.json --cover 0.8 --ss 2
python scripts/music.py music.wav --seconds <duration+1> --mood upbeat|chill|tense|mystery|epic --seed 7
python scripts/mix.py video.mp4 storyboard.json final.mp4 --voice voice.wav --music music.wav
python scripts/probe.py final.mp4 qa/
python scripts/hear.py mix final.mp4          # earshot: loudness, true peak, events; lists fixes
```
Sound sources, best first: the built-in `sfx.py` effects, `{"earshot": "a heavy gear clunk"}` in a scene's `sfx` (earshot makes any described effect from 922 designs, offline), and real recordings from Openverse (`python scripts/openverse.py search "rain on a window" --kind sfx`, then `get <id> rain.wav` and `{"file": "rain.wav"}`; music: `openverse.py pick "lofi" music.wav --kind music --min-sec 30`). Openverse downloads write `credits.txt`: put those lines in the video description.
Sound choices follow `references/sound.md` (sfx list: `python scripts/sfx.py x --list`). Set `"auto_sfx": true` for automatic whooshes and pops on transitions.

**QA before you hand it over**: look at `qa/contact_time.jpg`. Check captions are inside the safe area (not under the platform UI: keep key content between 12% and 78% of the height), nothing is cut off, no scene is empty, and the audio isn't clipping (`mean_db` roughly -20 to -14). Fix and re-render if needed.

Deliver: `final.mp4`, `video_cover.jpg` (3:4), `captions.srt` (`python scripts/srt.py voice_words.json captions.srt`), a title (under 60 characters, hook-first) and 3-5 specific hashtags. Use `templates/production_notes.md` for the hand-off.

## Rules

- Original work only: new script, new characters, new sets, generated sound. The reference shapes the rhythm, nothing else.
- Don't promise views. Say what you changed and why it should hold attention.
- Use the user's own assets when they give them (logo, mascot PNG): props with `"shape": "image", "src": "path.png"` (2D).
- Render times on a 4-core laptop CPU without GPU (`--quality fast`, the default): ≈ 3-5 s per frame, so a 30 s short (450 frames at 15 fps) takes about 30 minutes and a 60 s short about an hour; `--gpu` is many times faster. Always check stills (`--frame T --quality draft`) before the full render, and render once. 2D/low-poly take minutes.
- If a stage fails, show the error and the fix. Don't silently skip steps.
