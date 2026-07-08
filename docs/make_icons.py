"""Generate PWA icons from the full-size source artwork.

Pads the artwork into the ~80% maskable safe zone on the artwork's own
background color, so launchers that crop icons into circles/rounded tiles
(Android maskable, macOS dock) neither clip nor squeeze the content.

Usage: .venv/bin/python docs/make_icons.py
"""

import os

from PIL import Image

SIZES = [72, 96, 128, 144, 152, 180, 192, 384, 512]
SAFE_ZONE = 0.80  # artwork occupies the central 80% of the canvas

here = os.path.dirname(__file__)
icons_dir = os.path.join(here, "..", "static", "icons")
source = Image.open(os.path.join(icons_dir, "gmail-read-later-full.png")).convert(
    "RGBA"
)
# Sample inside the artwork (corners are transparent rounded edges)
background = source.getpixel((source.width // 2, source.height // 10))

for size in SIZES:
    inner = round(size * SAFE_ZONE)
    canvas = Image.new("RGBA", (size, size), background)
    art = source.resize((inner, inner), Image.LANCZOS)
    offset = (size - inner) // 2
    canvas.paste(art, (offset, offset), art)
    out = os.path.join(icons_dir, f"icon-{size}.png")
    canvas.save(out, "PNG")
    print(f"wrote {out}")
