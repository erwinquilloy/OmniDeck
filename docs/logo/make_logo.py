#!/usr/bin/env python3
"""Build docs/logo/omnideck-logo-{dark,light}.png: the mark (omnideck-mark-512.png), the word
"OmniDeck" and the line of supported firmware under it.

    python docs/logo/make_logo.py <fonts folder>

Fonts (SIL Open Font License, not in the repository): BarlowCondensed-SemiBold.ttf and
Barlow-Medium.ttf from https://github.com/google/fonts/tree/main/ofl/barlowcondensed and
.../ofl/barlow.
"""
import os
import sys
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = sys.argv[1]
TAGLINE = 'ARDUPILOT · PX4 · INAV · BETAFLIGHT'
SCHEMES = {
    'dark': ((242, 245, 248), (255, 194, 26), (169, 180, 191)),    # Omni, Deck, tagline
    'light': ((20, 25, 31), (31, 111, 194), (74, 85, 98)),
}

CAP = 170          # cap height of "OmniDeck", px
SUB_CAP = 26       # cap height of the tagline
GAP = 34           # wordmark baseline to the top of the tagline
SPLIT = 18         # space between "Omni" and "Deck"
PAD = 6            # canvas margin


def font_for_cap(path, cap, probe):
    for size in range(10, 600):
        f = ImageFont.truetype(path, size)
        b = f.getbbox(probe)
        if b[3] - b[1] >= cap:
            return f
    raise ValueError(path)


def tracked(draw, x, y, text, font, fill, track):
    """text with extra space after each character; returns the width drawn"""
    x0 = x
    for ch in text:
        if draw is not None:
            draw.text((x, y), ch, font=font, fill=fill)
        x += font.getlength(ch) + track
    return x - track - x0


def build(scheme):
    c_omni, c_deck, c_sub = SCHEMES[scheme]
    big = font_for_cap(os.path.join(FONTS, 'BarlowCondensed-SemiBold.ttf'), CAP, 'O')
    sub = font_for_cap(os.path.join(FONTS, 'Barlow-Medium.ttf'), SUB_CAP, 'A')
    ob, db = big.getbbox('Omni'), big.getbbox('Deck')
    word_w = (ob[2] - ob[0]) + SPLIT + (db[2] - db[0])
    # tracking so the tagline is as wide as the wordmark
    plain = tracked(None, 0, 0, TAGLINE, sub, None, 0)
    track = (word_w - plain) / (len(TAGLINE) - 1)
    top = big.getbbox('O')[1]
    sub_top = sub.getbbox('A')[1]
    text_h = CAP + GAP + SUB_CAP
    mark_h = text_h + 2 * 14                     # the mark a little taller than the text block
    mark = Image.open(os.path.join(HERE, 'omnideck-mark-512.png')).convert('RGBA')
    mark = mark.crop(mark.getbbox()).resize((mark_h, mark_h), Image.LANCZOS)
    tx = PAD + mark_h + int(mark_h * 0.22)
    W = tx + word_w + PAD
    H = mark_h + 2 * PAD
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    im.alpha_composite(mark, (PAD, PAD))
    d = ImageDraw.Draw(im)
    y_word = PAD + (mark_h - text_h) // 2
    d.text((tx - ob[0], y_word - top), 'Omni', font=big, fill=c_omni)
    d.text((tx + (ob[2] - ob[0]) + SPLIT - db[0], y_word - top), 'Deck', font=big, fill=c_deck)
    tracked(d, tx, y_word + CAP + GAP - sub_top, TAGLINE, sub, c_sub, track)
    out = os.path.join(HERE, 'omnideck-logo-%s.png' % scheme)
    im.save(out, optimize=True)
    print(out, im.size)


for s in SCHEMES:
    build(s)
