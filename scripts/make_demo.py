"""Generate a synthetic reference photograph without using any private data."""
import argparse
from pathlib import Path
from PIL import Image, ImageDraw


def make_demo(output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    im=Image.new('RGB',(1200,300),'#d0d5d9'); d=ImageDraw.Draw(im)
    d.rectangle((75,55,1125,245),fill='#84919b',outline='#344352',width=3)
    for x,y,w,h in [(130,90,120,105),(300,90,120,105),(500,105,185,90),(760,85,110,110),(920,115,130,80)]:
        d.rectangle((x,y,x+w,y+h),fill='#252e39',outline='#e8eef0',width=4)
        d.rectangle((x+12,y+12,x+w-12,y+h-12),fill='#101720')
    for x,y in [(100,70),(1100,70),(100,230),(1100,230),(600,70),(600,230)]:
        d.line((x-8,y,x+8,y),fill='red',width=2);d.line((x,y-8,x,y+8),fill='red',width=2)
    # Never overwrite an existing photograph, even if it has the demo filename.
    with output.open('xb') as stream:
        im.save(stream, format='PNG')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parents[1] / 'examples' / 'synthetic-front.png')
    args = parser.parse_args()
    try:
        make_demo(args.output)
    except FileExistsError:
        parser.exit(1, f'Refusing to overwrite existing file: {args.output}\n')
    print(args.output)
