#!/usr/bin/env python3
"""Assemble the EdgeTX or OpenTX widget for an SD card.

    python tools/build_edgetx.py <SD root> [--otx] [--audio <folder with voice packs>]
    python tools/build_edgetx.py --zip <out.zip> [--otx] [--audio <folder> | --audio-from <older zip>]

Copies targets/edgetx (or, with --otx, targets/opentx): WIDGETS/OmniDeck/ and
SCRIPTS/TOOLS/, plus an empty missions folder and, with --audio, the voice packs.
EdgeTX and OpenTX are separate copies of OmniDeck: a change to one can't affect the
other (see tools/compare_targets.py). Copy WIDGETS and SCRIPTS to the radio's SD card.
--zip: the tester package instead: WIDGETS/ and SCRIPTS/ plus the target's INSTALL.txt, voice
packs taken from an older package (--audio-from; they are not in the repository), paths with
forward slashes. Releases leave the voice packs out of it (no --audio / --audio-from): they are
their own download, built with --voice-zip.

    python tools/build_edgetx.py --voice-zip <out.zip> (--audio <folder> | --audio-from <older zip>)
                                 [--packs Aria,Guy]

--voice-zip: the voice pack download (user 2026-12-09: the script zip ~0.3 MB instead of ~23 MB,
quicker to update). WIDGETS/OmniDeck/audio/<pack>/*.wav plus README.txt, to extract at the ROOT
of the SD card. Default packs: every one with a name EdgeTX can use (4 letters at most).
"""
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, '..')


def target_dir(otx=False):
    # OD_TARGET_DIR: build from another copy (experiments, e.g. a probe of a planned change)
    if os.environ.get('OD_TARGET_DIR'):
        return os.environ['OD_TARGET_DIR']
    return os.path.join(REPO, 'targets', 'opentx' if otx else 'edgetx')


# One build, one time (1.1.1n): main.lua's BUILD and build.txt name it, and every file of a zip
# carries it as its date, so the radio's compiled copies (.luac, dated as the .lua they came from)
# are older than every file of a later build and EdgeTX compiles the new ones (see main.lua)
BUILD_TIME = time.localtime()


def build_id(otx=False):
    ui = open(os.path.join(target_dir(otx), 'WIDGETS', 'OmniDeck', 'ui.lua'), encoding='utf-8').read()
    ver = re.search(r'local VERSION = "([^"]+)"', ui).group(1)
    return '%s %s' % (ver, time.strftime('%Y-%m-%d %H:%M:%S', BUILD_TIME))


def build(sd_root, audio=None, otx=False):
    src = target_dir(otx)
    shutil.copytree(os.path.join(src, 'WIDGETS'), os.path.join(sd_root, 'WIDGETS'), dirs_exist_ok=True)
    shutil.copytree(os.path.join(src, 'SCRIPTS'), os.path.join(sd_root, 'SCRIPTS'), dirs_exist_ok=True)
    dst = os.path.join(sd_root, 'WIDGETS', 'OmniDeck')
    os.makedirs(os.path.join(dst, 'missions'), exist_ok=True)
    if not otx:
        os.makedirs(os.path.join(dst, 'logs'), exist_ok=True)   # flight logs (EdgeTX test43)
    if audio:
        for pack in sorted(os.listdir(audio)):
            p = os.path.join(audio, pack)
            if os.path.isdir(p):
                shutil.copytree(p, os.path.join(dst, 'audio', pack), dirs_exist_ok=True)
    # compiled copies from an older version would shadow the new sources
    for name in os.listdir(dst):
        if name.endswith('.luac'):
            os.remove(os.path.join(dst, name))
    if not otx:
        # the build, for main.lua's clean-up of old compiled files (EdgeTX: del() since 2.9)
        bid = build_id(otx)
        with open(os.path.join(dst, 'build.txt'), 'w', encoding='utf-8', newline='') as f:
            f.write(bid)
        mp = os.path.join(dst, 'main.lua')
        m = open(mp, encoding='utf-8', newline='').read()
        assert m.count('local BUILD = "dev"') == 1, 'main.lua: no BUILD line to set'
        with open(mp, 'w', encoding='utf-8', newline='') as f:
            f.write(m.replace('local BUILD = "dev"', 'local BUILD = "%s"' % bid))
    return dst


