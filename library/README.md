# 3D-reel-DNA model library

Realistic 3D models made with the 3D-reel-DNA skill, free for anyone to reuse in their own videos, games and renders.

## Use a model
In a storyboard (Blender renderer):
```json
{"type": "prop", "id": "gear", "shape": "model", "lib": "machined-gear", "pos": [0, 0], "size": 1.2, "anim": "turntable"}
```
`model` keys still work: `"explode"`, `"highlight"`, `"material": "xray"`, `"labels": true`.
Find models with `python scripts/library.py list`, `search <word>` or `info <slug>`. Each folder has `model.blend` (full quality, Blender materials), `model.glb` (for other tools, games and the web) and `preview.jpg`.

## Add your model
1. Make it with the skill, then export the prop from your storyboard:
   `python scripts/library.py export storyboard.json --actor <id> --slug my-model --name "My model" --author "Your name" --license CC0-1.0 --tags space,planet`
   Or add a model you made elsewhere: `python scripts/library.py add model.glb --slug ... --name ... --author ... --license CC-BY-4.0`
2. `python scripts/library.py validate`
3. Open a pull request with your `library/models/<slug>/` folder and the updated `index.json` and `README.md`.

Rules: only your own work or models you have the right to share; licence CC0-1.0, CC-BY-4.0 or CC-BY-SA-4.0; at most 25 MB per file; no real people's likeness without consent, no logos or brands, nothing copied from games or films.

## Gallery (6 models)

<table>
<tr><td align="center" width="25%"><img src="models/animal-cell-cutaway/preview.jpg" width="180"><br><b>Animal cell cutaway</b><br><code>animal-cell-cutaway</code><br>biology, cell, anatomy<br><sub>3D-reel-DNA · CC0-1.0</sub></td><td align="center" width="25%"><img src="models/carbon-atom/preview.jpg" width="180"><br><b>Carbon atom</b><br><code>carbon-atom</code><br>chemistry, physics, atom<br><sub>3D-reel-DNA · CC0-1.0</sub></td><td align="center" width="25%"><img src="models/dna-double-helix/preview.jpg" width="180"><br><b>DNA double helix</b><br><code>dna-double-helix</code><br>biology, dna, genetics<br><sub>3D-reel-DNA · CC0-1.0</sub></td><td align="center" width="25%"><img src="models/earth-cutaway/preview.jpg" width="180"><br><b>Earth cutaway</b><br><code>earth-cutaway</code><br>space, planet, earth, geology<br><sub>3D-reel-DNA · CC0-1.0</sub></td></tr>
<tr><td align="center" width="25%"><img src="models/machined-gear/preview.jpg" width="180"><br><b>Machined spur gear</b><br><code>machined-gear</code><br>machine, metal, gear, engineering<br><sub>3D-reel-DNA · CC0-1.0</sub></td><td align="center" width="25%"><img src="models/water-molecule/preview.jpg" width="180"><br><b>Water molecule (H2O)</b><br><code>water-molecule</code><br>chemistry, molecule, water<br><sub>3D-reel-DNA · CC0-1.0</sub></td></tr>
</table>
