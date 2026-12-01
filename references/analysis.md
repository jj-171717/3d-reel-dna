# How to read a short's DNA

Work from probe.json, the contact sheets and the transcript. Timestamp every observation.

## 1. Hook (0-3 s)
- What appears in the first frame? (face, bold text, motion, a question, a weird object)
- First spoken line: question, bold claim, "POV", countdown, or a promise ("by the end you'll…")?
- Number of cuts before 3 s (`cuts_in_first_3s`). Fast hooks usually have 2-4.
- Is there an on-screen text hook separate from the voice?

## 2. Structure
Label each section with its time range. Common shapes:
- **Question → answer → twist → loop** (explainers)
- **List / countdown** (N things, reverse order, best last)
- **Problem → agitation → fix**
- **Story: setup → escalation → punchline**
- **Myth vs fact**
Note where the payoff lands (as a % of runtime) and whether the ending loops back to the opening line.

## 3. Pacing
- `avg_shot_length`, `cuts_per_10s`, fastest/slowest shot. Does pace speed up toward the payoff?
- Speech rate: words ÷ speaking time (2.5-3.5 words/s is typical for shorts).
- Pauses: where silence or a beat drop is used for emphasis (`silence_spans`).

## 4. Camera grammar
Per shot: static, push-in, pull-out, pan, whip, shake, snap zoom, orbit, top-down. Which moves mark emphasis? (often a snap zoom or punch-in on the key word).

## 5. Visual language
Palette (3-5 colours), character count and design, text style (size, case, outline, highlight colour, position), how numbers and facts are visualised (counters, arrows, icons).

## 6. Sound
Music mood and BPM (`bpm_guess`; halve or double if it sounds off), when music drops or swells, SFX types and where they hit (cuts, text pops, reveals), voice tone (deadpan, hype, whisper).

## 7. The formula (the part you keep)
Write 5-8 transferable rules, e.g.:
- "Text hook + shocked face in frame 1; first cut at 0.8 s."
- "Every fact gets a number on screen with a counter and a pop SFX."
- "Shots shrink from 3 s to 1 s in the last third."
- "Ends on the opening question so it loops."

Separate **formula** (keep) from **content** (never copy: their script, jokes, characters, art, music).