EDGETX_PACKS = ('Aria', 'Guy')   # 4 letters at most: EdgeTX's 45-character sound path limit


def build_zip(out_zip, otx=False, audio_from=None, audio=None):
    import tempfile, zipfile, re
    with tempfile.TemporaryDirectory() as sd:
        if audio:   # a folder of voice packs: only the ones EdgeTX can use
            only = os.path.join(sd, '_packs')
            for p in EDGETX_PACKS:
                if os.path.isdir(os.path.join(audio, p)):
                    shutil.copytree(os.path.join(audio, p), os.path.join(only, p))
            build(sd, only, otx)
            shutil.rmtree(only)
        else:
            build(sd, None, otx)
        names = []
        stamp = BUILD_TIME[:6]   # every entry dated at the build (see BUILD_TIME)
        def put(z, arc, data):
            zi = zipfile.ZipInfo(arc, date_time=stamp)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, data)
        with zipfile.ZipFile(out_zip, 'w', zipfile.ZIP_DEFLATED) as z:
            inst = os.path.join(target_dir(otx), 'INSTALL.txt')
            if os.path.isfile(inst):
                put(z, 'INSTALL.txt', open(inst, 'rb').read())
            for root, dirs, files in os.walk(sd):
                dirs.sort()
                rel = os.path.relpath(root, sd).replace(os.sep, '/')
                if not files and not dirs:
                    zd = zipfile.ZipInfo(rel + '/', date_time=stamp)   # the empty missions / logs folders
                    zd.external_attr = (0o40755 << 16) | 0x10
                    z.writestr(zd, b'')
                for f in sorted(files):
                    arc = (rel + '/' if rel != '.' else '') + f
                    # the pilot's own list is never shipped (params_starter.txt is: the widget makes
                    # params.txt from it once), so extracting an update can't replace it. Here, not in
                    # build(): build() also writes straight onto a radio's card, where params.txt stays
                    if not otx and arc == 'WIDGETS/OmniDeck/params.txt':
                        continue
                    put(z, arc, open(os.path.join(root, f), 'rb').read())
            if audio_from:
                with zipfile.ZipFile(audio_from) as old:
                    for n in old.namelist():
                        if n.startswith('WIDGETS/OmniDeck/audio/') and n.lower().endswith('.wav'):
                            put(z, n, old.read(n))
        with zipfile.ZipFile(out_zip) as z:
            assert z.testzip() is None
            names = z.namelist()
            # every sound must be a real WAV (23 Aria clips were all zeros up to etx2 / otx-test2)
            blank = [n for n in names if n.lower().endswith('.wav') and z.read(n)[:4] != b'RIFF']
    if blank:
        os.remove(out_zip)
        sys.exit('not WAV files (%d), package removed: %s' % (len(blank), ', '.join(blank[:8])))
    assert all(chr(92) not in n for n in names)   # no backslashes
    if not otx:
        assert 'WIDGETS/OmniDeck/params.txt' not in names, 'params.txt must never be in a package'
        assert 'WIDGETS/OmniDeck/params_starter.txt' in names, 'params_starter.txt missing'
    ui = open(os.path.join(target_dir(otx), 'WIDGETS', 'OmniDeck', 'ui.lua'), encoding='utf-8').read()
    ver = re.search(r'local VERSION = "([^"]+)"', ui).group(1)
    packs = sorted({n.split('/')[3] for n in names if n.startswith('WIDGETS/OmniDeck/audio/') and n.count('/') >= 4})
    print('%s: %s %s, %d files, voice packs: %s' % (out_zip, 'OpenTX' if otx else 'EdgeTX', ver, len(names), ', '.join(packs) or 'none'))
    return out_zip


