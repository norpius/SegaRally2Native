// The optional import of the PC version's tracks and cars (10 Year Championship): when the player's own copy of
// that game sits next to srally2.zip, tools/tenyear/import_tenyear.py (which checks it by its SHA-256) is run once
#pragma once
#include <string>

void tenyear_import_at_startup(const std::string& rom_zip, const std::string& exe_folder);
