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