VOICE_README = '''OmniDeck voice packs for EdgeTX: %s

Extract this zip at the ROOT of the radio's SD card. You should end up with
    WIDGETS/OmniDeck/audio/<pack>/*.wav
next to the OmniDeck widget (install the widget zip first, or after: the order doesn't matter).
Then pick the voice in SYS > Tools > OmniDeck Setup > Voice.

The widget zip carries no sounds, so updating OmniDeck never touches this folder: you need this
zip again only when a release says the voice pack changed.
'''


def wav_entries(prefix, audio=None, audio_from=None, keep=None):
    """(zip path, bytes) of every voice clip: from a folder of packs or an older package. prefix is
    where packs live in a package (WIDGETS/OmniDeck/audio/); keep(pack) picks the packs"""
    import zipfile
    out = []
    if audio:
        for pack in sorted(os.listdir(audio)):
            p = os.path.join(audio, pack)
            if not os.path.isdir(p) or (keep and not keep(pack)):
                continue
            for root, _, files in os.walk(p):
                for f in sorted(files):
                    if f.lower().endswith('.wav'):
                        rel = os.path.relpath(os.path.join(root, f), audio).replace(os.sep, '/')
                        out.append((prefix + rel, open(os.path.join(root, f), 'rb').read()))
    if audio_from:
        with zipfile.ZipFile(audio_from) as old:
            for n in old.namelist():
                if n.startswith(prefix) and n.lower().endswith('.wav') and n.count('/') > prefix.count('/'):
                    pack = n[len(prefix):].split('/')[0]
                    if not keep or keep(pack):
                        out.append((n, old.read(n)))
    return out


def build_voice_zip(out_zip, audio=None, audio_from=None, packs=None):
    import zipfile
    prefix = 'WIDGETS/OmniDeck/audio/'
    # EdgeTX's 45-character sound path limit: pack names of 4 letters at most
    keep = (lambda p: p in packs) if packs else (lambda p: len(p) <= 4)
    entries = wav_entries(prefix, audio, audio_from, keep)
    if not entries:
        sys.exit('no voice clips found (give --audio <folder> or --audio-from <older zip>)')
    blank = [n for n, d in entries if d[:4] != b'RIFF']
    if blank:
        sys.exit('not WAV files (%d): %s' % (len(blank), ', '.join(blank[:8])))
    found = sorted({n[len(prefix):].split('/')[0] for n, _ in entries})
    with zipfile.ZipFile(out_zip, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('README.txt', VOICE_README % ', '.join(found))
        for n, d in entries:
            z.writestr(n, d)
    with zipfile.ZipFile(out_zip) as z:
        assert z.testzip() is None
        assert all(chr(92) not in n for n in z.namelist())
    print('%s: EdgeTX voice packs %s, %d clips' % (out_zip, ', '.join(found), len(entries)))
    return out_zip


if __name__ == '__main__':
    args = [a for a in sys.argv[1:]]
    if '--voice-zip' in args:
        out = args[args.index('--voice-zip') + 1]
        old = args[args.index('--audio-from') + 1] if '--audio-from' in args else None
        folder = args[args.index('--audio') + 1] if '--audio' in args else None
        packs = args[args.index('--packs') + 1].split(',') if '--packs' in args else None
        build_voice_zip(out, folder, old, packs)
        sys.exit(0)
    if '--zip' in args:
        i = args.index('--zip')
        out = args[i + 1]
        old = args[args.index('--audio-from') + 1] if '--audio-from' in args else None
        folder = args[args.index('--audio') + 1] if '--audio' in args else None
        build_zip(out, '--otx' in args, old, folder)
        sys.exit(0)
    audio = None
    if '--audio' in args:
        i = args.index('--audio')
        audio = args[i + 1]
        del args[i:i + 2]
    otx = '--otx' in args
    args = [a for a in args if a != '--otx']
    print(build(args[0], audio, otx))
