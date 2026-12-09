# Flank roadmap

Kept by Claude (the coding team); Rhode directs and can reorder anything.
Newest decisions on top of each section. Done items move to the bottom.

## Now

1. **Art brushes**: Animate's Paint Brush tool saves a stroke as a line
   plus a brush whose artwork is stretched along it (in
   `PaintBrushDefinitions.xml`). Chrysalis's finale mane is drawn that
   way: 55 of 300 sampled files use it, all from S9E24 and S9E25. Flank
   draws them as fat placeholder-colored (#123456) lines for now. Carry
   the brush artwork in the format, then bend it along the stroke when
   drawing. First, since it adds to the format the experiments will
   measure. Reference: `checks/results/2026-12-08_S09E24-chrysalis-mane-reference.jpg`
   (local).
2. **Format experiments** (Handbook question #6): size against
   readability, measured on several characters. Ideas: compact edges are
   already in; maybe split drawings into their own file; how easily an
   agent can read and edit a piece.

## Next

1. **Rasterizer speed**: the per-edge loop in plain Python is the cost
   (about 1 s per 800-pixel frame, 10 s at 4K). Vectorize it, or move that
   one function to compiled code, when playback or big batches need it.
2. **Coverage leftovers**, when a file needs them: oval objects,
   rectangles in binary files, bitmaps (one, in
   `415_C01_Incidental_Classmate_Ponies`), shape tweens in binary files,
   library folders, stroke caps, the ~0.5% of binary streams that don't
   read, shape hints (Flash's saved morph already follows them).

## Later

- Piece tidying after conversion (merging leftover pieces, naming), by an
  agent or by hand: Handbook question #8.
- Extensions, e.g. a cache of rendered pictures.
- Nirik reading symbol objects (lane 3), once the format settles.
- The Flash → Nirik converter in `Nirik/devtools/flash/` retires once
  Flank covers it.

## Done

- 2026-12-08 · Text carried as data (not drawn), from XFL and binary
  files: rotation labels, director notes. A re-survey of 16 files leaves
  one rectangle object and one bitmap.
- 2026-12-08 · Rectangle objects become ordinary drawings. The one met
  (Tirek's symbol in `MLP924_026`) sits behind Chrysalis, so it changes
  no pixels there.

- 2026-12-08 · Shape tweens, from Flash's saved morph; keys keep the real
  drawing. Fluttershy's walking tail flows.

- 2026-12-08 · Binary (pre-CS5) files, through the same converter. Colors,
  loops, pivots, tweens and eases decoded against XFL copies.

- 2026-12-08 · Classic tweens, as data, played by both renderers. A whole
  shot (`MLP823_025`) converts and plays; matches Nirik's tween math, and
  beats it on custom eases. Fixed `/` lines and `]` curves on the way.

- 2026-12-09 · Edge rasterizer: pixels straight from edges, no seams,
  matches the SVG renderer elsewhere.
- 2026-12-09 · Twilight Twinkle converted (tweens in her mouth chart noted,
  not carried). Found two FLA-RE mask bugs that Flank doesn't have.
- 2026-12-09 · git repo; show data and renders kept out of it.
- 2026-12-09 · First triangle: unicorn Twilight converted and rendered,
  pixel-exact against FLA-RE (shapes), color transforms right.
