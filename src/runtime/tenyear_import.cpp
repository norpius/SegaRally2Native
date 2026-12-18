#include "tenyear_import.h"

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>

#include <cstdio>
#include <cstdlib>
#include <string>

namespace {

// (tools/tenyear/import_tenyear.py: the same name and version)
constexpr const char* ZIP = "Sega-Rally-2-Championship_Win_EN_Preinstalled-game-Ready-to-play-on-IPX-Web-Lobby.zip";
constexpr int VERSION = 1;
constexpr const char* SCRIPT = "tools\\tenyear\\import_tenyear.py";

bool exists(const std::string& p) { return GetFileAttributesA(p.c_str()) != INVALID_FILE_ATTRIBUTES; }

std::string folder_of(const std::string& p) {
    const size_t at = p.find_last_of("\\/");
    return at == std::string::npos ? std::string() : p.substr(0, at + 1);
}

std::string first_line(const char* path) {
    char line[512] = "";
    if (FILE* f = fopen(path, "r")) {
        if (!fgets(line, sizeof line, f)) line[0] = 0;
        fclose(f);
    }
    std::string s = line;
    while (!s.empty() && (s.back() == '\n' || s.back() == '\r' || s.back() == ' ')) s.pop_back();
    return s;
}

// Runs a command line to its end; -1 when it could not start
int run(std::string command, DWORD flags) {
    STARTUPINFOA si{};
    si.cb = sizeof si;
    PROCESS_INFORMATION pi{};
    if (!CreateProcessA(nullptr, command.data(), nullptr, nullptr, FALSE, flags, nullptr, nullptr, &si, &pi)) return -1;
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD code = 1;
    GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return int(code);
}

// A Python 3.10 or later: SR2_PYTHON, the one build.bat used, the launcher, the PATH
std::string find_python() {
    const std::string built = first_line("tools\\tenyear\\python.txt");
    const char* env = getenv("SR2_PYTHON");
    for (const std::string& p : {env ? "\"" + std::string(env) + "\"" : std::string(), built, std::string("py -3"), std::string("python")})
        if (!p.empty() && run(p + " -c \"import sys; sys.exit(sys.version_info < (3, 10))\"", CREATE_NO_WINDOW) == 0) return p;
    return {};
}

}  // namespace

void tenyear_import_at_startup(const std::string& rom_zip, const std::string& exe_folder) {
    std::string zip;
    for (const std::string& dir : {folder_of(rom_zip), exe_folder, std::string(".\\")})
        if (!dir.empty() && exists(dir + ZIP)) {
            zip = dir + ZIP;
            break;
        }
    if (zip.empty() || !exists(SCRIPT)) return;
    if (atoi(first_line("tracks\\tenyear.txt").c_str()) == VERSION || exists("tenyear_work\\skip")) return;
    const int answer = MessageBoxA(nullptr,
        "Your copy of Sega Rally 2 (PC) is next to the ROM.\n\n"
        "Import its 10 Year Championship tracks and cars now? It is done once, takes a few\n"
        "minutes and some GB of disk. A window shows the progress (the first time it may\n"
        "install the Python packages numpy and Pillow).\n\n"
        "No: do not ask again (delete tenyear_work\\skip to be asked).",
        "Sega Rally 2 Native", MB_YESNOCANCEL | MB_ICONQUESTION);
    if (answer == IDNO) {
        CreateDirectoryA("tenyear_work", nullptr);
        if (FILE* f = fopen("tenyear_work\\skip", "w")) fclose(f);
    }
    if (answer != IDYES) return;
    const std::string python = find_python();
    if (python.empty()) {
        MessageBoxA(nullptr, "Python 3.10 or later was not found: install it from python.org and start the game again.\n"
                             "(Or give its path in the SR2_PYTHON environment variable.)",
                    "Sega Rally 2 Native", MB_OK | MB_ICONWARNING);
        return;
    }
    printf("[10year] importing from %s\n", zip.c_str());
    const int code = run(python + " " + SCRIPT + " \"" + zip + "\" --port .", CREATE_NEW_CONSOLE);
    if (code != 0)
        MessageBoxA(nullptr, "The import did not finish. The game starts with what was imported;\n"
                             "it will ask again next time. The log is in tenyear_work\\import.log.",
                    "Sega Rally 2 Native", MB_OK | MB_ICONWARNING);
}
