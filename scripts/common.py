"""Shared helpers for font-cloner."""
import json, os, re, unicodedata
import numpy as np
from PIL import Image

UPM = 2000

def load_gray(path):
    """image -> coverage array 0..1 (light text on dark, or dark text on light: auto-inverted)"""
    im = Image.open(path)
    if im.mode in ('RGBA', 'LA', 'P'):
        rgba = np.asarray(im.convert('RGBA')).astype(np.float64) / 255.0
        a = rgba[..., 3]
        if (a < 0.05).mean() > 0.2 and (a > 0.95).mean() > 0.002:
            return a                                    # text on a transparent background: the alpha IS the coverage
        im = im.convert('RGBA'); bg = Image.new('RGBA', im.size, (0, 0, 0, 255)); bg.alpha_composite(im); im = bg
    g = np.asarray(im.convert('L')).astype(np.float64) / 255.0
    if np.median(g) > 0.5:          # dark text on a light background
        g = 1.0 - g
    return g

def glyph_name(ch):
    from fontTools.agl import UV2AGL
    return UV2AGL.get(ord(ch), 'uni%04X' % ord(ch))

def char_file(ch):
    return 'U+%04X.png' % ord(ch)

def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')

WEIGHT_NAMES = {100: 'Thin', 200: 'ExtraLight', 300: 'Light', 400: 'Regular', 500: 'Medium',
                600: 'SemiBold', 700: 'Bold', 800: 'ExtraBold', 900: 'Black'}

def style_name(weight, italic):
    weight = int(weight)
    w = WEIGHT_NAMES.get(weight) or ('W%d' % weight)        # in-between weights (450, 550...) keep their number
    if italic:
        return 'Italic' if w == 'Regular' else w + ' Italic'
    return w

# character sets offered to the user
CHARSETS = {
    'basic': ''.join(chr(c) for c in range(0x21, 0x7F)),                       # every keyboard character
    'typographic': '‘’“”‚„‹›«»–—…•·¡¿€£¥¢°©®™§¶†‡×÷±¦¨¯´¸ªº¹²³¼½¾',
    'accents': ''.join(chr(c) for c in range(0xC0, 0x100) if chr(c) not in '×÷')
             + 'ŒœŠšŽžŸıłŁ',
}

def charset(spec):
    """'basic', 'basic+typographic', 'basic+typographic+accents', or a literal string prefixed with ':'"""
    if spec.startswith(':'):
        return ''.join(dict.fromkeys(spec[1:]))
    out = ''.join(CHARSETS[p] for p in spec.split('+'))
    return ''.join(dict.fromkeys(out))

def read_json(p):
    with open(p, encoding='utf-8') as f: return json.load(f)

def write_json(p, obj):
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    def conv(o):
        if isinstance(o, np.integer): return int(o)
        if isinstance(o, np.floating): return float(o)
        if isinstance(o, np.ndarray): return o.tolist()
        raise TypeError(type(o))
    with open(p, 'w', encoding='utf-8') as f: json.dump(obj, f, indent=1, ensure_ascii=False, default=conv)

def safe_name(s):
    """letters, digits and hyphens only (PostScript names and file names)"""
    return re.sub(r'[^A-Za-z0-9-]', '', s.replace(' ', ''))[:60] or 'Clone'
