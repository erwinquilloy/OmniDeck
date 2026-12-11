#!/usr/bin/env python3
"""The PARAMS page's example files, the same on every target:
 - params_example.txt: every built-in list in the pilot's format (params.lua P.UL), one @ part per
   flight controller / vehicle, to copy rows from
 - params_starter.txt: what params.txt starts as: short lists of what people change at the field
   (hand-written in tools/list_samples/), their rows off (#). The widget copies it to params.txt the
   first time Params page = User finds none; no package ships params.txt itself, so an update never
   replaces the pilot's own list. With Params page = User a vehicle's part of params.txt is its whole
   list; Auto shows the built-in lists and doesn't read the file.

    python tools/gen_list_examples.py

EdgeTX: targets/edgetx/WIDGETS/OmniDeck/   Ethos: targets/ethos/ (/scripts/omnideck/ on the radio)
"""
import os

from lupa import lua54

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
SRC = os.path.join(ROOT, 'targets', 'edgetx', 'WIDGETS', 'OmniDeck')   # the lists are the same on every target
OUT = [SRC, os.path.join(ROOT, 'targets', 'ethos')]

# part, built-in file (None: PX4, from tools/px4lists), what it is for, the note on other names
KINDS = [
    ('plane', 'plist.lua', 'ArduPilot plane and quadplane (rows before any @ line are these too)',
     'any other ArduPilot parameter works too (ArduPilot checks its range); Q_ names show only with Q_ENABLE 1'),
    ('copter', 'cplist.lua', 'ArduPilot copter and helicopter', 'any other ArduPilot parameter works too'),
    ('rover', 'rplist.lua', 'ArduPilot rover and boat', 'any other ArduPilot parameter works too'),
    ('px4_copter', None, 'PX4 multicopter (a VTOL uses @px4_plane, then @px4_copter)',
     'any other PX4 parameter works too: give step / min / max yourself, PX4 checks no range'),
    ('px4_plane', None, 'PX4 fixed wing and VTOL', 'any other PX4 parameter works too'),
    ('inav', 'iplist.lua', 'INAV', 'any other INAV setting works too, by its CLI name'),
    ('bf', 'bfplist.lua', 'Betaflight',
     'only these: Betaflight has no settings by name over the radio link (4.5 calls the D_MAX rows d_min_*)'),
]

RULES = """#
# OmniDeck Setup > "Params page":
#   Auto   the built-in lists (this file is not read)
#   User   this file: the part for the connected flight controller / vehicle is its whole list
#          (only the rows you put there). A vehicle with no rows here keeps its built-in list (the
#          PARAMS page says so).
# The file: EdgeTX /WIDGETS/OmniDeck/params.txt   Ethos /scripts/omnideck/params.txt
# After editing: leave the PARAMS page for 10 s and come back (or reselect the model).
#
#   @copter                 the part for one flight controller / vehicle:
#                             @plane @copter @rover     ArduPilot (rows before any @ line: @plane)
#                             @px4_copter @px4_plane    PX4 (a VTOL: @px4_plane, then @px4_copter)
#                             @inav @bf                 INAV, Betaflight
#   [TAB]                   the rows below go to this tab (at most 14 tabs, 12 characters each)
#   [TAB] flight            ...and may be changed in flight ("Params: edit in flight" = "Gains and trim")
#   NAME | label | step | min | max | unit | options
#        only NAME is needed (16 characters at most). A name from the built-in list keeps its
#        options, range and in-flight rule; a label, step or unit here replaces its own (ArduPilot:
#        min / max too). options (PX4 only): value:name pairs, e.g. 1:Hold,2:Return
# Lines starting with # are skipped. At most 100 rows per part; a line that can't be read is
# skipped (the PARAMS page says how many, and the first one's line number).
"""

EXAMPLE_HEAD = """# OmniDeck PARAMS page: every built-in list, as it ships (an example: OmniDeck doesn't read it)
# Copy the rows you want into params.txt, under the same @ line.
""" + RULES

START_HEAD = """# OmniDeck PARAMS page: your own lists (Params page = User). The rows below are off (#): take
# the # away from the ones you want. params_example.txt next to this file has every built-in list.
# OmniDeck makes params.txt from params_starter.txt the first time Params page = User finds no
# params.txt. Edit params.txt: updates replace params_starter.txt only, never params.txt.
""" + RULES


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
    return [(m[i][1], m[i][2], m[i][3], m[i][7]) for i in range(1, len(m) + 1)]


def part(sec, fname, what, note):
    out = ['', '# ' + '=' * 94, '# %s: %s' % (what, note), '@' + sec]
    if fname is None:
        src = open(os.path.join(HERE, 'px4lists', '%s_default.txt' % sec), encoding='utf-8').read()
        out += [l for l in src.strip('\n').splitlines() if not l.startswith('#')]
        return out
    tab = None
    for g, name, label, step in rows(fname):
        if g != tab:
            out.append('\n[%s]' % g)
            tab = g
        out.append('%s | %s | %s' % (name, label, fmt(step)))
    return out


def off(line):
    s = line.strip()
    return '#' + line if s and not s.startswith(('#', '@', '[')) else line


def write(name, text):
    for folder in OUT:
        with open(os.path.join(folder, name), 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)


def main():
    ex = [EXAMPLE_HEAD.rstrip('\n')]
    for k in KINDS:
        ex += part(*k)
    write('params_example.txt', '\n'.join(ex) + '\n')
    print('params_example.txt: %d lines' % len(ex))
    # the starter: tools/list_samples/<part>.txt (their own header comments left out), rows off
    st = [START_HEAD.rstrip('\n')]
    for sec, _, what, _ in KINDS:
        p = os.path.join(HERE, 'list_samples', sec + '.txt')
        body = [l for l in open(p, encoding='utf-8').read().strip('\n').splitlines() if not l.startswith('#')]
        st += ['', '# ' + '=' * 94, '# ' + what, '@' + sec] + [off(l) for l in body]
    write('params_starter.txt', '\n'.join(st) + '\n')
    print('params_starter.txt: %d lines' % len(st))


if __name__ == '__main__':
    main()
