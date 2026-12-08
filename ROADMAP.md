# Flank roadmap

Kept by Claude (the coding team); Rhode directs and can reorder anything.
Newest decisions on top of each section. Done items move to the bottom.

## Now

1. **Edge rasterizer.** Draw pixels straight from edges, sharing each
   boundary pixel between its left and right fill: no seams between
   colors, no ImageMagick. Start rough (correct, slow), then make it fast.
   Rewrite `render/render.py` around it.

## Next

1. **Coverage**, driven by what real files need:
   - tweens (motion between keys; scene files use them a lot)
   - the old binary files (port FLA-RE's exact `mfc/` reader)
   - text, bitmaps (rare in rigs)
2. **Format experiments** (Handbook question #6): size against readability,
   measured on several characters. Ideas: compact edges are already in;
   maybe split drawings into their own file.

## Later

- Piece tidying after conversion (merging leftover pieces, naming), by an
  agent or by hand: Handbook question #8.
- Extensions, e.g. a cache of rendered pictures.
- Nirik reading symbol objects (lane 3), once the format settles.
- The Flash → Nirik converter in `Nirik/devtools/flash/` retires once
  Flank covers it.

## Done

- 2026-12-09 · Twilight Twinkle converted (tweens in her mouth chart noted,
  not carried). Found two FLA-RE mask bugs that Flank doesn't have.
- 2026-12-09 · git repo; show data and renders kept out of it.
- 2026-12-09 · First triangle: unicorn Twilight converted and rendered,
  pixel-exact against FLA-RE (shapes), color transforms right.
