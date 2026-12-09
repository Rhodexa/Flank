# Flank roadmap

Kept by Claude (the coding team); Rhode directs and can reorder anything.
Newest decisions on top of each section. Done items move to the bottom.

## Now

1. **Next step: Rhode's call.** Candidates: the coverage leftovers below,
   the slowdown test, or Nirik reading symbol objects.

## Next

1. **Coverage leftovers**, when a file needs them: hidden layers in binary
   files (the switch isn't decoded yet), oval objects,
   rectangles in binary files, pattern brushes (3 of 14 finale files),
   art brush directions other than "bottom to top" (unchecked), bitmaps (one, in
   `415_C01_Incidental_Classmate_Ponies`), shape tweens in binary files,
   library folders, stroke caps, the ~0.5% of binary streams that don't
   read, shape hints (Flash's saved morph already follows them).
2. **Format test, slowdown**: a scene played at half speed, where nested
   symbols on "play once" must each be retimed. `experiments/format-test.md`.

## Later

- Piece tidying after conversion (merging leftover pieces, naming), by an
  agent or by hand: Handbook question #8.
- Extensions, e.g. a cache of rendered pictures.
- Nirik reading symbol objects (lane 3), once the format settles.
- The Flash → Nirik converter in `Nirik/devtools/flash/` retires once
  Flank covers it.

## Done

- 2026-12-09 · Rasterizer ~4.5× faster (MLP924_026 frame: 7 s → 1.5 s at
  400 px), same pixels (differences under 1e-12). More is possible:
  curve sampling in NumPy, or caching held poses between frames.

- 2026-12-09 · Hidden layers carried: pieces on switched-off layers are
  marked `hidden` and drawn by default, as the show's export did ("include
  hidden layers"); `--no-hidden` leaves them out.
- 2026-12-09 · Format tests, rounds 2–4: ten fresh agents, ten passes
  (new head pose, freckle, blink, a pause in a scene). Frame labels and a
  README in every converted folder came out of them.

- 2026-12-08 · The format is a folder: one file per symbol and drawing,
  readable drawing names, tints as colors, decimal shape numbers, unused
  parts allowed. Decided by Rhode after the first format test.

- 2026-12-08 · Art brushes: the artwork is carried and bent along the
  stroke. Chrysalis's finale mane (MLP924_026) matches the episode; the
  "pill" was the brush line drawn plain.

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
