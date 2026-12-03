#!/usr/bin/env python3
"""The built-in PX4 PARAMS lists (px4clist.lua, px4plist.lua), made from tools/px4lists/px4_*_default.txt
by params.lua's own text parser, so a built-in row is exactly what the same line in a pilot's own
params.txt (@px4_copter / @px4_plane part, Params page = User) gives.

    python tools/gen_px4_builtin.py

tools/gen_px4_lists.py makes the .txt sources from PX4's parameter reference (python
tools/gen_px4_lists.py <parameter_reference.md> tools/px4lists). EdgeTX, X20 and X18 (Ethos loads them
through px4.lua, only when a PX4 shows up).
"""
import os
import shutil
import tempfile

from lupa import lua52

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'px4lists')
TARGETS = [os.path.join(HERE, '..', 'targets', 'edgetx', 'WIDGETS', 'OmniDeck'),
           os.path.join(HERE, '..', 'targets', 'ethos', 'x20'), os.path.join(HERE, '..', 'targets', 'ethos', 'x18')]
OUT = {'copter': 'px4clist.lua', 'plane': 'px4plist.lua'}
FIELDS = 10          # r[1] .. r[10]; then the named fields


def lua_str(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def lua_val(v):
    if v is None:
        return 'nil'
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return str(int(v)) if v == int(v) and abs(v) < 1e15 else repr(v)
    if isinstance(v, str):
        return lua_str(v)
    raise TypeError(v)


def rows_of(kind):
    tmp = tempfile.mkdtemp()
    try:
        body = open(os.path.join(SRC, 'px4_%s_default.txt' % kind), encoding='utf-8').read()
        with open(os.path.join(tmp, 'params.txt'), 'w', encoding='utf-8') as f:
            f.write('@px4_%s\n' % kind + body)
        L = lua52.LuaRuntime()
        L.execute('OD_ENV = _ENV')
        d = TARGETS[0]
        T = L.eval('{ alive = function() return true end }')
        P = L.execute(open(os.path.join(d, 'params.lua'), encoding='utf-8').read())
        APL = L.execute(open(os.path.join(d, 'plist.lua'), encoding='utf-8').read())
        P.init(T, APL, tmp.replace('\\', '/') + '/params.txt')
        P.setListMode(2)                  # the pilot's-list path: params.lua's text parser
        lst = P._px4List(kind)
        X = P.px4x
        assert lst is not None, (kind, X.err)
        assert X.skipped == 0, (kind, 'lines skipped', X.skipped, 'first bad line', X.badLine)
        assert X.file == 'params.txt @px4_%s' % kind, X.file
        out = []
        for i in range(1, len(lst) + 1):
            r = lst[i]
            pos = [r[k] for k in range(1, FIELDS + 1)]
            named = {}
            for k, v in r.items():
                if isinstance(k, int):
                    assert 1 <= k <= FIELDS, (kind, r[2], k)
                    continue
                if k in ('ov', 'om'):
                    named[k] = dict(v.items())
                else:
                    named[k] = v
            out.append((pos, named))
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def emit(kind, rows):
    lines = [
        '-- OmniDeck PARAMS page: the built-in PX4 %s list (%d rows). Made by tools/gen_px4_builtin.py from' % (kind, len(rows)),
        '-- tools/px4lists/px4_%s_default.txt (PX4 1.17.0 parameter reference); do not edit by hand.' % kind,
        '-- With Params page = User, params.txt\'s @px4_%s part is used instead (same format).' % kind,
        '-- Row: tab, name, label, unit, min, max, step, decimals, "px4" when it has options, nil;',
        '--   px4 = true, ov = option values (sorted), om = value -> name, fl = editable in flight,',
        '--   free = no range of its own (PX4 checks nothing)',
        'return {',
    ]
    for pos, named in rows:
        parts = [lua_val(v) for v in pos]
        for k in ('px4', 'ov', 'om', 'fl', 'free'):
            if k not in named or named[k] is None:
                continue
            v = named[k]
            if k == 'ov':
                parts.append('ov = { %s }' % ', '.join(lua_val(v[i]) for i in range(1, len(v) + 1)))
            elif k == 'om':
                parts.append('om = { %s }' % ', '.join('[%s] = %s' % (lua_val(a), lua_val(v[a])) for a in sorted(v)))
            else:
                parts.append('%s = %s' % (k, lua_val(v)))
        extra = set(named) - {'px4', 'ov', 'om', 'fl', 'free'}
        assert not extra, extra
        lines.append('  { %s },' % ', '.join(parts))
    lines.append('}')
    return '\n'.join(lines) + '\n'


def main():
    for kind, fname in OUT.items():
        rows = rows_of(kind)
        text = emit(kind, rows)
        for d in TARGETS:
            with open(os.path.join(d, fname), 'w', encoding='utf-8', newline='\n') as f:
                f.write(text)
        print('%s: %d rows -> %s' % (fname, len(rows), ', '.join(os.path.relpath(d, os.path.join(HERE, '..')) for d in TARGETS)))


if __name__ == '__main__':
    main()
