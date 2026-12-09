"""Compare Flank's render of a frame with FLA-RE's render of the same frame.

  python3 checks/compare.py FILE.fla "SYMBOL" OUTDIR [--frame N]

Runs Flank's converter and renderer, runs FLA-RE's render_frames.py as a
separate program (the reference; never imported), draws both in the same
box, and writes OUTDIR/side_by_side.png and OUTDIR/diff.png (red = pixels
that differ). Prints the share of differing pixels.

Known difference: FLA-RE ignores color transforms (e.g. the darker far
legs), Flank applies them.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageChops

HERE = Path(__file__).resolve().parent.parent
FLARE = Path(__import__('os').environ.get('FLARE_DIR', HERE.parent / 'FLA-RE'))
sys.path.insert(0, str(HERE / 'render'))
import render as R                                     # noqa: E402  (Flank's own renderer)
from document import load                              # noqa: E402


def raster(svg_path, png_path, width):
    subprocess.run(['magick', '-background', 'white', '-density', '300', str(svg_path),
                    '-flatten', '-resize', f'{width}x', str(png_path)], check=True)
    return Image.open(png_path).convert('RGB')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('fla')
    ap.add_argument('symbol')
    ap.add_argument('out', type=Path)
    ap.add_argument('--frame', type=int, default=0)
    ap.add_argument('--width', type=int, default=800)
    ap.add_argument('--no-color', action='store_true',
                    help='ignore color transforms, like FLA-RE: compares shapes only')
    a = ap.parse_args()
    a.out = a.out.resolve()             # FLA-RE runs in its own folder
    a.out.mkdir(parents=True, exist_ok=True)
    fla = Path(a.fla).resolve()

    obj = a.out / 'object'
    subprocess.run([sys.executable, str(HERE / 'convert' / 'flash.py'), str(fla), a.symbol, str(obj)], check=True)
    svg, (x, y, w, h) = R.render(load(obj), frame=a.frame, colors=not a.no_color)
    (a.out / 'flank.svg').write_text(svg)

    ref_dir = a.out / 'flare'
    subprocess.run([sys.executable, str(FLARE / 'render_frames.py'), str(fla), a.symbol, str(ref_dir),
                    '--frames', f'{a.frame}-{a.frame}', '--transparent'],
                   check=True, cwd=FLARE, stdout=subprocess.DEVNULL)
    ref = (ref_dir / f'f{a.frame:03d}.svg').read_text()
    # Same box as Flank's render, so the two line up pixel for pixel.
    ref = re.sub(r'<svg[^>]*>', f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x:.2f} {y:.2f} {w:.2f} {h:.2f}" '
                 f'width="{w:.0f}" height="{h:.0f}">', ref, count=1)
    (a.out / 'flare.svg').write_text(ref)

    mine = raster(a.out / 'flank.svg', a.out / 'flank.png', a.width)
    theirs = raster(a.out / 'flare.svg', a.out / 'flare.png', a.width).resize(mine.size)
    diff = ImageChops.difference(mine, theirs).convert('L').point(lambda v: 255 if v > 24 else 0)
    changed = sum(1 for v in diff.get_flattened_data() if v)
    drawn = sum(1 for p in mine.get_flattened_data() if p != (255, 255, 255)) or 1

    red = Image.new('RGB', mine.size, (255, 0, 0))
    Image.composite(red, mine.convert('L').convert('RGB'), diff).save(a.out / 'diff.png')
    side = Image.new('RGB', (mine.width * 3, mine.height), 'white')
    side.paste(mine, (0, 0))
    side.paste(theirs, (mine.width, 0))
    side.paste(Image.open(a.out / 'diff.png'), (mine.width * 2, 0))
    side.save(a.out / 'side_by_side.png')
    print(f'differing pixels: {changed} ({100 * changed / drawn:.2f}% of the drawing)')
    print(f'→ {a.out / "side_by_side.png"}  (Flank | FLA-RE | differences in red)')


if __name__ == '__main__':
    main()
