# Writes the Stage 1B photo fixtures with Pillow (installed system Pillow 12.3.0).
# Run once: python -I fixtures/photos/make-fixtures.py  (bytes are committed; tests never run Python).
# Each stored image has a red quadrant at its stored top left, so a test can see
# where EXIF orientation put it after decoding.
import os, sys
from PIL import Image, PngImagePlugin
here = os.path.dirname(os.path.abspath(__file__))
# Name files to write only those: python -I make-fixtures.py orient6.png
only = sys.argv[1:]
def save(im, name, **kw):
    if not only or name in only:
        im.save(os.path.join(here, name), **kw)
def marked(w, h):
    im = Image.new('RGB', (w, h))
    px = im.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = (230, 20, 20) if x < w // 2 and y < h // 2 else (20, 60 + (140 * x) // w, 120 + (100 * y) // h)
    return im
def exif(orientation, gps=True):
    e = Image.Exif()
    e[0x0112] = orientation
    e[0x010F] = 'FixtureMake'
    e[0x0110] = 'FixtureModel'
    e[0x0132] = '2026:12:17 10:00:00'
    if gps:
        g = e.get_ifd(0x8825)
        g[1] = 'N'; g[2] = (51.0, 30.0, 26.0); g[3] = 'W'; g[4] = (0.0, 7.0, 39.0)
    return e
for o in (1, 3, 6, 8):
    save(marked(64, 48), f'orient{o}.jpg', quality=95, exif=exif(o))
# A photo-sized frame for resizing and batches, with GPS.
big = marked(1200, 900)
save(big, 'photo-1200x900.jpg', quality=88, exif=exif(1))
info = PngImagePlugin.PngInfo(); info.add_text('Comment', 'private note: 51.5N 0.1W')
save(marked(300, 200), 'plain-300x200.png', pnginfo=info)
save(marked(320, 240), 'plain-320x240.webp', quality=90)
# PNG eXIf and WebP EXIF chunks, turned a quarter right, with GPS (SF-1B-6).
save(marked(80, 60), 'orient6.png', exif=exif(6))
save(marked(80, 60), 'orient6.webp', quality=90, exif=exif(6))
