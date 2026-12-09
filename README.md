# Flank

**FLA → Nirik.** Turns the show's Flash files into symbol objects, the
intermediate state Nirik reads, and renders them back to check the result.

Lane 2 (format engineers): see `../Handbook/lanes.md`. Flank knows Flash;
Nirik never does. Flank never imports FLA-RE code: anything useful is
copied over and reworked. FLA-RE stays untouched as the reference: Flank's
renders are checked against FLA-RE's renders of the same frame, and FLA-RE
retires once Flank covers what it did.

## Layout

| Folder | What |
|---|---|
| `format/` | The symbol object, written down: the spec. |
| `convert/` | Flash → symbol object. `flash.py` is the converter; `binary.py` reads pre-CS5 files into the same shape as XFL, so the converter never knows the difference. Needs `olefile` for binary files. |
| `render/` | Symbol object → picture. `raster.py` draws PNGs straight from the edges (the real renderer); `render.py` exports SVG. `timing.py` is what both share: which frame a part shows, and where a tweened piece is. |
| `checks/` | Comparisons with FLA-RE's renders. |
| `experiments/` | Format experiments: `check_edit.py` (what an edit changed), `format-test.md` (the fresh-session editing test). |

## Decided so far (details in `../Handbook/`)

- Everything is a symbol: puppets, parts and scenes alike.
- Drawings are stored as **edges** with a fill on each side, as Flash does.
  Closed shapes are only built when drawing.
- **Pieces have identity**: the hoof in frame 11 is the same hoof as in
  frame 10. Stored **frame first**: each keyframe lists the pieces it
  shows, each with its ID, what it shows (a symbol and which frame of it),
  where it sits, and its draw order.
- Extras (like a cache of rendered pictures) go in **extensions**.
- Iterate, don't patch. Nothing here has to stay backwards compatible.

## Code style

Written so the next maintainer (usually an AI agent) understands it
quickly: clear names, no cryptic shorthand, small named helpers for tricky
bits, without bloat. Changes that only reword code must give identical
output.

## Use

```
python3 convert/flash.py FILE.fla "SYMBOL" twilight/       # Flash → symbol object (a folder)
python3 render/raster.py twilight/ out.png --frame 0 [--height 800] [--background '#ffffff']
python3 render/render.py twilight/ out.svg --frame 0 --png out.png   # SVG export
python3 checks/compare.py FILE.fla "SYMBOL" checkdir [--frame N] [--no-color]
```

Needs Python 3 with Pillow, and ImageMagick (`magick`) for PNGs.

## Status

**2026-12-09: the first triangle.** Unicorn Twilight (`~TS_Character` from
`FLA-RE/fla/stk_c01_twilight_sparkle.fla`), converted whole in about a
second: 89 symbols, 1,260 drawings, 20 poses, 2.1 MB of JSON.
- Frame 0 rendered by Flank matches FLA-RE's render **pixel for pixel**
  when color transforms are off (`--no-color`: 0 differing pixels).
- With color transforms on, Flank also gets the darker far legs and the
  soft shadow right, which FLA-RE never drew.
- The whole turnaround renders.

**2026-12-09: second character, Twilight Twinkle** (the show's generic
base, `TX1_PONY_TwilightTwinkle` in `STK_C39_Trixie.fla`): 37 symbols, 485
drawings, 656 KB, whole turnaround and close-up heads render. Where Flank
and FLA-RE disagree, Flank is right:
- Frame 0, far eye: FLA-RE drops both eye masks (the symbol's folder name
  has a space, which breaks its SVG mask ids), so the iris spills past the
  face. Flank clips it.
- Frame 203, a blink: FLA-RE's masks don't advance with looping parts
  (its own patch log says so), so it draws open eyes under closed-lid
  lashes. Flank blinks cleanly.

So from here on FLA-RE is a reference, not ground truth: a difference
needs a look before it counts as Flank's bug.

