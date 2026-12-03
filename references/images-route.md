# Screenshots route: how it works and how to refine it

## config.json

```json
{"original_family": "", "weight": 400, "style": "normal",
 "images": [
   {"path": "/abs/path/caps-1.png", "text": "ABCDEFGHIJ"},
   {"path": "/abs/path/caps-2.png", "text": "KLMNOPQRS"},
   {"path": "/abs/path/mixed.png",  "text": "Hamburg Quiz 2024"},
   {"path": "/abs/path/punct.png",  "text": ".…,:;!?()[]",
    "groups": [[0], [1, 2, 3], [4], [5, 6], [7, 8], [9, 10], [11, 12], [13], [14], [15], [16]]}
 ],
 "cap_em": 0.7,
 "x_height_ratio": null}
```

- `original_family`: the original font's name if known (only used to stop the clone reusing it); the clone's own name is given to `build --name`.
- One line of text per image, in reading order. Spaces in `text` mark word gaps.
- `groups` is only needed when automatic matching fails. Indices are the components the error lists, left to right; each inner list is one character.
- `cap_em` only sets the clone's overall size per em (how big it looks at a given font-size). If the person knows the original's size in CSS, tune it so they match.

## What it does

1. **Cuts the glyphs out.**
   - **Ignores:** specks smaller than about (2% of the image height) squared, such as labels and noise.
   - **Drops:** shapes cut by the left or right edge, such as a neighbouring letter the screenshot cut off. Both are printed.
   - **Merges stacked shapes:** i and j dots, colon, !, ? and accents.
   - **Multi-part characters:** `" “ ” „ « » … % ‰` take that many side-by-side shapes, in reading order.
   - **Too many shapes:** it merges only neighbours whose boxes overlap, such as a detached K arm. If none overlap, it stops and asks for `groups`, and never guesses.
   - **Too few shapes:** it splits the widest shape at its thinnest column (letters that touch).
   - Anti-aliased edge pixels go to the nearest shape.
   - **Wrong-assignment check:** `glyph-sheet.png` shows every shape with its character. It flags shapes that can't be right, such as one more than 2.3× a typical letter's width, a "letter" thinner than a speck, a lowercase letter or comma that's too tall, or anything reaching far above the capitals. Read the sheet every time: the overlay re-sets the same shapes, so it can't see a wrong assignment.
   - `fontcloner images_route components config.json` lists the shapes, numbered, to write `groups`. A shape left out of `groups` is dropped.
2. **Measures each image to sub-pixel accuracy.**
   - Baseline: the outer bottom edge of flat-bottomed letters (E F H I K L M N P R T X Z h i k l m n r x z 1 2 4 7; 3-9 are dropped when the numbers are old-style).
   - Cap height: the outer top edge of flat-topped capitals.
   - x-height: the top edge of v w x y z.
3. **Sizes every image** (font units per pixel), in this order:
   1. Images with capitals: cap height = `cap_em`.
   2. Lowercase: the x-height to cap-height ratio measured on any image that shows both. Without one, `x_height_ratio` from the config, else 0.70 with a WARNING.
   3. Shared characters: when the same character appears in two images, the ratio of its ink area links their scales. This is the most precise link (0.1%).
   4. Numbers: lining figures (all the same height) are sized to cap height. Old-style figures (heights vary by more than 15%) are sized by matching stroke thickness to the letters.
   5. Punctuation-only images: stroke thickness, or "!" at cap height.
4. **Spacing.**
   - Every gap between neighbours equals the right side of one letter plus the left side of the next. All gaps are solved together by least squares, with a weak shape-based prior that fills sides never seen next to anything: open sides like A, V and T get less space than straight ones.
   - Word gaps give the space width; without any, 0.25 em with a WARNING.
   - No kerning.
5. **Keeps the sharpest copy** of each character (most pixels per unit) and writes the same capture folder format as the website route.

## Refining by hand (when the warnings matter)

These are the tricks used on the first manual clone. Use them when there is no mixed image and the lowercase size really matters.
- **Stems:** horizontal coverage sums through vertical stems give sub-pixel stroke widths. In one font, lowercase stems are about 93 to 97% of capital stems, and figure stems about 95 to 97%. The ratio between two images of the same group equals their scale ratio.
- **Arch heights:** n, m and h share the same arch. The ratio of their arch heights between two images links their scales; this agreed with stems to 0.05% on the first manual clone.
- **Ascender check:** the ascender (l, h, b, d tallest point) is usually 2 to 5% above cap height. A result far outside that means the x-height ratio is off.
- **Native-resolution images:** a PNG that was never resized pins absolute scale. Two unresized screenshots taken the same way share one scale.
- Pass anything you change as `x_height_ratio` / `cap_em`, or edit `meta.json` directly (each glyph has `units_per_px`, `ox`, `by`, `adv_units`). Then re-run trace, build and the overlay.
