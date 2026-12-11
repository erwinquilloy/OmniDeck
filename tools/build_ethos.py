#!/usr/bin/env python3
"""Build the Ethos package of OmniDeck (one zip for every Ethos radio).

    python tools/build_ethos.py <out.zip> [--audio <folder with voice packs>]
                                          [--audio-from <older OmniDeck Ethos zip>]
                                          [--install <INSTALL.txt>]
                                          [--suite <out-suite.zip> [--suite-version x.y.z]]
                                          [--suite-audio]   (voices in the Suite zip only)

The zip holds scripts/omnideck/ as it goes on the radio's SD card:
    main.lua      the loader: picks x18/ (screens 480 px wide or less) or x20/
    x18/, x20/    the two separate copies of OmniDeck (targets/ethos/x18, x20)
    tones/, logos/, missions/ and logs/ (empty), audio/<pack>/ (voice packs, if given)
plus INSTALL.txt at the top (targets/ethos/INSTALL.txt unless --install names another;
its first line gets the version from x20/ui.lua). Voice packs are not in the repository (14 MB
each): take them from a folder (--audio) or from an older tester zip (--audio-from).
Paths in the zip use forward slashes (PowerShell's Compress-Archive writes backslashes,
which break on Mac and Linux).

--suite also writes the Ethos Suite package (Lua Library > Install from local .zip): the same
files inside one omnideck/ folder, plus ethos_lua_manifest.json at the zip root.
Two kinds of Suite are out there:
  - current Suites install strictly by the manifest (FrSky's spec, ETHOS-Feedback-Community
    lua/frsky/ethos_lua_manifest.md) and refuse a zip without one ("No ethos_lua_manifest.json found
    at zip root", Marcin 2026-11-26). Paths starting with "{folder}/" lose that segment, so
    "folder": "omnideck" + files "omnideck/..." installs into scripts/omnideck/.
  - an older Suite (user X20S, 2026-11-12) ignored the manifest and unpacked the whole zip into
    scripts/: the omnideck/ folder still lands right, plus a stray scripts/ethos_lua_manifest.json.
The manifest lists only OmniDeck's own files (not logs/ or missions/): on an update the Suite deletes
the files the previous manifest listed. Its version must be numeric x.y.z: --suite-version gives it
when ui.lua's VERSION is not (e.g. "1.0.0f").

Voice packs (user 2026-12-09): from the release after 1.0.1 the SD-card zip carries none (~0.4 MB
instead of ~23 MB); they are their own download, built with

    python tools/build_ethos.py --voice-zip <out.zip> (--audio <folder> | --audio-from <older zip>)
                                [--packs Aria,Guy]

scripts/omnideck/audio/<pack>/*.wav plus README.txt, to extract at the ROOT of the SD card. The
Suite zip still carries them (user: Suite users get one package): give --audio / --audio-from
with --suite-audio, and the SD-card zip is built without them. The manifest keeps audio/**.
"""
import json
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.normpath(os.path.join(HERE, '..', 'targets', 'ethos'))
DST = 'scripts/omnideck/'
CODE = ('x18', 'x20')


def version(tree):
    txt = open(os.path.join(SRC, tree, 'ui.lua'), encoding='utf-8').read()
    m = re.search(r'local VERSION = "([^"]+)"', txt)
    return m.group(1) if m else '?'


def files():
    """(path in the zip, bytes) for everything in targets/ethos"""
    out = [(DST + 'main.lua', open(os.path.join(SRC, 'main.lua'), 'rb').read())]
    # PARAMS page: params_example.txt (every built-in list) and params_starter.txt (short lists, rows
    # off), both from tools/gen_list_examples.py. params.txt itself is never shipped: the widget
    # makes it from params_starter.txt the first time Params page = User finds none, so neither the
    # SD-card zip nor a Suite update can replace the pilot's own list
    for n in ('params_example.txt', 'params_starter.txt'):
        out.append((DST + n, open(os.path.join(SRC, n), 'rb').read()))
    for sub in CODE + ('tones', 'logos'):
        base = os.path.join(SRC, sub)
        for root, _, names in os.walk(base):
            for n in sorted(names):
                if n.endswith('.luac'):
                    continue   # compiled copies would shadow the sources
                p = os.path.join(root, n)
                rel = os.path.relpath(p, SRC).replace(os.sep, '/')
                out.append((DST + rel, open(p, 'rb').read()))
    return out


