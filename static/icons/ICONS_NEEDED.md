# PWA Icon Requirements

Create the following PNG icon files in this folder for the PWA to work properly.

## Required Icons

| Filename | Size | Purpose |
| ---------- | ------ | --------- |
| `icon-72.png` | 72x72 | Android legacy |
| `icon-96.png` | 96x96 | Android legacy |
| `icon-128.png` | 128x128 | Chrome Web Store |
| `icon-144.png` | 144x144 | Windows tiles |
| `icon-152.png` | 152x152 | iPad non-retina |
| `icon-180.png` | 180x180 | Apple touch icon (iPhone retina) |
| `icon-192.png` | 192x192 | Android home screen (required) |
| `icon-384.png` | 384x384 | Android splash |
| `icon-512.png` | 512x512 | Android splash / PWA install (required) |

## Minimum Required

At minimum, you need these two for the PWA install prompt to work:

- `icon-192.png` (192x192)
- `icon-512.png` (512x512)

For Apple devices, also create:

- `icon-180.png` (180x180)

## Design Tips

1. Use a square image with your logo/icon centered
2. Leave some padding around the edges (icons may be masked to circles)
3. Use PNG format with transparency if desired
4. Keep the design simple and recognizable at small sizes
5. The `maskable` icons (192 and 512) should have extra padding as they may be cropped to various shapes

## Quick Generation

You can generate all sizes from a single 512x512 source image using ImageMagick:

```bash
# Install ImageMagick if needed: brew install imagemagick

# From a 512x512 source image
for size in 72 96 128 144 152 180 192 384 512; do
    convert source-512.png -resize ${size}x${size} icon-${size}.png
done
```

Or use an online tool like:

- <https://realfavicongenerator.net/>
- <https://www.pwabuilder.com/imageGenerator>
