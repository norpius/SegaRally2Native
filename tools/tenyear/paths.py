# Where the converters read and write (import_tenyear.py sets them; SR2_TY_* override)
import os

QUI = os.path.dirname(os.path.abspath(__file__))
PORT = os.path.abspath(os.environ.get('SR2_TY_PORT') or os.path.join(QUI, '..', '..'))   # the game's folder
WORK = os.path.abspath(os.environ.get('SR2_TY_WORK') or os.path.join(PORT, 'tenyear_work'))
BINDATA = os.path.abspath(os.environ.get('SR2_TY_BIN') or os.path.join(WORK, 'game', 'SEGA RALLY 2', 'BINDATA'))
TENYEAR = os.path.join(BINDATA, 'TENYEAR')
