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
| `convert/` | Flash → symbol object. One tool, as many files as it needs. |
| `render/` | Symbol object → picture (PNG/SVG), for checks and previews. |
| `checks/` | Comparisons with FLA-RE's renders. |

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
python3 convert/flash.py FILE.fla "SYMBOL" out.json        # Flash → symbol object
python3 render/render.py out.json out.svg --frame 0 --png out.png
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

Not carried yet: text (the rig has some labels), tweens, bitmaps. Only XFL
files so far.