**2026-12-09: the edge rasterizer** (`render/raster.py`). Draws pixels
straight from the edges: no closed shapes, no SVG, no ImageMagick. Within
a drawing, each pixel's coverage is *shared* between the fills on either
side of an edge, so colors meeting along an edge add up to 100%: **no white
seams** (see `checks/results/2026-12-09_edge-rasterizer/`). Agrees with the
SVG renderer everywhere else (hairline antialiasing differences only),
including masks, gradients, strokes and the blink. About 1 s for an
800-pixel frame, in plain Python; speed comes later.

**2026-12-08: tweens.** Classic tweens are carried as data (end pose, pivot,
ease, extra turns), and both renderers play them. Tested on a whole shot,
`scene` in `FLA-RE/fla/S08E23/MLP823_025.fla`: castle doors swing open,
three ponies walk in, sparkles drift. 441 symbols, 5,688 drawings, 10.7 MB,
converted in seconds; the 54 frames render in about 1.5 s each.
- Checked against Nirik's tween math: 446 placements, 199 of them
  mid-tween, all within 0.01 px, except one sparkle with a custom ease
  curve, which Nirik ignores (Flank follows the curve, as Flash does).
- Then Rhode watched the doors and saw the easing was backwards: Flash's
  stored ease number means the opposite of what both Nirik and Flank
  assumed (Handbook tape #24). Fixed; the doors now speed up into the
  flip and settle open.
- On the way, found that Flash also writes lines as `/` and curves as `]`.
  Neither FLA-RE nor Flank knew; a door mask used it, and the ponies
  vanished in the SVG render. Fixed in Flank (Handbook tape #21).
- FLA-RE has no tweens, so comparisons against it differ mid-tween by design.

**2026-12-08: binary files.** Pre-CS5 `.fla` files (the 2009–2014 stock
files) now convert too: `convert/binary.py` reads them into the same XML
elements the XFL reader gives, so there is still one converter. What the
bytes mean is in `format/flash-binary.md`.
- An older binary copy of unicorn Twilight converts in under a second and
  renders like the XFL one; the remaining differences are real edits
  between the two revisions (an older mane, a reordered horn chart).
- Decoded for Flank by matching binary and XFL copies: instance colors,
  loop modes, pivots, tweens with their eases and custom curves.
- Found on the way: binary frames can be 0 frames long. FLA-RE counted them
  as 1, which shifted every later frame on the layer (Handbook tape #25).
- 61 stock files, 8,829 symbols read in 22 s; about 0.5% of streams fail
  and are noted.

**2026-12-08: shape tweens.** Flash saves each shape tween's morph with the
frame: every start point already paired with its end point. Flank keeps
that as two drawings with matching edges and blends them between keys; on
the keys it shows the artist's real drawing (Flash's morph is a close
re-sampling, not exact). Fluttershy's walking tail in `MLP823_025` now
flows instead of the tip tearing off between keys
(`checks/results/2026-12-08_tail-morph.gif`, before | after).

**2026-12-08: text.** Text boxes come through as data, not drawn: the
words, font, size and color of each run. In the show files they're all
production notes (Twilight's rotation labels, "-give RD up down cycle" left
in scene `MLP925_018`), so they survive conversion for anyone reading the
file; the renderers skip them.

**2026-12-08: art brushes.** Animate's Paint Brush tool bends a piece of
artwork along a line. The S9 finale draws Chrysalis's mane locks that way,
and Flank used to show each lock as a fat dark-blue "pill". Now the
artwork is carried with the file and both renderers bend it along the
stroke; MLP924_026 matches the episode. Pattern brushes (a tile repeated
along the line) are still plain strokes.

**2026-12-08: the format becomes a folder.** A test with two fresh agents
(`experiments/format-test.md`) showed the one-file and folder layouts edit
equally well for agents, and what confused them was the content: drawings
named by fingerprints, tints stored as 8 bare numbers, shape numbers that
look like colors. Now a converted character is a folder (one file per
symbol and per drawing, named after where they're used), tints read
`{"tint": "#ED438D", "amount": 1}`, and shapes use plain decimals. Renders
are unchanged.

Not carried yet: the newer "motion object" tweens, shape tweens in binary
files, bitmaps, oval objects, library folders of binary files.
Rectangle objects become ordinary drawings (four edges, rounded corners
if they have them).
