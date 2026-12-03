# Font Cloner

A Claude skill that finds any website's font and gets it for you.

Paste in a website. Claude reads the page, finds the exact font, and:

- **If it's free** (Google Fonts, Fontsource, Fontshare): downloads the real files from the official source.
- **If it's not:** draws every letter in a hidden browser, traces it, and builds your own font file under a new name (.otf, .ttf and .woff2), with a page to try it out and side-by-side proof of how close it is.

No website? Screenshots of the font work too.

## Install

Paste this into Claude Code:

> Install the font-cloner skill from https://github.com/learnaiwithhugo/font-cloner into my Claude skills folder, then run its setup.

That's it. Then say "clone the font on [website]".

<details>
<summary>What Claude does when you ask it to install (or do it yourself)</summary>

1. Clone this repo into your skills folder:
   - macOS / Linux: `git clone https://github.com/learnaiwithhugo/font-cloner ~/.claude/skills/font-cloner`
   - Windows: `git clone https://github.com/learnaiwithhugo/font-cloner "%USERPROFILE%\.claude\skills\font-cloner"`
2. Run the setup once (about 4 minutes):
   - macOS / Linux: `python3 ~/.claude/skills/font-cloner/scripts/install.py`
   - Windows: `py -3 "%USERPROFILE%\.claude\skills\font-cloner\scripts\install.py"`
3. Start a new Claude Code chat so it picks up the skill.

</details>

## What you need

- Claude Code on macOS, Windows or Linux
- Python 3.9 or newer ([python.org](https://www.python.org/downloads/); on Windows tick "Add python.exe to PATH")
- About 1 GB of space (a headless browser and some Python tools, kept in `~/.font-cloner`, away from everything else)

Everything runs on your own computer. No paid tools, no API keys.

## How close it gets

Tested on free fonts, where the clone can be checked against the real file:

| From | Letter shapes | Spacing and kerning |
|---|---|---|
| A website | within 0.1 to 0.5% | identical |
| Screenshots only | 98.7 to 99.4% match | estimated from the gaps |

## Paid fonts

The skill never downloads, saves or opens a paid font's file. It redraws the letters from what the website shows, and the clone always gets its own name. In the US, letter designs aren't protected by copyright, only the font file is.
