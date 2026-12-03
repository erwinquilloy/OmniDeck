#!/usr/bin/env python3
"""The example lists for "Params page" = User: lists/<key>_example.txt, each the built-in list it
stands for, in the pilot's list format (params.lua P.UL), and lists/<key>_sample.txt, short lists of
what people change at the field (hand-written in tools/list_samples/). A pilot copies one to
lists/<key>.txt and edits that copy; an update replaces these, never the pilot's files.

    python tools/gen_list_examples.py

EdgeTX: targets/edgetx/WIDGETS/OmniDeck/lists/ (also px4_copter / px4_plane, from tools/px4lists)
Ethos:  targets/ethos/lists/ (one folder for X20 and X18: /scripts/omnideck/lists/)
"""
import os

from lupa import lua54

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
SRC = os.path.join(ROOT, 'targets', 'edgetx', 'WIDGETS', 'OmniDeck')   # the lists are the same on every target
OUT = {'edgetx': os.path.join(SRC, 'lists'), 'ethos': os.path.join(ROOT, 'targets', 'ethos', 'lists')}

KINDS = [   # key, file, what it is for, the note on names that are not in the list
    ('ap_plane', 'plist.lua', 'ArduPilot plane and quadplane',
     'Any other ArduPilot parameter works too (ArduPilot checks its range). Q_ names show only\n'
     '#        when Q_ENABLE is 1.'),
    ('ap_copter', 'cplist.lua', 'ArduPilot copter and helicopter',
     'Any other ArduPilot parameter works too (ArduPilot checks its range).'),
    ('ap_rover', 'rplist.lua', 'ArduPilot rover and boat',
     'Any other ArduPilot parameter works too (ArduPilot checks its range).'),
    ('inav', 'iplist.lua', 'INAV',
     'Any other INAV setting works too, by its CLI name (INAV gives its range and option names).'),
    ('bf', 'bfplist.lua', 'Betaflight',
     'Only the settings below: Betaflight has no settings by name over the radio link. Betaflight\n'
     '#        4.5 calls the D_MAX rows d_min_roll, d_min_pitch, d_min_yaw.'),
]

HEADER = '''# OmniDeck PARAMS page: an example list for {what} (the built-in list as it ships)
#
# Your own list: copy this file to {key}.txt in this folder (lists/), edit the copy, and set
# OmniDeck Setup > "Params page" to "User". OmniDeck then shows your list for {what},
# and the built-in list for anything else. An update replaces this example, never your {key}.txt.
#   EdgeTX: /WIDGETS/OmniDeck/lists/   Ethos: /scripts/omnideck/lists/
# Restart the radio (or reselect the model) after editing.
#
#   [TAB]               the rows below go to this tab (at most 14 tabs, 12 characters each)
#   [TAB] flight        ...and may be changed in flight ("Params: edit in flight" = "Gains and trim")
#   NAME | label | step | min | max | unit
#        only NAME is needed. A name from the built-in list keeps its options, range and whether it
#        can be changed in flight; a label, step or unit here replaces its own{minmax}.
#        {note}
# Lines starting with # are skipped. At most 100 rows; a line that can't be read is skipped (the
# PARAMS page says how many, and the first one's line number).
'''

PX4_HEADER = '''# OmniDeck PARAMS page: an example list for PX4 {kind}s (the built-in list as it ships; EdgeTX)
# Made from the PX4 1.17.0 parameter reference.
#
# Your own list: copy this file to px4_{kind}.txt in this folder (lists/), edit the copy, and set
# OmniDeck Setup > "Params page" to "User". OmniDeck then shows your list for PX4 {kind}s (a VTOL
# uses px4_plane.txt and px4_copter.txt), and the built-in list for anything else. An update
# replaces this example, never your px4_{kind}.txt. /WIDGETS/OmniDeck/lists/
# Restart the radio (or reselect the model) after editing.
#
#   [TAB]            the rows below go to this tab (max 14 tabs)
#   [TAB] flight     these rows may be changed in flight ("Params: edit in flight" = "Gains and trim")
#   NAME | label | step | min | max | unit | options
#                    only NAME is needed (16 characters at most). options: value:name pairs, e.g.
#                    1:Hold,2:Return. Without min/max the wheel is not limited (PX4 checks nothing).
# Lines starting with # are skipped. At most 100 rows; lines that can't be read are skipped (the
# Sensor check page shows how many). Whole-number and decimal parameters are told apart by what
# the aircraft reports, so a row works for either.
'''


def fmt(v):
    if v is None:
        return ''
    v = float(v)
    return str(int(v)) if v == int(v) else ('%g' % v)


def rows(fname):
    L = lua54.LuaRuntime()
    m = L.execute(open(os.path.join(SRC, fname), encoding='utf-8').read())
    if fname == 'bfplist.lua':
        m.forVersion(47)          # 2025.12 / 2026.6 names (d_max_*)
        m = m.rows
    out = []
    for i in range(1, len(m) + 1):
        r = m[i]
        out.append((r[1], r[2], r[3], r[7]))
    return out


def write(folder, name, text):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name), 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def main():
    for key, fname, what, note in KINDS:
        lines = [HEADER.format(what=what, key=key, note=note,
                               minmax=' (on ArduPilot also min / max)' if key.startswith('ap_') else '')]
        tab = None
        n = 0
        for g, name, label, step in rows(fname):
            if g != tab:
                lines.append('\n[%s]' % g)
                tab = g
            lines.append('%s | %s | %s' % (name, label, fmt(step)))
            n += 1
        text = '\n'.join(lines) + '\n'
        for t, folder in OUT.items():
            write(folder, key + '_example.txt', text)
        print('%s_example.txt: %d rows' % (key, n))
    for kind in ('copter', 'plane'):
        src = open(os.path.join(HERE, 'px4lists', 'px4_%s_default.txt' % kind), encoding='utf-8').read()
        body = '\n'.join(l for l in src.splitlines() if not l.startswith('#')).strip('\n')
        write(OUT['edgetx'], 'px4_%s_example.txt' % kind, PX4_HEADER.format(kind=kind) + '\n' + body + '\n')
        print('px4_%s_example.txt (EdgeTX)' % kind)
    # the short samples (checked by tools/test_user_lists.py: every line loads, nothing skipped)
    sd = os.path.join(HERE, 'list_samples')
    for f in sorted(os.listdir(sd)):
        key = f[:-4]
        text = open(os.path.join(sd, f), encoding='utf-8').read()
        for t, folder in OUT.items():
            if t == 'ethos' and key.startswith('px4'):
                continue          # (no PX4 parameters on Ethos yet)
            write(folder, key + '_sample.txt', text)
        print('%s_sample.txt' % key)


if __name__ == '__main__':
    main()
