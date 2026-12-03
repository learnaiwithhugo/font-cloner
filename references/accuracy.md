# Accuracy: how the numbers in SKILL.md were measured

Ground-truth test (19 Nov 2026): clone a free font from a web page **without** touching its file, then compare
the clone against the real file with `fc compare_fonts <clone.otf> <real.ttf>`.

Test font: Playfair Display (Google Fonts), loaded on a test page through Google's normal CSS link, Regular and Bold.

## Website route, canvas capture (the default)

| | Regular | Bold |
|---|---|---|
| Shape error vs real file, ink aligned (% of the glyph's ink that differs at 200 px per em) | median 0.33, 90% under 0.49, worst 1.12 | median 0.30, 90% under 0.72, worst 1.51 |
| Advance widths | identical | identical except `_` (the site served a newer version than the reference file) |
| Kerning pairs | 1,858 of 1,858, zero difference | 2,393 of 2,393, max 0.5/1000 em |
| Ascent / descent / line gap | identical | identical |
| Same text in a real browser, original vs clone | 99.08% of ink matches | 98.87% |
| Time | capture 4 s, trace 1 s, build 2 s, verify 25 s | same |

## Independent test on fonts the skill had never seen (reviewer, 19 Nov 2026)

| Clone vs real file | Shape error, median / 90th pct | Widths | Kerning | hhea |
|---|---|---|---|---|
| Lora Regular | 0.24 / 0.37 | identical | 2,537 of 2,540 pairs | identical |
| Lora Italic (vs the italic file) | 0.28 / 0.40 | identical | 2,062 of 2,064 | identical |
| Lora Bold, Bold Italic | 0.16, 0.17 | | | |
| Space Grotesk Medium | 0.47 / 0.76 | identical | 1,258 of 1,263 | identical |

Real browser, same text, original vs clone: 98.8 to 99.7% ink match. The italic angle is measured from the shapes
(-5.6 degrees, against the file's nominal -3.0).

## Optical sizing

Inter (opsz 14 to 32) is 7.2% wider per em at 16 px than at 1000 px. capture detects this and warns. With
`--size 16`, the captured word "Hamburgefonstiv" comes out 7.9% wider than the default capture, which is the 16 px design.

## Website route, screenshot fallback (`--mode dom`)

Shapes: median 0.32% (Regular), 0.30% (Bold). Kerning and metrics identical (measured from page text).

## Screenshots-only route

Six test images of the real Playfair Display Regular, each a different size (220 to 300 px per em), one mixed
line ("Hamburg fox"), old-style numbers. Results after the fixes listed in lessons.md:
- Each image's scale: within 0.5 to 0.7% of the truth (the remaining bias is overall size only).
- Baselines: within 1.5/1000 em; old-style numbers sit correctly (0 at -13.8 vs -14 real).
- Shapes, sub-pixel aligned: about 0.5 to 3%.
- Re-set on the source images: 97 to 99.7% ink match per image.
- No kerning (images can't show it reliably); spacing comes from the gaps.

Real screenshots (the 8 webp/png images the first manual clone was traced from: caps, numbers, punctuation, lowercase, a
cut-off sliver, a faint label): all 96 glyphs assigned correctly (checked on glyph-sheet.png), and 98.7 to 99.4%
ink match per image.

## Why the website route is so much better

The browser draws each character at a known size (1000 px per em) on a known origin, so nothing about size,
baseline or position has to be inferred, and `measureText` returns the font's own advance widths, kerning
(width with kerning on minus off), ascent and descent. The only approximation is tracing an anti-aliased bitmap
at about 3000 px per em.
