# Hunt videos

Raw hunt footage in a Google Drive folder becomes finished, silent Reels in the Thrifty Flippaz look.
Registry row: docs/AUTOMATIONS.md ("Hunt videos"). Workflow: .github/workflows/hunt-reels.yml.

1. **Jay:** put the hunt's clips and photos (straight off the phone, no editing) in one Drive folder,
   share it "Anyone with the link" (Viewer), send the link.
2. **prepare** (Actions -> "Hunt videos" -> Run workflow, stage=prepare, slug, folder link):
   contact sheets + manifest land on branch `hunt-data` under `hunts/<slug>/`.
3. **plan** (Claude): read the sheets (every frame is stamped with its file and second), write
   `hunts/<slug>/plan.json`, give Jay the shot list in plain words, push it after his OK.
   Rules: one look only (tf_style.py); hook = the best find or a claim, never the walk;
   prices/brands only from Jay or what the footage shows; sale screenshots cropped to the
   summary (never buyer name, username, order number or address).
4. **render** (stage=render, same slug): videos at `https://hunt-<slug>.tf-media.pages.dev`
   and release `hunt-<slug>`. Silent: Jay adds music in Instagram. Nothing is posted.

Local run: `python3 render.py --plan plan.json --src <folder> --out out/`.

Example plan:

```json
{
 "slug": "2026-12-01-goodwill",
 "videos": [
  {
   "name": "hunt",
   "title": "Goodwill Hunt",
   "segments": [
    {
     "type": "hook",
     "src": "IMG_6241.jpeg",
     "dur": 1.7,
     "label": "GOODWILL HUNT",
     "title": "$95 GREG NORMAN CORDS AT GOODWILL",
     "detail": "Original tag still on",
     "price": "$7.99"
    },
    {
     "type": "clip",
     "src": "IMG_6216.MOV",
     "start": 6.2,
     "dur": 0.8
    },
    {
     "type": "clip",
     "src": "IMG_6236.MOV",
     "start": 18.4,
     "dur": 1.5,
     "chip": "GREG NORMAN",
     "chip_top": true
    },
    {
     "type": "photo",
     "src": "IMG_6231.jpeg",
     "dur": 1.5,
     "chip": "FOX × SANTA CRUZ SYNDICATE · $5.99"
    },
    {
     "type": "reveal",
     "src": "IMG_6238.jpeg",
     "dur": 1.8,
     "top": "GOODWILL PRICE",
     "big": "$7.99",
     "sub": "Tag says $95"
    },
    {
     "type": "tagline",
     "src": "IMG_6225.MOV",
     "start": 1.5,
     "dur": 2.4,
     "lines": [
      "Old-school finds.",
      "Fresh flips."
     ]
    },
    {
     "type": "proof",
     "src": "ScreenRecording.mp4",
     "at": 17.5,
     "crop": [
      20,
      190,
      864,
      1060
     ],
     "dur": 2.0,
     "label": "SOLD ON EBAY"
    },
    {
     "type": "end",
     "dur": 2.0,
     "line": "Follow for the next hunt"
    }
   ]
  }
 ]
}
```
