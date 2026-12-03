# Lessons (what went wrong while building this, and the guard now in place)

From the first manual clone (4 Nov 2026) and building the skill (19 Nov 2026).

| What happened | Guard |
|---|---|
| Screenshots of capitals and of lowercase were never in the same image, so lowercase size had to be guessed. A later test against the real website showed the guess was right, but it was a guess. | Website route measures it exactly. Images route asks for one mixed image and warns when it estimates. |
| The specimen that was cloned turned out to be a different cut from the one on the site the person cared about (same stems, hairlines 30% thicker: a text cut vs a display cut). | Capture from the site they actually care about. In verify, compare against that site. |
| Letter spacing was inferred from gaps and drifted up to 1 px across a 2,000 px line from whole-unit rounding and duplicate letters. | Website route reads real advance widths and kerning. Images route solves all gaps jointly (least squares). |
| A rasterizer filled one extra sub-pixel along every edge (OpenCV fillPoly), inflating every comparison by about 0.5%. | `raster.py` point-samples sub-pixel centres. Tested on a rectangle of known area. |
| The checking rasterizer used even-odd fill, so overlapping contours in real fonts (4, $, Y) showed as holes and looked like 9% errors. | Non-zero winding, like browsers and FreeType. |
| TrueType outlines (implied on-curve points, components) crashed the checker. | `record_glyph()` goes through BasePen, which decomposes everything to cubics. |
| Kerning was scanned only for some characters, so pairs with curly quotes, the ellipsis and the space were missing. | Every captured character plus the space is scanned. |
| The free-font check treated "Playfair Display" and "Playfair" as one font because it ignored the word "Display". | Exact names first. Loose matches (dropping only Variable/Web) are suggestions to check visually. |
| A dot was assigned to the wrong letter (an i-dot from the line above went to a letter below). | Stacked-shape merging works per line image; each image is one line. |
| Old-style figures were sized to cap height and their baseline came from the descending 4 and 7. | Detects old-style (heights vary >15%), sizes by stroke thickness, takes the baseline from 0 1 2. |
| The cap height read about 0.8% short because a median across columns included H's crossbar. | Edges use the outermost cluster of column edges. |
| Letters that touch in an image merged into one shape. | Split the widest shape at its thinnest column until the count matches. |
| A script named `inspect.py` broke numpy (it shadows the standard library). | Script names avoid standard module names. |
| Asking for a weight the page doesn't have gives a browser-faked (synthetic) bold. | `capture` refuses unless the page has that face (`--allow-synthetic` overrides). |
| Pasted chat images had no file on disk. | Ask for files in a folder. |
| The wrong dev-server config was picked up from another project's launch.json when previewing. | verify drives its own headless browser; no dev server needed. |
| Blind reviewers flagged real pairs that measured within a fifth of a pixel. | Hidden controls show whether reviewers really look. Flags are measured before being called problems. |
| (review) `font-weight: normal` / `bold` keywords made self-hosted faces look missing, so capture refused. | Keywords map to 400 and 700; ranges and oblique are handled. |
| (review) A character list without H dropped to the slower fallback and lost cap and x-height. | Any inked glyph proves canvas works; H and x are measured even when not requested. |
| (review) A killed first install left a half-built environment that was never retried. | setup.sh writes `.ready` last; the wrapper re-runs setup until it exists. SKILL.md says to install first with a long timeout. |
| (review) `fc` is a built-in shell command. | The wrapper is `fontcloner`, always called by its full path. |
| (review) Variable fonts with optical sizing were captured at their large-size design (7% narrower than at 16 px), and verify at 72 px couldn't see it. | capture measures width per em at 16 and 1000 px and warns. `--size N` pins the optical size in capture and verify. |
| (review) find_fonts reported the first name in the CSS list (or nothing, if it started with a system font) and only scanned some tags. | Walks the list to the font that is actually loaded, scans every element (inputs too), marks system fonts and lists declared faces. |
| (review) An offline catalogue looked like "paid font", so a free font could get cloned. | check_free exits 4 for "couldn't check" and 5 for a close-name match. |
| (review) `--italic` meant normal plus italic everywhere, and one missing face aborted everything. | `--styles`; missing combinations are skipped and listed. |
| (review) Weight names rounded 450 to Regular (banker's rounding), so files overwrote each other. | Exact names for 100 to 900; others become W450 and similar. Duplicate tags are refused. |
| (review) verify picked font files by style name only, so it could verify another clone in the same folder. | build writes `built.json`; verify uses exactly those files. |
| (review) In the screenshots route, a cut-off sliver became "W", W and X were glued into "X", and label specks merged into quotes. The overlay re-set the same wrong glyphs and reported 99%. | Edge shapes and specks dropped; known multi-part characters; merging only overlapping boxes, else ask; impossible-shape warnings; `glyph-sheet.png`, which the agent must Read. |
| (review) The overlay started each line at the first faint pixel (compression ringing), showing false 84% matches. | The line starts at the first assigned glyph's measured edge; ink edges ignore coverage under 10%; the best shift is reported. |
| (review) TrueType side bearings didn't equal the glyf xMin (off-curve points). | TTF hmtx uses the recalculated glyph xMin. |
| (4 Dec 2026) The installer and wrapper were bash only, and text files used the system encoding, so Windows couldn't run it (cp1252 can't write “ ” … into meta.json). | `install.py` and `fontcloner.py` do everything in Python on macOS, Windows and Linux; the launcher sets UTF-8 and every text file is opened as UTF-8. Windows gets the official potrace build. CI clones Lora on all three. |
| (4 Dec 2026) Claude stopped before cloning a paid font because it wasn't sure it was allowed, and only carried on once told it was legal. | SKILL.md has "Paid fonts and the law": the actual rules (US, UK, EU), the one line to say, and that it's the person's call. |
| (4 Dec 2026) Blind review used up to 4 agents on 24-pair sheets. | 3 sheets, 3 Sonnet reviewers at once. Tested on Lora: all 3 reviewers caught their hidden control; the 2 real-pair flags were 1 to 2 px and marked marginal by the reviewers. About 185k Sonnet tokens per reviewer. |
| (4 Dec 2026) When the website route couldn't work (blocked site, bot check, font never loading, text in images) the scripts stopped with different errors and nothing told the agent what to do next. | Every one prints `SWITCH TO SCREENSHOTS: <reason>` and exits 6; SKILL.md says what to tell the person and the exact screenshots to ask for. Tested: unreachable site, HTTP 403, bot check, image-only page, font that never loads, and clone on a blocked site. |
| (4 Dec 2026) Bad screenshots were only found out after cloning (or never). | `images_route check` tests each image first (size, blur, one line, background, contrast, tilt) and then the set (missing characters, mixed caps and lowercase, shapes vs typed text). Tested on 10 made-up good and bad images: every bad one caught, no false alarms on the good ones. |
| (4 Dec 2026) Numbers and punctuation in an image with no letters had their size guessed: on a Lora test, 3, 5, 7 and ; came out 40 to 70% off. | The checker flags it (SIZE GUESSED) and asks for the line with 2 or 3 capitals added; with them the worst character was 8% off. |
| (4 Dec 2026) On a shared connection GitHub refused the Google Fonts download (rate limit), and the Fontsource fallback saved 127 files: every language subset in every format. | The fallback saves one Latin .ttf and .woff2 per weight and style with plain names, and says why. |
| (4 Dec 2026) On Linux (no native potrace) the pure-Python tracer crashed with a maths error on some letters, stopping the whole clone. | A letter that trips it is retraced without the curve-joining step (same outline, a few more points). Tested on the Lora italic: all 138 glyphs traced. |
| (4 Dec 2026) The pure-Python tracer (used when native potrace is missing, so most Linux machines) traced the background box, not the letters: it flips its input. CI still showed green because nothing failed on a bad match. | The tracer now passes the image the way it expects; forced on, it gives the same numbers as native (99.31% / 99.01% on Lora). CI now fails on any LOW MATCH. |
