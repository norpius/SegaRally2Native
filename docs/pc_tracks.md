# Tracks and cars from Sega Rally 2 PC (10 Year Championship)

How the optional import works and what the port does with its output. For the player's side (which file, what
to install) see `tools/tenyear/README.md`. Nothing of the PC game is in this repository: everything below is made
on the player's machine from the player's own copy.

## The import

The game looks for the zip at startup (`src/runtime/tenyear_import.cpp`), asks once, and runs
`tools/tenyear/import_tenyear.py`. The script checks the SHA-256, unpacks `BINDATA` and converts 17 tracks
(the distinct roads among the 41 stages) and 26 cars, several at a time. `tracks/tenyear.txt` marks a finished
import.

| Script | Reads | Writes |
|---|---|---|
| `strada.py` | `.dat` ground, `.lin` racing line, scenery (walls), `.nav` | `road.bin`: collisions, walls, progress lines, arrows |
| `esporta.py` | `.dat`, `.txr`, `.tre`, `tree_*`, sky files, `.sea` | `scene.bin` |
| `carta.py` | the scenery | menu card and START picture |
| `traguardi.py` | `finish.mdl`, `cp_*.mdl`, `start_parts.mdl` | arches, banners, `gates` |
| `camere.py` | `.pcm` / `.cam` / `.acm` / `.vsc` | replay cameras, `cams` |
| `navigatore.py` | `.nav`, the navigator's WAVs | `nav`, `res/navi/` |
| `attori.py` | `HERI.MOT` | `actors.bin` (the helicopter) |
| `auto/importa_auto.py`, `auto/esporta_auto.py` | `*.mdl`, `*.txr` of each car | `cars/<NAME>/` |
| `auto/anteprima_menu.py`, `auto/nome_hud.py` | the converted car | menu picture, HUD name |

`stage.py` reads the PC formats, `smusso.py` rounds the scenery, `copertura.py` and `gallerie.py` darken tunnels.
The script and variable names are Italian: `strada` = road, `esporta` = export, `auto` = car, `pista` = track.

## In the port

For the arcade game an imported track **is DESERT**: when it is chosen, its road is written in memory over
DESERT's collision data, and its scenery is drawn in DESERT's place. Leaving the race puts everything back.
The ROM files are never changed.

| File | What it does |
|---|---|
| `src/runtime/pc_track.cpp`, `src/video/pc_track.h` | the list of tracks and cars, the road over DESERT, records, replay cameras, navigator |
| `src/video/pc_scene.cpp`, `src/video/shaders/pc.*` | draws the PC scenery, sky, water and the helicopter |
| `src/video/r3d_scene.cpp` | draws an imported car in the Impreza's place |
| `src/audio/navi_voice.cpp` | plays the PC navigator's words |
| `src/ui/frontend.cpp` | PLAY > 10 YEAR CHAMPIONSHIP (TRACK, CAR, GEARS) |

- **Cars** use the Impreza's physics, sound and matrices; only the model changes. Wheels are moved to each car's
  own arches (`hubs.txt`). The HUD shows the car's name in place of the Impreza's.
- **Records** are kept per track in `save/tracks/<name>.rec`, starting from factory times. The arcade's backup
  memory is left as it was.
- **Navigator** (OPTIONS > AUDIO > NAVIGATOR): ARCADE, or the PC game's male or female voice. With a PC voice
  the arrows' distance and call words are set to -1 so the arcade co-driver is silent.
- **Surfaces**: the PC ground codes are written into the road, so grip, sound, smoke, puddles and snow follow them.

## Format notes

- PC coordinates are left-handed like the arcade's: a rotation and a translation are enough. `.lin` point 0
  goes to (0, 15.32), heading +z.
- `.dat`: 32-byte ground records. In the section table each entry has a near and a far model; the far one must
  be skipped, or both are drawn over each other.
- `.lin`: point count at +4, then 4 floats per point from +8 (x and z used).
- Sky textures (`.sky`, `_yama.txr`) are ARGB4444. `.pb` files hold 32-byte vertices from +0x40 (position,
  BGRA colour at +0x10, uv at +0x18).
- Car `.mdl`: each block ends with a descriptor `[vb, ib, head, nverts, nidx, 1, 10]`; `.txr` is the same RTEX
  as the tracks'.
- `.nav` words are indices into the executable's table of 71 words per voice.
- Arcade collisions: walls are polygons flagged `0x8000` and must form continuous bands; every section needs its
  three lines (end, left, right), or the game shows "turn around".

## Known limits

- Time limit, map and HUD layout are DESERT's.
- Opponents' paths, spectators and the flag starter are not imported.
- The helicopter's speed (30 frames a second) and the moment it starts are not in the data files: chosen here.
- Car paint, lights and exhaust flames are an approximation of the PC game's look.
- ESCORT is left out: its axes and proportions differ from the other cars'.

## Testing variables

| Variable | Effect |
|---|---|
| `SR2_DEBUG_JUMP=course,car,gears,track,pccar` | straight into a race (track: index in `tracks/`, pccar: 1-based) |
| `SR2_PCCAR=<NAME>` | force an imported car |
| `SR2_PILOT=-150` | steer by itself along a PC track |
| `SR2_NAVI_LOG=1` | print the navigator's zones |
| `SR2_REC_DIR=<dir>` | another folder for the records |
| `SR2_PYTHON`, `SR2_TY_PORT`, `SR2_TY_WORK`, `SR2_TY_BIN`, `SR2_TY_JOBS` | the importer's Python, folders and parallel jobs |
