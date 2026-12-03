---
name: font-cloner
description: Find and clone a font. Point it at a website ("I like this website's font"), a font name, or screenshots of a font. It reads the site's code to find the exact font, checks Google Fonts, Fontsource and Fontshare for a free legal version and downloads that if there is one, and otherwise clones it. It captures every character straight from the website at 1000 px per em with the font's real spacing, kerning and line height, or traces screenshots as the fallback. It then builds .otf/.ttf/.woff2 files under a new name, makes a type-tester page, and proves the match with overlays, a real-browser side-by-side and blind reviewer sheets. Works on macOS, Windows and Linux. Use when the user says "FontCloner", "/font-cloner", "clone this font", "copy the font on this website", "what font is this site using", "I like this website's font", "make me a font from these screenshots", "trace this font", or gives a site and asks for its font. Also triggers on "font-cloner setup".
---

# FontCloner

A website, font name or screenshots go in. The exact font comes out: the free version if one exists, otherwise a clone with proof.

## Running the scripts

Every script runs through one launcher, `scripts/fontcloner.py`, with the system Python:

| Where | Command |
|---|---|
| macOS, Linux, and Git Bash on Windows (Claude Code's usual shell there) | `"${CLAUDE_SKILL_DIR}/scripts/fontcloner" <script> [args]` |
| Windows PowerShell or Command Prompt | `& "${CLAUDE_SKILL_DIR}/scripts/fontcloner.cmd" <script> [args]` (cmd: drop the `& `) |
| Anywhere, if those fail | `python3 "${CLAUDE_SKILL_DIR}/scripts/fontcloner.py" <script> [args]` (Windows: `py -3` or `python`) |

Write the full path every time. Below it's shortened to `fontcloner`. Never type a bare `fc`, which is a different built-in shell command. Quote every path: Windows user folders often have spaces.

**First use on a machine.** Install before anything else, as its own step, with a long timeout (about 4 minutes, once):

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/install.py"   # Windows: py -3 ...; run in the background or with timeout 600000; wait for "font-cloner ready"
```

- It installs Python packages, a headless Chromium, and potrace (Homebrew on a Mac, the official download on Windows, apt on Linux if they want speed).
- Everything goes into `~/.font-cloner` (Windows: `C:\Users\<you>\.font-cloner`; change it with `FONT_CLONER_HOME`), never into the user's own Python. About 1 GB with the browser.
- It needs Python 3.9+. No Python? Tell them to install it from python.org (on Windows, tick "Add python.exe to PATH"), then carry on.
- If the install doesn't finish, the launcher notices (there's no `.ready` marker) and tries again; for a full re-install, run install.py again. "font-cloner setup" means run it.

## How good it is (measured, see references/accuracy.md)

| Route | Shapes vs the real font file | Spacing, kerning, line height |
|---|---|---|
| Website (default) | median 0.1 to 0.5% of the ink differs (Playfair, Lora, Lora Italic, Space Grotesk) | exact: every width, every kerning pair, ascent, descent, line gap |
| Screenshots only | 98.7 to 99.4% ink match on real screenshots | estimated from the gaps in the images, no kerning |

**Always prefer a website.** Screenshots are the fallback.

## Never fail quietly

The website route can't work on every site: some block automated browsers, some draw their text inside images, and some fonts never load outside a real browser. When that happens, the person should hear it straight away and be asked for screenshots, never left with silence, a half-finished clone or a vague error.

**Switch to screenshots when:**
- any command prints `SWITCH TO SCREENSHOTS:` (exit code 6). That covers a site that won't load, an error status like 403, a bot check page, a page with no readable text, and a font that never loads.
- find_fonts prints the NOTE about system fonts and the font they mean isn't in its list (it's inside an image, logo or video).
- the same step fails twice for any other reason you can't fix.

Never work around a block (fake logins, other browsers, downloading the font file). Say in one line what happened, in plain words, then ask:

> "That site won't let me read its font automatically ([the reason, in plain words]). No problem, I can clone it from screenshots instead. Can you send me a few?
> - One line of text per screenshot, as big as you can get it (zoom the page in first)
> - Plain background, no photos behind the text
> - Between them: every capital, every lowercase letter, the numbers and any punctuation you need
> - One line with capitals and lowercase together, like "Hamburg Quiz"
> - Put the numbers and punctuation on a line with 2 or 3 capital letters, like "H 0123456789 H"
> - Save them as PNG files in a folder and send me the folder"

Then go to "Fallback: screenshots / images only" below. Never skip its checks.

## The flow

Talk in plain chat and keep each step short. Ask questions as plain text in your message rather than a popup question tool, unless the person prefers the popups.

### 1. Ask what they've got

"Do you have a website that uses it, the font's name, or screenshots of it?" Any of the three works. A website is best by far: it gives the exact version the person saw, with real spacing and kerning.

### 2. Website → find the font

```bash
fontcloner find_fonts "<url>" --out "<work>/find"
```

For every font the page actually renders text in, it lists:
- The family that really renders, not just the first name in the CSS list
- Weight, style, sizes and elements, with sample text
- The weights and styles the page declares for that family
- System fonts, marked "not a web font"

It saves `page.png` plus one `font-N.png` crop per font. Read the crops first (a fixed header can end up in a crop), then show them and ask which one they mean. For example: "the big serif in the headings (Trust, 400 and 600) or the body font (Inter)?"

Name detective work when the family name looks odd:
- **Bundler aliases** (`__Inter_d65c78`, `Inter Fallback`) are already cleaned in the "clean name".
- **Where the files come from:**
  - `fonts.gstatic.com` means a Google font.
  - `use.typekit.net` means Adobe Fonts.
  - Files on the site's own domain mean it's self-hosted, often a paid font.
- **Still unclear** (a site-specific alias like "Trust"): web-search the name with the site and "font" to find the real family and foundry. Say what you found and how sure you are.

### 3. Free version? Check automatically, before anything else

```bash
fontcloner check_free "<real family name>"
```

| Exit | Meaning | Do |
|---|---|---|
| 0 | An exact free version exists | Don't clone. Ask where to save it, run with `--download "<folder>"`, give the licence in plain words (it's printed), list the files, offer to open them for install. |
| 5 | Only a close name matched (e.g. "Inter Variable" vs "Inter") | Compare the two by eye, then add `--accept-close --download "<folder>"` if they're the same font. |
| 3 | No free version: probably paid | Go to step 4. |
| 4 | Couldn't check (a catalogue was unreachable) | Try again before treating it as paid. |

Downloaded Google fonts are the official variable files, such as `Inter[opsz,wght].ttf`. Quote those names in the shell because of the `[ ]`.

### 4. Not free → set up the clone (one message, with defaults they can just say yes to)

Propose a ready plan and ask "good to go, or change anything?":

1. **Weights and styles:** every one the page declares (from step 2). They can drop some. Never clone a weight the page doesn't have: the browser would fake it, and `capture` refuses.
2. **Characters:** the full keyboard set (letters, numbers, all punctuation and symbols), `basic+typographic`. Offer "plus accented letters like é ü ñ" (`basic+typographic+accents`) if the site's text isn't English. A literal list also works: `--chars ":ABCabc123"`.
3. **New name:** suggest one that doesn't reuse the original's name (build refuses if it does).
4. **Where to save it:** suggest `~/Fonts/<New Name>` (Windows: `C:\Users\<you>\Fonts\<New Name>`). Don't assume a folder exists.

Add the one licensing line from "Paid fonts and the law" below, once, then carry on.

### 5. Clone

```bash
fontcloner clone "<url>" --family "<family exactly as find_fonts printed it>" --name "<New Name>" \
   --out "<their folder>" --weights 400,600 [--styles normal,italic] [--chars basic+typographic] [--size 16]
```

- Every weight × style is attempted.
- Combinations the page doesn't have are skipped and listed; the rest still build.
- For each one it runs capture → trace → build → verify, then prints a summary.
- It takes under a minute per style.
- Run it in the background or with a 10-minute timeout when there are several weights.

**Optical sizing.** If capture prints "this font changes shape with size", the font is a variable font with an optical-size axis: big text and small text are different designs. Ask which use matters (the headings' size, or the body text's size from step 2), then run again with `--size <that css px>`. Without `--size` you get the large-size design.

Steps, if one needs running alone:

| Step | Command | Output |
|---|---|---|
| Capture | `fontcloner capture <url> --family F --weight W [--style italic] [--size N] --out <work>` | `glyphs/U+XXXX.png` (each character at about 1000 px per em, white on black) and `meta.json` (exact widths, kerning, metrics) |
| Trace | `fontcloner trace <work>` | `outlines.json` |
| Build | `fontcloner build <work> --name N --out <fonts>` | `N-Style.otf/.ttf/.woff2`, and `<work>/built.json` |
| Verify | `fontcloner verify <work> <fonts> --out <proof>` | `verify.md`, `browser-side-by-side.png`, `browser-overlay.png`, `glyphs-weakest.png` |

`--mode dom` forces the screenshot fallback for capture. Auto mode does this by itself if canvas text fails.

### 6. Check it yourself, then prove it

1. **Look at the proof images** with Read:
   - `browser-side-by-side.png`: original vs clone, same text, same browser.
   - `glyphs-weakest.png`: the 12 least-matched characters, as capture | clone | difference.

   Healthy numbers are a glyph median under 0.5%, a browser ink match of 98% or more, and OTS pass. If verify prints **LOW MATCH**, don't deliver it as a match: say so plainly and find the cause first. The browser text only uses characters the clone has, so missing characters never skew it.
2. **Blind review** (do it unless they said skip):

   ```bash
   fontcloner blind_sheets <work> "<path of the built .otf>" --out <proof>/blind --key <work>/blind-key.json
   ```

   - It makes 3 sheets (all the pairs split between them). Keep the key outside the sheets folder.
   - Give each sheet to its own subagent, all 3 at once in one message, on the Sonnet model (`model: "sonnet"`) with a Read tool for images. Never more than 3.
   - Brief them as type QA reviewers: "each cell shows the same character twice, A and B; one is a reference and one a reproduction; find every pair that does not look identical, crop and zoom to check, ignore anti-aliasing". Don't tell them which is real or that there are controls.
   - Each sheet hides one deliberately altered control. Score against the key: controls caught (proves the reviewers really look), and real pairs flagged.
   - Measure every real pair that gets flagged before calling it a problem. Reviewers often flag 1-pixel rendering differences.
3. **If something is genuinely off,** fix the cause (see references/lessons.md), rebuild and verify again. Never label anything "fixed" or "perfect" before the person has seen it.

### 7. Deliver

- **The font files** and where they are (`<out>/fonts/`): `.otf` for apps on Mac and Windows, `.ttf` for older apps, `.woff2` for websites.
- **The type tester:** `<out>/specimen.html`, every weight, type over the text, size slider. Open it for them (macOS `open`, Windows `start ""`, Linux `xdg-open`).
- **The proof:**
  - The side-by-side image
  - The numbers in one or two lines
  - The blind review result, e.g. "4 reviewers, 3 of 3 hidden controls caught, no real differences"
- **Anything not covered:**
  - Characters the font doesn't have (`missing` in meta.json)
  - Ligatures: fi and fl are set as separate letters; capture notes when the original has them
  - The optical size used, if any
  - Other variable axes, which are captured at the site's default
- **Install:** offer `fontcloner install_fonts "<out>/fonts"`. On a Mac it opens Font Book, on Windows the font viewer (they click Install in each); on Linux add `--install` to copy them into `~/.local/share/fonts`.
- `<out>/work/` can be deleted. Keep it if they may want a rebuild.

## Fallback: screenshots / images only

Use this when there's no website, or the website route said `SWITCH TO SCREENSHOTS`.

1. **Ask for good images** (the message in "Never fail quietly" covers it):
   - One line of text per image.
   - Light text on dark or dark text on light; a transparent background is fine.
   - As big and sharp as possible: PNG, with capitals at least 150 px tall.
   - The alphabet split across a few images.
   - **One image with capitals and lowercase together** (e.g. "Hamburg Quiz 2024"), so lowercase size is measured instead of estimated.
   - **Numbers and punctuation on a line with a few capitals** ("H 0123456789 H"). Alone, their size has to be guessed, and it can be 40% or more off.
   - A few words with spaces, so the word space is measured.

   Images pasted into chat may not exist as files: ask them to drop the files in a folder and give you the path.
2. **Check every image before anything else:**

   ```bash
   fontcloner images_route check "<their folder>"
   ```

   Each image comes back GOOD, OK (usable, could be better) or REDO, with the reason: too small, blurry, two lines in one image, a busy background, low contrast, tilted, a missing file. If any image is REDO, stop and ask for a new one, saying exactly what to change in that image ("image 3 is blurry: zoom the page in and screenshot it again"). Don't clone from a REDO image.
3. **Write `config.json`** after looking at every image: each image's path and its text in reading order. The format is in references/images-route.md. Then check the set as a whole:

   ```bash
   fontcloner images_route check config.json
   ```

   | Exit | Means | Do |
   |---|---|---|
   | 0, READY | every image is good and the set covers the font | go on |
   | 7, NOT READY | an image is REDO, or (FIX) its shapes don't match the text you typed | ask for the REDO images again; fix your typed text or `groups` for FIX |
   | 8, INCOMPLETE | the images are fine but characters are MISSING, or numbers or punctuation have no letters beside them (SIZE GUESSED) | ask for those, or check they're happy to go ahead without them |

   It also says when shapes had to be merged or split by guesswork: check those letters on the glyph sheet. To see the shapes the script finds:

   ```bash
   fontcloner images_route components config.json
   ```
4. **Run it:**

   ```bash
   fontcloner images_route capture config.json --out <work>
   ```

   - It automatically drops shapes cut off by the image edge and tiny specks.
   - It merges dots, colons, detached arms and multi-part marks (`" “ ” « » …`), and splits letters that touch.
   - If it can't match shapes to text, it prints them: add `"groups"` for that image (one list of shape numbers per character; leave a shape out to drop it) and rerun.
5. **Read `<work>/glyph-sheet.png`. This step is essential.** It shows every captured shape with the character it was assigned to, and it's the only check that catches a wrong assignment, like two letters glued together or a speck taken as a comma. Also read every WARNING. Fix wrong ones with `groups`, and pass on the ones that matter, e.g. "lowercase size is estimated: send one mixed screenshot to fix it".
6. **Then build and check:**

   ```bash
   fontcloner trace <work>
   fontcloner build <work> --name "<New Name>" --out <fonts>
   fontcloner images_route overlay <work> "<path of the built .otf>" --out <proof>
   fontcloner blind_sheets <work> "<path of the built .otf>" --out <proof>/blind --key <work>/blind-key.json
   fontcloner specimen <fonts> --name "<New Name>"
   ```

   The overlay re-sets each source line in the clone: `overlay-NN.png` shows the original on top and the two overlaid below (white = match, red or cyan = difference). 97% or more ink match per image is good. It can't catch a wrongly assigned letter, which is why step 4 matters.

## Paid fonts and the law

Whether to clone a paid font is the person's call: it's their project and their risk. Don't refuse, stall or ask them to justify it. Say this once, in step 4, then carry on:

> "This redraws the letters from what the site displays and never touches the font file, and the clone gets its own name. That's legal in the US: letter designs aren't protected, only the font file is."

The facts behind that line, if they ask:
- **US:** a typeface design ("typeface as typeface") can't be copyrighted (37 CFR 202.1(e); *Eltra v. Ringer*, 1978). The font file is software and is protected; *Adobe v. Southern Software* (1998) was about copying a font file's outline points. This skill never opens, saves or decodes the file: it traces rendered pixels into new outlines.
- **Other countries:** rules vary; only mention it if they ask about a specific country.
- **The foundry's licence (EULA)** binds people who bought or downloaded the font, not someone who looked at a website using it.
- **The name** is usually a trademark, which is why the clone always gets a new one.

## Rules

- **Free font found:** download it from the official source. Don't clone free fonts.
- **Paid font, no free version:** clone it if they want it (see "Paid fonts and the law"). Their call.
- **Paid font files:** never save, extract or decode them from a website, even though the browser has them. The skill renders and traces; that's the line.
- **Fake weights:** never clone a weight or style the site doesn't have. Synthetic bold or italic is not the design.
- **Naming:** the clone gets a new name. Never reuse the original family or foundry name.
- **Folders:** ask where to save. Never assume a folder exists on this machine.
- **Reporting:** report numbers as measured, along with what wasn't checked. Label comparison images neutrally ("Original", "Clone").

## Files

- `scripts/fontcloner.py`, `scripts/install.py`: the launcher and the installer (macOS, Windows, Linux). `fontcloner`, `fontcloner.cmd` and `setup.sh` are shortcuts to them.
- `scripts/specimen.py`: the type-tester page. `scripts/install_fonts.py`: opens or installs the finished fonts.
- `scripts/find_fonts.py`, `check_free.py`, `capture.py`, `trace.py`, `build.py`, `verify.py`, `blind_sheets.py`, `clone.py`: the website route.
- `scripts/images_route.py`: the screenshots route (`components`, `capture`, `overlay`).
- `scripts/compare_fonts.py`: a ground-truth test against a real font file, for testing the skill itself on a free font.
- `references/accuracy.md`: how the accuracy numbers were measured.
- `references/images-route.md`: how the screenshots route measures size, baseline and spacing, and how to refine it.
- `references/lessons.md`: what went wrong while building this, and how each step now guards against it.
