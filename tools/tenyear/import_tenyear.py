# Imports the tracks and cars of Sega Rally 2 PC (10 Year Championship) into the game's folder, from the
# player's own copy, checked by its SHA-256. The game runs it at startup when the zip sits next to srally2.zip.
#   python tools/tenyear/import_tenyear.py <zip> [--port <game folder>] [--only tracks|cars] [--one <name>]
# What is already imported is skipped, so an interrupted import carries on. Nothing of it is ever committed.
import argparse, concurrent.futures, glob, hashlib, json, os, shutil, subprocess, sys, time, traceback, zipfile

ZIP_NAME = 'Sega-Rally-2-Championship_Win_EN_Preinstalled-game-Ready-to-play-on-IPX-Web-Lobby.zip'
ZIP_SHA256 = 'afeca4e676bfa9be19f666d2dc8b21151acc145c8ecd263f9fc71c4b3711fce8'
VERSION = '1'          # raise it when the converters change what they write

# the 17 distinct roads among the 41 stages (the names are ours, the stage codes the game's)
TRACKS = [('1_1', 'TROPICAL'), ('1_2', 'SEA CLIFF'), ('1_3', 'PINE VILLAGE'), ('1_4', 'HARBOUR CITY'),
          ('2_1', 'GLACIER'), ('2_2', 'CASTLE HILLS'), ('2_4', 'PALM ISLAND'), ('3_2', 'RAINFOREST'),
          ('3_4', 'GREEN VALLEY'), ('4_1', 'STONE BRIDGE'), ('5_1', 'LAKE ROAD'), ('5_4', 'OLD TOWN'),
          ('6_4', 'STONE CANYON'), ('7_2', 'RED CANYON'), ('9_1', 'SAVANNA'), ('9_2', 'WHITE PASS'),
          ('11_1', 'GRAND LOOP')]


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 22), b''):
            h.update(block)
    return h.hexdigest()


def unpack(path, dest):
    """only the game's data (BINDATA); once"""
    done = os.path.join(dest, '.unpacked')
    if os.path.exists(done):
        return
    print('Unpacking the game data...', flush=True)
    root = os.path.abspath(dest)
    with zipfile.ZipFile(path) as z:
        for i in z.infolist():
            if '/BINDATA/' not in i.filename or i.is_dir():
                continue
            out = os.path.abspath(os.path.join(root, i.filename))
            if not out.startswith(root + os.sep):
                continue
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with z.open(i) as src, open(out, 'wb') as f:
                shutil.copyfileobj(src, f)
    open(done, 'w').close()


def rom_dir(paths):
    """data/ (what build.bat extracts) or, with a game that reads srally2.zip itself, an extraction of our own"""
    d = os.path.join(paths.PORT, 'data')
    if os.path.exists(os.path.join(d, 'banked_crom.bin')):
        return d
    d = os.path.join(paths.WORK, 'data')
    if not os.path.exists(os.path.join(d, 'banked_crom.bin')):
        subprocess.run([sys.executable, os.path.join(paths.PORT, 'tools', 'romtool.py'),
                        os.path.join(paths.PORT, 'srally2.zip'), d], check=True)
    return d


def track(paths, code, name, crom):
    import carta, copertura, esporta, navigatore, stage, strada, traguardi, nuova_pista
    short = name.lower().replace(' ', '_')
    out = os.path.join(paths.PORT, 'tracks', short)
    if os.path.exists(os.path.join(out, '.done')):
        return
    nuova_pista.main(code, name, crom=crom)
    if name == 'WHITE PASS':        # snow on the ground though not a snowy road: the car gets snow's dirt
        open(os.path.join(out, 'snowdirt'), 'w').close()
    cameras(paths, code, out)
    old = os.path.join(out, 'scene.bin.prima_gallerie')     # (gallerie.py's copy of the scene before it)
    if os.path.exists(old):
        os.remove(old)
    open(os.path.join(out, '.done'), 'w').close()


def cameras(paths, code, out):
    """the replay's cameras, from the first of the stage's camera files with some on the lap (else DESERT's stay)"""
    import camere
    why = 'no camera file'
    for ext in ('pcm', 'cam', 'acm', 'vsc'):
        if not os.path.exists(os.path.join(paths.TENYEAR, code, code + '.' + ext)):
            continue
        try:
            camere.applica(code, out, ext)
            return
        except Exception as e:
            why = e
    print('  replay cameras skipped:', why)


def car(paths, n):
    sys.path.insert(0, os.path.join(paths.QUI, 'auto'))
    import importa_auto, esporta_auto, anteprima_menu, nome_hud
    raw, out = os.path.join(paths.WORK, 'out_auto'), os.path.join(paths.PORT, 'cars')
    importa_auto.importa(n, raw)
    esporta_auto.esporta(n, out, raw)
    anteprima_menu.preview(os.path.join(out, n), os.path.join(out, n, 'preview.jpg'))
    nome_hud.hud_name(os.path.join(out, n), os.path.join(paths.PORT, 'third_party', 'fonts'))
    open(os.path.join(out, n, '.done'), 'w').close()