def audio_files(folder=None, older_zip=None):
    out = []
    if folder:
        for root, _, names in os.walk(folder):
            for n in sorted(names):
                if n.lower().endswith('.wav'):
                    rel = os.path.relpath(os.path.join(root, n), folder).replace(os.sep, '/')
                    out.append((DST + 'audio/' + rel, open(os.path.join(root, n), 'rb').read()))
    if older_zip:
        with zipfile.ZipFile(older_zip) as z:
            for n in z.namelist():
                if n.startswith(DST + 'audio/') and n.lower().endswith('.wav'):
                    out.append((n, z.read(n)))
    return out


SUITE_TOP = 'omnideck/'   # the one folder at the root of the Suite zip
SUITE_KEY = 'com.github.erwinquilloy.omnideck'   # stable across releases (the Suite matches updates by it)
SUITE_FILES = ['main.lua', 'params_example.txt', 'params_starter.txt', 'x18/**', 'x20/**', 'tones/**', 'logos/**', 'audio/**']


def build_suite(sd_zip, out_zip, suite_version=None, audio=None, audio_from=None):
    """the Ethos Suite package, from the SD-card zip just built: scripts/omnideck/... becomes
    omnideck/..., plus ethos_lua_manifest.json at the root"""
    ver = suite_version or version('x20')
    if not re.fullmatch(r'\d+\.\d+\.\d+', ver):
        sys.exit('the Suite manifest needs a numeric x.y.z version (ui.lua: %r): give --suite-version' % ver)
    manifest = {'manifestVersion': 1, 'name': 'OmniDeck', 'key': SUITE_KEY, 'version': ver,
                'introduction': 'Telemetry display for ArduPilot, INAV and Betaflight (OmniDeck %s)' % version('x20'),
                'folder': SUITE_TOP.rstrip('/'), 'files': [SUITE_TOP + p for p in SUITE_FILES]}
    covered = re.compile(r'^(main\.lua|params_example\.txt|params_starter\.txt|(x18|x20|tones|logos|audio)/.+)$')
    with zipfile.ZipFile(sd_zip) as src, zipfile.ZipFile(out_zip, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('ethos_lua_manifest.json', json.dumps(manifest, indent=2, ensure_ascii=False).encode('utf-8'))
        n = 0
        for name in src.namelist():
            if not name.startswith(DST):
                continue                      # INSTALL.txt stays in the SD-card zip only
            rel = name[len(DST):]
            if rel == 'params.txt':
                continue                      # the pilot's own file (never in the SD-card zip either)
            if not name.endswith('/'):
                assert covered.match(rel), 'not listed in the Suite manifest: ' + rel
            z.writestr(SUITE_TOP + rel, b'' if name.endswith('/') else src.read(name))
            n += 0 if name.endswith('/') else 1
        # the voice packs, when the SD-card zip was built without them (releases since 1.0.1)
        have = set(src.namelist())
        for name, data in audio_files(audio, audio_from):
            if name not in have:
                z.writestr(SUITE_TOP + name[len(DST):], data)
                n += 1
    with zipfile.ZipFile(out_zip) as z:
        assert z.testzip() is None
        names = z.namelist()
    assert all(x.startswith(SUITE_TOP) for x in names if x != 'ethos_lua_manifest.json'), \
        'everything but the manifest must sit inside omnideck/'
    assert SUITE_TOP + 'main.lua' in names and 'ethos_lua_manifest.json' in names
    assert all('\\' not in x and not x.startswith('/') and '..' not in x.split('/') for x in names)
    print('%s: %d files inside %s + manifest (%s %s)' % (out_zip, n, SUITE_TOP, SUITE_KEY, ver))
    return out_zip


def build(out_zip, audio=None, audio_from=None, install=None):
    entries = files() + audio_files(audio, audio_from)
    install = install or os.path.join(SRC, 'INSTALL.txt')
    if os.path.isfile(install):
        txt = open(install, 'rb').read().decode('utf-8')
        txt = re.sub(r'^OmniDeck \S+', 'OmniDeck ' + version('x20'), txt, count=1)
        entries.append(('INSTALL.txt', txt.encode('utf-8')))
    with zipfile.ZipFile(out_zip, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo(DST + 'missions/'), b'')
        z.writestr(zipfile.ZipInfo(DST + 'logs/'), b'')       # flight logs (test43)
        for name, data in entries:
            z.writestr(name, data)
    with zipfile.ZipFile(out_zip) as z:
        assert z.testzip() is None
        names = z.namelist()
        # every sound must be a real WAV: 23 Aria clips were all zeros (a copy cut short) in every
        # package up to test41, and the radio just stays silent for them
        blank = [n for n in names if n.lower().endswith('.wav') and z.read(n)[:4] != b'RIFF']
    if blank:
        os.remove(out_zip)
        sys.exit('not WAV files (%d), package removed: %s' % (len(blank), ', '.join(blank[:8])))
    assert all('\\' not in n for n in names)
    assert DST + 'params.txt' not in names, 'params.txt must never be in a package'
    assert DST + 'params_starter.txt' in names, 'params_starter.txt missing'
    packs = sorted({n.split('/')[3] for n in names if n.startswith(DST + 'audio/') and n.count('/') >= 4})
    print('%s: %d files | x18 %s | x20 %s | voice packs: %s' % (
        out_zip, len(names), version('x18'), version('x20'), ', '.join(packs) or 'none'))
    return out_zip


VOICE_README = '''OmniDeck voice packs for Ethos: %s

Extract this zip at the ROOT of the radio's SD card (X18, X20 Pro/R/RS without a card: the
internal drive that holds the scripts folder). You should end up with
    scripts/omnideck/audio/<pack>/*.wav
next to OmniDeck (install OmniDeck first, or after: the order doesn't matter). Then pick the
voice in the widget settings (Voice).

The OmniDeck SD-card zip carries no sounds, so updating OmniDeck never touches this folder.
(The Ethos Suite package has the voices built in: Suite users don't need this zip.)
'''


def build_voice_zip(out_zip, audio=None, audio_from=None, packs=None):
    entries = [(n, d) for n, d in audio_files(audio, audio_from)
               if not packs or n[len(DST + 'audio/'):].split('/')[0] in packs]
    if not entries:
        sys.exit('no voice clips found (give --audio <folder> or --audio-from <older zip>)')
    blank = [n for n, d in entries if d[:4] != b'RIFF']
    if blank:
        sys.exit('not WAV files (%d): %s' % (len(blank), ', '.join(blank[:8])))
    found = sorted({n[len(DST + 'audio/'):].split('/')[0] for n, _ in entries})
    with zipfile.ZipFile(out_zip, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('README.txt', VOICE_README % ', '.join(found))
        for n, d in entries:
            z.writestr(n, d)
    with zipfile.ZipFile(out_zip) as z:
        assert z.testzip() is None
        assert all('\\' not in n for n in z.namelist())
    print('%s: Ethos voice packs %s, %d clips' % (out_zip, ', '.join(found), len(entries)))
    return out_zip


if __name__ == '__main__':
    a = sys.argv[1:]
    if '--voice-zip' in a:
        def opt(k): return a[a.index(k) + 1] if k in a else None
        packs = opt('--packs')
        build_voice_zip(opt('--voice-zip'), opt('--audio'), opt('--audio-from'), packs.split(',') if packs else None)
        sys.exit(0)
    if not a or a[0].startswith('--'):
        sys.exit(__doc__)
    opts = {}
    for k in ('--audio', '--audio-from', '--install', '--suite', '--suite-version'):
        if k in a:
            i = a.index(k)
            opts[k] = a[i + 1]
            del a[i:i + 2]
    # --suite-audio: the voices go into the Suite zip only, the SD-card zip has none (releases)
    suite_only = '--suite-audio' in a
    a = [x for x in a if x != '--suite-audio']
    sd_audio = (None, None) if suite_only else (opts.get('--audio'), opts.get('--audio-from'))
    build(a[0], sd_audio[0], sd_audio[1], opts.get('--install'))
    if opts.get('--suite'):
        build_suite(a[0], opts['--suite'], opts.get('--suite-version'),
                    *((opts.get('--audio'), opts.get('--audio-from')) if suite_only else (None, None)))
