# Tracks and cars from Sega Rally 2 PC (10 Year Championship)

Optional. Nothing of that game is in this repository: the port reads them from the player's own copy.

Put `Sega-Rally-2-Championship_Win_EN_Preinstalled-game-Ready-to-play-on-IPX-Web-Lobby.zip` next to
`srally2.zip` and start the game. It asks once, then runs `import_tenyear.py`, which checks the file's
SHA-256 and writes `tracks/`, `cars/` (each with its menu picture and the name the race HUD shows), `res/navi/` and the START pictures in `textures/2d/` next to the game.

- Needs Python 3.10 or later, with numpy and Pillow (installed by the script when missing). The game uses
  `SR2_PYTHON`, else the Python `build.bat` used, else `py -3` or `python`.
- Converts several tracks and cars at once (`SR2_TY_JOBS` sets how many), and takes a few GB. An interrupted import carries on where it stopped.
- The textures are the PC game's own, at their size.
- By hand: `python tools/tenyear/import_tenyear.py <zip>` (`--only tracks|cars`, `--one <NAME>`).
- To import again, delete `tracks/` and `cars/`. The log is `tenyear_work/import.log`.
