"""Per-voice OmniDeck voice zips, one per radio system, extracted at the SD card root.
usage: make_voice_zips.py <voices folder> <out folder> Pack...
"""
import os, sys, zipfile

VOICES = {
    'Ava': 'English (US), female - Microsoft en-US-AvaNeural',
    'Liam': 'English (Canada), male - Microsoft en-CA-LiamNeural',
    'Ryan': 'English (UK), male - Microsoft en-GB-RyanNeural',
    'ArIt': 'Italian, female - Microsoft it-IT-ElsaNeural (same file names as the Aria pack)',
}
IT = {
    'Ethos': ('RADICE della scheda SD della radio (X18, X20 Pro/R/RS senza scheda: la memoria\n'
              'interna che contiene la cartella scripts)',
              'Scegli la voce nelle impostazioni del widget OmniDeck: Voice > ArIt.'),
    'EdgeTX': ('RADICE della scheda SD della radio',
               'Scegli la voce in SYS > Tools > OmniDeck Setup > Voice > ArIt.'),
}
IT_TEXT = '''
---
Pacchetto voce OmniDeck "ArIt" (italiano, voce femminile) per {target}

INSTALLAZIONE
1. Estrai questo zip nella {where}.
   Mantieni le cartelle: devi ottenere
       {prefix}ArIt/   ({n} file .wav)
2. {pick}

- Serve anche OmniDeck installato (prima o dopo questo zip, l'ordine non conta).
- Aggiornare OmniDeck non tocca la cartella delle voci. Estrarre questo zip sopra una copia
  vecchia dello stesso pacchetto va bene: conferma la sostituzione dei file.
- Questo file ha un nome suo per non sostituire l'INSTALL.txt di OmniDeck sulla scheda.
- Traduzioni non ancora verificate da un madrelingua.
'''
TARGETS = {
    'Ethos': ('scripts/omnideck/audio/',
              "the ROOT of the radio's SD card (X18, X20 Pro/R/RS without a card: the internal\n"
              "drive that holds the scripts folder)",
              'Pick the voice in the OmniDeck widget settings: Voice > %s.'),
    'EdgeTX': ('WIDGETS/OmniDeck/audio/',
               "the ROOT of the radio's SD card",
               'Pick the voice in SYS > Tools > OmniDeck Setup > Voice > %s.'),
}
INSTALL = '''OmniDeck voice pack "{pack}" for {target}
{desc}

INSTALL
1. Extract this zip at {where}.
   Keep the folders: you should end up with
       {prefix}{pack}/   ({n} .wav files)
2. {pick}

- OmniDeck itself must be installed too (before or after this zip, the order doesn't matter).
- Updating OmniDeck never touches the voice folder. Extracting this zip over an older copy of
  the same pack is safe: say yes to replacing the files.
- This file has its own name so it does not replace OmniDeck's INSTALL.txt on the card.

WHAT IT SAYS
Flight modes for ArduPilot (Plane, Copter, QuadPlane, Rover), INAV, Betaflight and PX4,
arm / disarm, ready to arm, failsafe, EKF, GPS fix, telemetry lost / back, battery steps
(50 % down to 5 %), low and critical voltage, pull up, and the common status messages
(transitions, landing stages, waypoints, mission complete, autotune, geofence, soaring, PX4
battery / landing / GCS messages).

Built 2026-12-10, {n} clips. Includes the clips added in this build: launch (INAV),
autopilot and GPS rescue (Betaflight), dock and steering (Rover).
'''


def main():
    src, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    for pack in sys.argv[3:]:
        d = os.path.join(src, pack)
        wavs = sorted(f for f in os.listdir(d) if f.lower().endswith('.wav'))
        for f in wavs:
            with open(os.path.join(d, f), 'rb') as fh:
                assert fh.read(4) == b'RIFF', f
        for target, (prefix, where, pick) in TARGETS.items():
            path = os.path.join(out, 'OmniDeck_Voice_%s_%s.zip' % (pack, target))
            txt = INSTALL.format(pack=pack, target=target, desc=VOICES[pack], where=where,
                                 prefix=prefix, n=len(wavs), pick=pick % pack)
            if pack == 'ArIt':
                w, pk = IT[target]
                txt += IT_TEXT.format(target=target, where=w.replace('la RADICE', 'la RADICE', 1), prefix=prefix, n=len(wavs), pick=pk)
            with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
                z.writestr('INSTALL_Voice_%s.txt' % pack, txt.replace('\n', '\r\n'))
                for f in wavs:
                    z.write(os.path.join(d, f), prefix + pack + '/' + f)
            with zipfile.ZipFile(path) as z:
                assert z.testzip() is None
                names = z.namelist()
                assert all('\\' not in n for n in names)
                assert all(len('/' + n) <= 45 for n in names if n.startswith('WIDGETS/')), 'EdgeTX path > 45'
            print('%-40s %3d wavs %5.1f MB' % (os.path.basename(path), len(wavs), os.path.getsize(path) / 1e6))


main()