def car_names(paths):
    sys.path.insert(0, os.path.join(paths.QUI, 'auto'))
    from nomi import ESCLUSE
    return sorted(d for d in os.listdir(paths.BINDATA)
                  if d not in ESCLUSE and glob.glob(os.path.join(paths.BINDATA, d, 'r_*.mdl')))


def free_memory():
    """bytes of physical memory free now"""
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in
                    ('total', 'free', 'total_page', 'free_page', 'total_virtual', 'free_virtual', 'extended')]
    st = Status()
    st.length = ctypes.sizeof(st)
    if os.name != 'nt' or not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
        return 8 << 30
    return st.free


def workers():
    """how many conversions at once: half the logical processors at most, about 3 GB free for each"""
    asked = os.environ.get('SR2_TY_JOBS')
    if asked:
        return max(1, int(asked))
    return max(1, min(6, (os.cpu_count() or 2) // 2, int(free_memory() // (3 << 30))))


def convert(jobs):
    """each job ('track' or 'car', its name) in a process of its own, several at once; the names that failed"""
    env = dict(os.environ, PYTHONIOENCODING='utf-8', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')

    def run(job):
        t = time.time()
        r = subprocess.run([sys.executable, os.path.abspath(__file__), '--job', job[0], job[1]], env=env,
                           capture_output=True, encoding='utf-8', errors='replace')
        return job, r, time.time() - t

    failed, n = [], workers()
    print(f'{len(jobs)} conversions, {n} at a time', flush=True)
    with concurrent.futures.ThreadPoolExecutor(n) as pool:
        for i, f in enumerate(concurrent.futures.as_completed([pool.submit(run, j) for j in jobs])):
            (kind, name), r, took = f.result()
            print(f'--- {i + 1}/{len(jobs)} {kind} {name}: {"done" if r.returncode == 0 else "FAILED"} in {took:.0f} s')
            print(r.stdout + r.stderr, flush=True)
            if r.returncode:
                failed.append(name)
    return failed


class Tee:
    def __init__(self, a, b): self.a, self.b = a, b
    def write(self, s): self.a.write(s); self.b.write(s); self.b.flush()
    def flush(self): self.a.flush(); self.b.flush()


def log(path):
    f = open(path, 'a', encoding='utf-8', errors='replace')
    sys.stdout, sys.stderr = Tee(sys.stdout, f), Tee(sys.stderr, f)


def packages():
    """numpy and Pillow (requirements.txt), installed for this user when missing"""
    try:
        import numpy, PIL
    except ImportError:
        print('Installing numpy and Pillow...', flush=True)
        subprocess.run([sys.executable, '-m', 'pip', 'install', '--user', '-r',
                        os.path.join(os.path.dirname(os.path.abspath(__file__)), 'requirements.txt')], check=True)


def main():
    a = argparse.ArgumentParser()
    a.add_argument('zip', nargs='?')
    a.add_argument('--job', nargs=2, help=argparse.SUPPRESS)   # (one conversion, for convert)
    a.add_argument('--port')
    a.add_argument('--only', choices=('tracks', 'cars'))
    a.add_argument('--one')
    a = a.parse_args()
    if a.port:
        os.environ['SR2_TY_PORT'] = a.port
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import paths
    if a.job:
        kind, name = a.job
        if kind == 'car':
            car(paths, name)
        else:
            track(paths, dict((n, c) for c, n in TRACKS)[name], name, os.path.join(rom_dir(paths), 'banked_crom.bin'))
        return
    if not a.zip:
        sys.exit('usage: import_tenyear.py <zip>')
    os.makedirs(paths.WORK, exist_ok=True)
    log(os.path.join(paths.WORK, 'import.log'))
    packages()
    print('Checking', os.path.basename(a.zip), '...', flush=True)
    if sha256(a.zip) != ZIP_SHA256:
        sys.exit('This is not the expected file (its SHA-256 differs): nothing imported.')
    os.makedirs(paths.WORK, exist_ok=True)
    unpack(a.zip, os.path.join(paths.WORK, 'game'))
    jobs = []
    if a.only != 'cars':
        import navigatore
        navigatore.voci()
        rom_dir(paths)
        jobs += [('track', name) for code, name in TRACKS
                 if not os.path.exists(os.path.join(paths.PORT, 'tracks', name.lower().replace(' ', '_'), '.done'))]
    if a.only != 'tracks':
        jobs += [('car', n) for n in car_names(paths) if not os.path.exists(os.path.join(paths.PORT, 'cars', n, '.done'))]
    if a.one:
        jobs = [j for j in jobs if j[1] == a.one]
    failed = convert(jobs) if jobs else []
    if failed:
        sys.exit('Not imported: ' + ', '.join(failed) + ' (run the game again to retry)')
    if not a.only and not a.one:
        with open(os.path.join(paths.PORT, 'tracks', 'tenyear.txt'), 'w') as f:
            f.write(VERSION + '\n')
        # (the unpacked game and the intermediate files)
        for d in ('game', 'out_auto', 'data', 'piste'):
            shutil.rmtree(os.path.join(paths.WORK, d), ignore_errors=True)
    print('Done.')


if __name__ == '__main__':
    main()
