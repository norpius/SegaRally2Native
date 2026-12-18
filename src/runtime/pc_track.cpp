// The imported PC tracks (pc_track.h). A road is blocks of {u32 offset, u32
// length, bytes} over the banked CROM (top bit of the offset: the program
// ROM), with DESERT's bytes kept to put back.
#include <cmath>
#include <algorithm>
#include <atomic>
#include <cstdio>
#include <cstring>
#include <cwctype>
#include <system_error>
#include <filesystem>
#include <vector>

#include "../audio/navi_voice.h"
#include "../video/pc_track.h"
#include "game_ram.h"
#include "inputs.h"
#include "ppc_rt.h"
#include "stats.h"

extern std::vector<uint8_t> g_crom, g_banked;   // runtime.cpp


bool backup_ram_kept();          // runtime.cpp (runtime.h brings windows.h, whose `near` is a macro)
void backup_ram_hold(bool on);

namespace {
struct Block {
    bool program;
    size_t at;
    std::vector<uint8_t> track, desert;
};

// The PC navigator's zones (tracks/<name>/nav, tools/tenyear/navigatore.py): where a phrase is said, and the phrase (words of
// audio/navi_voice.cpp: the distance first, if there is one)
struct NavZone {
    float x, z, radius;
    std::vector<int> words;
};

// A camera of the replay (tracks/<name>/cams, tools/tenyear/camere.py): its position and the four corners (x, z) of the zone it covers
struct ReplayCam {
    float pos[3];
    float quad[8];
    int mode = 0;       // 1: the lens frames the car (value = how tight); else a fixed lens of `zoom` degrees (the PC game's)
    float zoom = 0;
};

struct Track {
    std::string name, stage;
    std::vector<Block> road;
    bool snow = false;
    std::vector<float> line;   // x, z, tarmac (1 or 0)
    std::vector<float> light;  // x, z, baked light
    std::vector<NavZone> nav;
    std::vector<ReplayCam> cams;
    std::vector<float> checkpoints;   // track points of the checkpoint arches (the lap line is the start)
    std::vector<float> water;         // x, z of the middle of each road cell on water (ground code 4: a puddle)
};

std::vector<float> read_gates(const std::string& path) {
    std::vector<float> list;
    FILE* f = fopen(path.c_str(), "r");
    if (!f) return list;
    char line[128];
    while (fgets(line, sizeof line, f)) {
        float p;
        if (sscanf(line, "cp %f", &p) == 1) list.push_back(p);
    }
    fclose(f);
    return list;
}

std::vector<ReplayCam> read_cams(const std::string& path) {
    std::vector<ReplayCam> list;
    FILE* f = fopen(path.c_str(), "r");
    if (!f) return list;
    char line[512];
    while (fgets(line, sizeof line, f)) {
        ReplayCam c{};
        if (sscanf(line, "%f %f %f %f %f %f %f %f %f %f %f %d %f", &c.pos[0], &c.pos[1], &c.pos[2], &c.quad[0], &c.quad[1], &c.quad[2], &c.quad[3],
                   &c.quad[4], &c.quad[5], &c.quad[6], &c.quad[7], &c.mode, &c.zoom) >= 11)
            list.push_back(c);
    }
    fclose(f);
    return list;
}

std::vector<NavZone> read_nav(const std::string& path) {
    std::vector<NavZone> list;
    FILE* f = fopen(path.c_str(), "r");
    if (!f) return list;
    char line[256];
    while (fgets(line, sizeof line, f)) {
        NavZone z{};
        int dist = -1, used = 0;
        if (sscanf(line, "%f %f %f %d%n", &z.x, &z.z, &z.radius, &dist, &used) < 4) continue;
        if (dist >= 0) z.words.push_back(dist);
        const char* p = line + used;
        for (int w, n; sscanf(p, " %d%n", &w, &n) == 1; p += n) z.words.push_back(w);
        if (!z.words.empty()) list.push_back(std::move(z));
    }
    fclose(f);
    return list;
}

std::vector<float> read_floats(const std::string& path) {
    std::vector<float> list;
    FILE* f = fopen(path.c_str(), "rb");
    if (!f) return list;
    float v[3];
    while (fread(v, 4, 3, f) == 3) list.insert(list.end(), v, v + 3);
    fclose(f);
    return list;
}

std::string read_text(const std::string& path) {
    std::string s;
    if (FILE* f = fopen(path.c_str(), "rb")) {
        char c;
        while (fread(&c, 1, 1, f) == 1 && c != '\n' && c != '\r' && s.size() < 16) s += c;
        fclose(f);
    }
    return s;
}

std::vector<Block> read_road(const std::string& path) {
    std::vector<Block> list;
    FILE* f = fopen(path.c_str(), "rb");
    if (!f) return list;
    uint32_t head[2];
    while (fread(head, 4, 2, f) == 2 && head[1] <= 0x1000000) {
        Block b{(head[0] & 0x80000000u) != 0, head[0] & 0x7FFFFFFFu, std::vector<uint8_t>(head[1]), {}};
        if (fread(b.track.data(), 1, b.track.size(), f) != b.track.size()) break;
        list.push_back(std::move(b));
    }
    fclose(f);
    return list;
}

// The program ROM's data the game has copied into its RAM at the same address (the replay cameras' table, 0x135840): written too
void ram_copy(const Block& b, const std::vector<uint8_t>& bytes) {
    if (!b.program || b.at >= 0x400000) return;
    for (size_t i = 0; i < bytes.size(); i++) wr8(uint32_t(b.at + i), bytes[i]);
}

// Read once, in the folders' order
std::vector<Track>& tracks() {
    static std::vector<Track> list = [] {
        namespace fs = std::filesystem;
        std::vector<std::string> names;
        std::error_code ec;
        for (const auto& e : fs::directory_iterator("tracks", ec))
            if (e.is_directory(ec) && fs::exists(e.path() / "scene.bin", ec)) names.push_back(e.path().filename().string());
        std::sort(names.begin(), names.end());
        std::vector<Track> found;
        for (const std::string& n : names) {
            Track t{n, read_text("tracks/" + n + "/stage"), read_road("tracks/" + n + "/road.bin"), fs::exists("tracks/" + n + "/snow", ec),
                    read_floats("tracks/" + n + "/asphalt"),
                    read_floats("tracks/" + n + "/light"), read_nav("tracks/" + n + "/nav"), read_cams("tracks/" + n + "/cams"), read_gates("tracks/" + n + "/gates"), read_floats("tracks/" + n + "/water")};
            if (!t.road.empty() && int(found.size()) < PC_TRACKS_MAX) found.push_back(std::move(t));
        }
        return found;
    }();
    return list;
}

// The game's records (backup RAM's copy, docs/game_ram.md): the race is DESERT to the game, so while a track is on the
// block is the track's own (save/tracks/<name>.rec; a new track starts with the factory's times
// tables), and DESERT's and the other arcade records come back when it is left
constexpr uint32_t RECORDS = 0x4B2210, RECORDS_END = 0x4B3D1C;
uint32_t g_records[(RECORDS_END - RECORDS) / 4];

void records(bool keep) {
    for (uint32_t i = 0; i < (RECORDS_END - RECORDS) / 4; i++) {
        if (keep) g_records[i] = rd32(RECORDS + 4 * i);
        else wr32(RECORDS + 4 * i, g_records[i]);
    }
}

constexpr size_t RECORDS_WORDS = (RECORDS_END - RECORDS) / 4;
std::vector<uint32_t> g_track_saved;   // the track's block as its file has it

// (testing: SR2_REC_DIR, another folder than save/tracks, and written in test runs too)
std::string records_path(int track) {
    const char* dir = getenv("SR2_REC_DIR");
    if (!dir && !backup_ram_kept()) return {};
    return std::string(dir ? dir : "save/tracks") + "/" + tracks()[track].name + ".rec";
}

bool read_block(const std::string& path, std::vector<uint32_t>& out) {
    FILE* f = path.empty() ? nullptr : fopen(path.c_str(), "rb");
    if (!f) return false;
    out.resize(RECORDS_WORDS);
    const bool ok = fread(out.data(), 4, RECORDS_WORDS, f) == RECORDS_WORDS;
    fclose(f);
    return ok;
}

// A track with no file yet: the tables as they are, the player's times in them taken back to the factory's (times in
// ticks of 1/6000 s: a named entry 20 minutes, a lap of the lists 5:10; the rest of the block empty)
void factory_times() {
    for (uint32_t a = RECORDS; a < 0x4B2D20; a += 16)
        if (rd32(a) && rd32(a + 8) && rd32(a + 8) < 7200000u) wr32(a + 8, 7200000u);
    for (uint32_t a = 0x4B2D20; a < 0x4B2E00; a += 4)
        if (rd32(a) && rd32(a) < 1860000u) wr32(a, 1860000u);
    for (uint32_t a = 0x4B2E00; a < RECORDS_END; a += 4) wr32(a, 0);
}

void track_records_load(int track) {
    std::vector<uint32_t> block;
    if (read_block(records_path(track), block))
        for (size_t i = 0; i < RECORDS_WORDS; i++) wr32(RECORDS + uint32_t(4 * i), block[i]);
    else
        factory_times();
    g_track_saved.resize(RECORDS_WORDS);
    for (size_t i = 0; i < RECORDS_WORDS; i++) g_track_saved[i] = rd32(RECORDS + uint32_t(4 * i));
}

// The track's file, when the game has changed its tables
void track_records_save(int track) {
    const std::string path = records_path(track);
    if (path.empty() || g_track_saved.size() != RECORDS_WORDS) return;
    std::vector<uint32_t> now(RECORDS_WORDS);
    for (size_t i = 0; i < RECORDS_WORDS; i++) now[i] = rd32(RECORDS + uint32_t(4 * i));
    if (now == g_track_saved) return;
    std::error_code ec;
    std::filesystem::create_directories(std::filesystem::path(path).parent_path(), ec);
    if (FILE* f = fopen(path.c_str(), "wb")) {
        fwrite(now.data(), 4, RECORDS_WORDS, f);
        fclose(f);
        g_track_saved = std::move(now);
        printf("[track] records of %s saved\n", tracks()[track].name.c_str());
    }
}
// Each rear wheel's mark: where its two edges were last, and how dark
struct Trail {
    bool on = false;
    float left[3], right[3], x, z, dark;
} g_trail[2];

// How big the player's snow plume is (1: the measured one): the speed over 150 km/h, by 0.6
// going straight up to 1.4 in a tight bend or a slide
std::atomic<float> g_plume{0.0f};
float g_heading = 0.0f, g_turn = 0.0f;

void clear_marks() {
    g_trail[0].on = g_trail[1].on = false;
    std::lock_guard<std::mutex> hold(g_pc_marks.lock);
    g_pc_marks.vertices.clear();
    g_pc_marks.next = 0;
    g_pc_marks.generation++;
}

void add_quad(const PcMarkVertex (&q)[4]) {
    static const int order[6] = {0, 1, 2, 2, 1, 3};
    std::lock_guard<std::mutex> hold(g_pc_marks.lock);
    std::vector<PcMarkVertex>& v = g_pc_marks.vertices;
    if (v.size() < PC_MARK_VERTICES) {
        for (int i : order) v.push_back(q[i]);
    } else {
        for (int i = 0; i < 6; i++) v[g_pc_marks.next + i] = q[order[i]];
        g_pc_marks.next = (g_pc_marks.next + 6) % PC_MARK_VERTICES;
    }
    g_pc_marks.generation++;
}

// The car (docs/game_ram.md): +0 position, +0x0C velocity in m a frame, +0x1A minus the heading,
// +0x34 the ground's height under each wheel, +0x46 the ground under them (a nibble a wheel)
// The navigator: a phrase when the car comes into a zone (once: it has to leave it to be said again)
std::vector<char> g_nav_in;
int g_nav_track = -1;
std::atomic<int> g_navi_mode{0};   // pc_navi_voice
int g_navi_written = 0;            // ...as the loaded road's notes have it

// The road's arrows (program ROM 0x0E52E8: 24 bytes each; word 2 the distance the arcade voice says, "one hundred", the
// last word its call of the bend) as they are written: with the 10 Year's voices both are -1, and the arcade says nothing
std::vector<uint8_t> road_bytes(const Block& b, int mode) {
    std::vector<uint8_t> out = b.track;
    if (mode && b.program && b.at == 0x0E52E8)
        for (size_t at = 0; at + 48 <= out.size(); at += 24) memset(&out[at + 8], 0xFF, 4), memset(&out[at + 20], 0xFF, 4);
    return out;
}

void nav_check(float x, float z) {
    if (!g_navi_mode.load()) return;
    const int t = g_pc_track.load();
    if (t < 0) return;
    const std::vector<NavZone>& zones = tracks()[t].nav;
    if (g_nav_track != t || g_nav_in.size() != zones.size()) {
        g_nav_track = t;
        g_nav_in.assign(zones.size(), 1);   // (the first look: those it stands in are not said)
    }
    for (size_t i = 0; i < zones.size(); i++) {
        const float d = std::hypot(x - zones[i].x, z - zones[i].z);
        if (!g_nav_in[i] && d < zones[i].radius) {
            g_nav_in[i] = 1;
            navi_voice_say(zones[i].words.data(), int(zones[i].words.size()));
            if (getenv("SR2_NAVI_LOG")) printf("[navi] zone %zu at %.0f %.0f, %zu words\n", i, x, z, zones[i].words.size());
        } else if (g_nav_in[i] && d > zones[i].radius * 1.2f + 2.0f)
            g_nav_in[i] = 0;
    }
}

void lay_marks() {
    const uint32_t car = rd32(0x2242B0);
    if (!car || car >= 0x800000 || rd32(game_ram::PHASE) != 1) {
        g_trail[0].on = g_trail[1].on = false;
        g_pc_car_flame_a = g_pc_car_flame_b = 0.0f;
        g_pc_car_brake = 0.0f;
        return;
    }
    auto rdf = [](uint32_t at) { uint32_t u = rd32(at); float v; memcpy(&v, &u, 4); return v; };
    const float x = rdf(car), z = rdf(car + 8), vx = rdf(car + 0x0C) * 60.0f, vz = rdf(car + 0x14) * 60.0f;
    nav_check(x, z);
    const float h = -float(int16_t(rd16(car + 0x1A))) * 6.2831853f / 65536.0f;
    const float fx = std::sin(h), fz = std::cos(h), rx = fz, rz = -fx;
    const float speed = std::sqrt(vx * vx + vz * vz);
    const float slip = speed > 4.0f ? std::fabs(std::atan2(vx * rx + vz * rz, vx * fx + vz * fz)) * 57.2958f : 0.0f;
    const float brake = g_inputs.brake / 255.0f, gas = g_inputs.accel / 255.0f;
    const float yaw = std::fabs(std::remainder(h - g_heading, 6.2831853f)) * 57.2958f * 60.0f;   // degrees a second
    g_heading = h;
    const float bend = yaw > 400.0f ? 0.0f : std::clamp(std::max((yaw - 4.0f) / 36.0f, (slip - 3.0f) / 15.0f), 0.0f, 1.0f);
    g_turn += (bend - g_turn) * 0.08f;   // (no jumps as the wheel moves)
    g_plume = std::min(1.8f, speed * 3.6f / 150.0f * (0.6f + 0.8f * g_turn));
    float dark = std::clamp((slip - 4.0f) / 8.0f, 0.0f, 1.0f);
    if (speed > 8.0f) dark = std::max(dark, std::clamp((brake - 0.3f) / 0.5f, 0.0f, 1.0f));
    if (speed > 0.5f && speed < 14.0f && gas > 0.7f) dark = std::max(dark, 0.8f * (1.0f - speed / 14.0f) + 0.2f);
    {   // The exhausts' pops under braking (the PC game's bkfire nodes): each pipe now and then spits a flame that fades in a few frames
        static float pop[2];
        static uint32_t seed = 12345u;
        auto rnd = [&]() { seed = seed * 1664525u + 1013904223u; return float(seed >> 8) / 16777216.0f; };
        const bool braking = brake > 0.4f && speed > 10.0f;
        for (int i = 0; i < 2; i++) {
            if (braking && pop[i] <= 0.0f && rnd() < 0.09f) pop[i] = 0.6f + 0.4f * rnd();
            pop[i] = std::max(0.0f, pop[i] - 0.11f);
        }
        g_pc_car_brake = brake;
        g_pc_car_flame_a = pop[0];
        g_pc_car_flame_b = pop[1];
    }
    const uint32_t ground = rd16(car + 0x46);
    for (int w = 0; w < 2; w++) {
        Trail& t = g_trail[w];
        const float side = w ? 0.72f : -0.72f;
        // (the picture is a frame behind the car's memory: without that the mark ran ahead of the wheel)
        constexpr float BACK = 1.4f, LATE = 1.2f / 60.0f;
        const float px = x - BACK * fx + side * rx - vx * LATE, pz = z - BACK * fz + side * rz - vz * LATE;
        const unsigned type = (ground >> (8 + 4 * w)) & 15;
        const bool tarmac = type <= 1 || type == 8 || type == 9;
        if (!tarmac || dark < 0.15f) {
            t.on = false;
            continue;
        }
        // (the PC ground is drawn 0.22 m under the collision's height)
        const float py = rdf(car + 0x34 + 4 * (2 + w)) - 0.22f + 0.035f;
        const float moved = t.on ? std::hypot(px - t.x, pz - t.z) : 0.0f;
        if (t.on && moved < 0.3f) continue;
        const float left[3] = {px - 0.11f * rx, py, pz - 0.11f * rz}, right[3] = {px + 0.11f * rx, py, pz + 0.11f * rz};
        if (t.on && moved < 4.0f) {
            auto vertex = [](const float* p, float u, float a) {
                return PcMarkVertex{{p[0], p[1], p[2]}, {u, 0.5f}, uint32_t(a * 200.0f) << 24 | 0x00060606u};
            };
            const PcMarkVertex quad[4] = {vertex(t.left, 0, t.dark), vertex(t.right, 1, t.dark), vertex(left, 0, dark),
                                          vertex(right, 1, dark)};
            add_quad(quad);
        }
        t.on = true, t.x = px, t.z = pz, t.dark = dark;
        memcpy(t.left, left, sizeof left), memcpy(t.right, right, sizeof right);
    }
}
}  // namespace

namespace {
struct PcCarEntry { std::string folder; std::wstring name; };
const std::vector<PcCarEntry>& pc_cars() {
    static const std::vector<PcCarEntry> list = [] {
        std::vector<PcCarEntry> out;
        std::error_code ec;
        for (const auto& e : std::filesystem::directory_iterator("cars", ec)) {
            if (!e.is_directory() || !std::filesystem::exists(e.path() / "car.bin")) continue;
            PcCarEntry c;
            c.folder = e.path().filename().string();
            std::wstring fallback(c.folder.begin(), c.folder.end());
            for (wchar_t& ch : fallback) ch = wchar_t(towupper(ch));
            c.name = fallback;
            if (FILE* f = fopen((e.path() / "name.txt").string().c_str(), "rb")) {
                char line[96] = {};
                if (fgets(line, sizeof line, f)) {
                    std::string s(line);
                    while (!s.empty() && (s.back() == '\n' || s.back() == '\r' || s.back() == ' ')) s.pop_back();
                    if (!s.empty()) c.name.assign(s.begin(), s.end());
                }
                fclose(f);
            }
            out.push_back(std::move(c));
        }
        std::sort(out.begin(), out.end(), [](const PcCarEntry& a, const PcCarEntry& b) { return a.name < b.name; });
        return out;
    }();
    return list;
}
}  // namespace

int pc_car_count() { return int(pc_cars().size()); }
std::string pc_car_dir(int n) { return n >= 1 && n <= pc_car_count() ? "cars/" + pc_cars()[n - 1].folder : std::string(); }
std::wstring pc_car_name(int n) { return n >= 1 && n <= pc_car_count() ? pc_cars()[n - 1].name : std::wstring(); }

int pc_track_count() { return int(tracks().size()); }

std::string pc_track_name(int track) {
    if (track < 0 || track >= pc_track_count()) return {};
    std::string s = tracks()[track].name;
    for (char& c : s) c = c == '_' ? ' ' : char(toupper((unsigned char)c));
    return s;
}

std::string pc_track_stage(int track) { return track >= 0 && track < pc_track_count() ? tracks()[track].stage : std::string(); }

std::string pc_track_dir(int track) {
    return track >= 0 && track < pc_track_count() ? "tracks/" + tracks()[track].name : std::string();
}

float pc_track_plume() { return g_plume; }

bool pc_track_snow_dirt() {
    const int t = g_pc_track.load();
    std::error_code ec;
    return pc_track_snowy() || (t >= 0 && std::filesystem::exists("tracks/" + tracks()[t].name + "/snowdirt", ec));
}
bool pc_track_snowy() {
    const int t = g_pc_track.load();
    return t >= 0 && tracks()[t].snow;
}

bool pc_track_asphalt(float x, float z) {
    const int t = g_pc_track.load();
    if (t < 0) return false;
    const std::vector<float>& line = tracks()[t].line;
    float best = 1e30f, tar = 0.0f;
    for (size_t i = 0; i + 2 < line.size(); i += 3) {
        const float dx = line[i] - x, dz = line[i + 1] - z, d = dx * dx + dz * dz;
        if (d < best) best = d, tar = line[i + 2];
    }
    return tar > 0.5f;
}

bool pc_track_water(float x, float z) {
    const int t = g_pc_track.load();
    if (t < 0) return false;
    const std::vector<float>& w = tracks()[t].water;
    for (size_t i = 0; i + 1 < w.size(); i += 2) {
        const float dx = w[i] - x, dz = w[i + 1] - z;
        if (dx * dx + dz * dz < 3.3f * 3.3f) return true;
    }
    return false;
}

float pc_track_light(float x, float z) {
    const int t = g_pc_track.load();
    if (t < 0) return 1.0f;
    const std::vector<float>& line = tracks()[t].light;
    float best = 1e30f, second = 1e30f, v = 1.0f, v2 = 1.0f;
    for (size_t i = 0; i + 2 < line.size(); i += 3) {
        const float dx = line[i] - x, dz = line[i + 1] - z, d = dx * dx + dz * dz;
        if (d < best) second = best, v2 = v, best = d, v = line[i + 2];
        else if (d < second) second = d, v2 = line[i + 2];
    }
    // (between the two nearest points, so it changes without steps)
    const float a = std::sqrt(best), b = std::sqrt(second);
    return b < 1e14f && a + b > 1e-3f ? (v * b + v2 * a) / (a + b) : v;
}

std::vector<float> pc_track_checkpoints(int track) {
    return track >= 0 && track < pc_track_count() ? tracks()[track].checkpoints : std::vector<float>{};
}

uint32_t pc_track_id() {
    const int t = g_pc_track.load();
    if (t < 0) return 0;
    uint32_t h = 2166136261u;
    for (unsigned char c : tracks()[t].name) h = (h ^ c) * 16777619u;
    return h;
}

void pc_navi_voice(int mode) { g_navi_mode = mode; }

// The best time in the track's STAGE TOP 3 (the first entry of the table at 0x4B2B90, ticks of 1/6000 s); 0: none yet
// (the factory's entries are 20 minutes and more)
uint32_t pc_track_best(int track) {
    const char* dir = getenv("SR2_REC_DIR");
    if (track < 0 || track >= pc_track_count()) return 0;
    std::vector<uint32_t> block;
    if (!read_block(std::string(dir ? dir : "save/tracks") + "/" + tracks()[track].name + ".rec", block)) return 0;
    const uint32_t ticks = block[(0x4B2B98 - RECORDS) / 4];
    return ticks < 7200000u ? ticks : 0;
}

void pc_track_select(int track) {
    const int now = g_pc_track.load();
    if (track == now || track >= pc_track_count()) return;
    auto rom_of = [](const Block& b) -> std::vector<uint8_t>& { return b.program ? g_crom : g_banked; };
    if (track >= 0)
        for (const Block& b : tracks()[track].road)
            if (b.at + b.track.size() > rom_of(b).size()) return;
    if (now >= 0) {   // DESERT back first: the last written first
        std::vector<Block>& road = tracks()[now].road;
        for (size_t i = road.size(); i--;) memcpy(&rom_of(road[i])[road[i].at], road[i].desert.data(), road[i].desert.size());
        for (size_t i = road.size(); i--;) ram_copy(road[i], road[i].desert);
        track_records_save(now);
        records(false);
        if (track < 0) backup_ram_hold(false);
    }
    if (track >= 0) {
        for (Block& b : tracks()[track].road) {
            std::vector<uint8_t>& rom = rom_of(b);
            b.desert.assign(rom.begin() + b.at, rom.begin() + b.at + b.track.size());
            const std::vector<uint8_t> bytes = road_bytes(b, g_navi_mode.load());
            memcpy(&rom[b.at], bytes.data(), bytes.size());
            ram_copy(b, bytes);
        }
        if (now < 0) records(true), backup_ram_hold(true);   // the arcade's records as they are now
        track_records_load(track);
    }
    clear_marks();
    navi_voice_stop();
    g_nav_track = -1;
    g_navi_written = g_navi_mode.load();
    g_pc_track = track;
    printf("[track] %s\n", track < 0 ? "DESERT back" : tracks()[track].name.c_str());
}

bool pc_track_replay() { return g_pc_track.load() >= 0 && rd32(game_ram::PHASE) == 3; }

// The end-of-race replay's speed (x0.25 .. x4): the game plays one recorded frame every 4 ticks (sub-count at 0x1AD9A4, the frame
// at 0x1AD9E0, a non-zero 0x22D640 stops the count). Slower: some ticks stopped; faster: some ticks counted twice
static const float kSpeeds[] = {0.25f, 0.5f, 1.0f, 2.0f, 4.0f};
static int g_speed_i = 2;
static std::atomic<unsigned> g_speed_stamp{0};
unsigned pc_replay_speed_stamp() { return g_speed_stamp; }
void pc_replay_speed_step(int dir) { g_speed_i = std::clamp(g_speed_i + dir, 0, 4); g_speed_stamp++; }
float pc_replay_speed() { return kSpeeds[g_speed_i]; }
static void replay_speed() {
    using namespace game_ram;
    static bool stopped = false;
    static float acc = 0;
    if (rd32(PHASE) != 3) { g_speed_i = 2; acc = 0; stopped = false; return; }
    if (const char* e = getenv("SR2_REP_SPEED")) { static bool once; if (!once) { once = true; for (int i = 0; i < 5; i++) if (std::fabs(kSpeeds[i] - float(atof(e))) < 0.01f) g_speed_i = i; } }
    const float s = kSpeeds[g_speed_i];
    if (s == 1.0f) { if (stopped) wr32(0x22D640, 0), stopped = false; return; }
    if (s < 1.0f) {
        acc += s;
        if (acc >= 1.0f) acc -= 1.0f, wr32(0x22D640, 0), stopped = false;
        else wr32(0x22D640, 1), stopped = true;
    } else {
        if (stopped) wr32(0x22D640, 0), stopped = false;
        acc += s - 1.0f;
        if (acc >= 1.0f) {   // (the extra ticks, a whole recorded frame when the count passes 3)
            const uint32_t extra = uint32_t(acc);
            acc -= float(extra);
            uint32_t tick = rd32(0x1AD9A4) + extra, frame = rd32(0x1AD9E0);
            if (tick > 3) frame += tick / 4, tick %= 4, wr32(0x1AD9E0, frame);
            wr32(0x1AD9A4, tick);
        }
    }
    if (getenv("SR2_DBG_REP")) printf("[spd] x%g frame %u sub %u flag %u\n", s, rd32(0x1AD9E0), rd32(0x1AD9A4), rd32(0x22D640));
}

static std::atomic<float> g_replay_zoom{1.0f};
float pc_replay_zoom() { return pc_track_replay() ? g_replay_zoom.load() : 1.0f; }
static float rdf(uint32_t a) { uint32_t u = rd32(a); float f; memcpy(&f, &u, 4); return f; }
// The replay's camera: the game cuts between its scenes by time (160 recorded frames each), the camera of a scene staying where the scene
// put it. On a PC track the camera is the PC file's: it stays while the car (the recorded frame's position) is in its zone, and it
// changes when the car leaves it, to the one whose zone the car enters
void replay_cameras() {
    using namespace game_ram;
    static int cur = -1, last_track = -1;
    if (rd32(PHASE) != 3) { cur = -1; g_replay_zoom = 1.0f; return; }
    const int t = g_pc_track.load();
    const std::vector<ReplayCam>& cams = tracks()[t].cams;
    if (cams.empty()) return;
    constexpr uint32_t kBase = 0x1AD3F8, kFrame = 0x1AD9E0, kCam = 0x1AD9A8;
    const uint32_t base = rd32(kBase), frame = rd32(kFrame);
    if (base < 0x200000 || base > 0x400000 || frame > 400) return;
    const float car[3] = {rdf(base + frame * 128), rdf(base + frame * 128 + 4), rdf(base + frame * 128 + 8)};
    if (!(std::fabs(car[0]) < 5000 && std::fabs(car[2]) < 5000)) return;
    auto inside = [&](const ReplayCam& c) {
        int s = 0;
        for (int i = 0; i < 4; i++) {
            const float *a = c.quad + 2 * i, *b = c.quad + 2 * ((i + 1) % 4);
            const float cr = (b[0] - a[0]) * (car[2] - a[1]) - (b[1] - a[1]) * (car[0] - a[0]);
            s += (cr > 0) - (cr < 0);
        }
        return std::abs(s) == 4;
    };
    auto dist = [&](const ReplayCam& c) { return std::hypot(c.pos[0] - car[0], c.pos[2] - car[2]); };
    if (last_track != t || cur < 0 || cur >= int(cams.size()) || !inside(cams[cur])) {
        last_track = t;
        int best = -1;
        for (int i = 0; i < int(cams.size()); i++)
            if (inside(cams[i]) && (best < 0 || dist(cams[i]) < dist(cams[best]))) best = i;
        if (best < 0)   // in none of the zones: the nearest camera
            for (int i = 0; i < int(cams.size()); i++)
                if (best < 0 || dist(cams[i]) < dist(cams[best])) best = i;
        cur = best;
    }
    {   // The lens (the PC game's: sr2 exe 0x468780): a fixed one of `zoom` degrees, or (mode 1) one that frames the car, as wide as an
        // object of 3.84 / zoom metres half-size at its distance; the arcade's own is 75 degrees. Smoothed (the car moves at 15 Hz)
        const ReplayCam& c = cams[cur];
        float fov = 75.0f;
        const float dx = c.pos[0] - car[0], dy = c.pos[1] - car[1] - 0.8f, dz = c.pos[2] - car[2];
        const float d = std::max(1.0f, std::sqrt(dx * dx + dy * dy + dz * dz));
        if (c.mode == 1 && c.zoom > 0) fov = 2.0f * std::atan(3.84f / (c.zoom * d)) * 57.29578f;
        else if (c.zoom > 0) fov = c.zoom;
        fov = std::clamp(fov, 4.0f, 75.0f);
        const float target = std::tan(37.5f * 0.0174533f) / std::tan(fov * 0.5f * 0.0174533f);
        static int last_cur = -1;
        g_replay_zoom = (last_cur != cur || g_replay_zoom <= 0) ? target : g_replay_zoom + (target - g_replay_zoom) * 0.25f;
        last_cur = cur;
        if (getenv("SR2_NO_ZOOM")) g_replay_zoom = 1.0f;
    }
    for (int i = 0; i < 3; i++) {
        float f = cams[cur].pos[i];
        uint32_t u;
        memcpy(&u, &f, 4);
        wr32(kCam + 4 * uint32_t(i), u);
    }
    if (getenv("SR2_DBG_REP")) { static int n; if (n++ % 20 == 0) printf("[zoom] mode %d val %.1f -> x%.2f\n", cams[cur].mode, cams[cur].zoom, g_replay_zoom.load()); }
    if (getenv("SR2_DBG_REP")) { static int n; if (n++ % 20 == 0) printf("[rep] car %.0f %.0f %.0f cam %d (%.0f %.0f %.0f) %s\n", car[0], car[1], car[2], cur, cams[cur].pos[0], cams[cur].pos[1], cams[cur].pos[2], inside(cams[cur]) ? "in" : "out"); }
}

void pc_track_frame() {
    using namespace game_ram;
    replay_speed();
    if (const char* l = getenv("SR2_LAPS"); l && rd32(PHASE) == 1) wr32(G_LAPS_TOTAL, uint32_t(atoi(l)));   // TEST: laps of the race
    if (g_pc_track.load() < 0) return;
    if (const int mode = g_navi_mode.load(); mode != g_navi_written) {   // (changed in the options, the race on)
        g_navi_written = mode;
        for (Block& b : tracks()[g_pc_track.load()].road)
            if (b.program && b.at == 0x0E52E8) {
                const std::vector<uint8_t> bytes = road_bytes(b, mode);
                memcpy(&g_crom[b.at], bytes.data(), bytes.size());
                ram_copy(b, bytes);
            }
        if (!mode) navi_voice_stop();
    }
    {
        const uint32_t car = rd32(PLAYER_CAR);
        const bool racing = car && car < 0x800000 && rd32(PHASE) == 1 && int32_t(rd32(G_RACE_TIME)) > 0;
        if (racing) {
            auto f = [](uint32_t at) { uint32_t u = rd32(at); float v; memcpy(&v, &u, 4); return v; };
            g_pc_car_x = f(car);
            g_pc_car_y = f(car + 4);
            g_pc_car_z = f(car + 8);
            g_pc_car_speed = std::hypot(f(car + 0x0C), f(car + 0x14)) * 60.0f;
            g_pc_race_seconds = double(int32_t(rd32(G_RACE_TIME))) / (60.0 * 100.0);
            g_pc_on_water = pc_track_water(g_pc_car_x.load(), g_pc_car_z.load());
            // the car's dirt, by the metres driven (the race clock standing still, a pause, adds none): snow on a snow track;
            // else dust off the tarmac, and a puddle soaks it with mud in a second and a half, worn off over a minute
            static int32_t last_time = 0;
            const int32_t now = int32_t(rd32(G_RACE_TIME));
            const float metres = now != last_time ? std::min(g_pc_car_speed.load(), 90.0f) / 60.0f : 0.0f;
            last_time = now;
            if (pc_track_snow_dirt()) {
                g_pc_car_snow = std::min(1.0f, g_pc_car_snow.load() + metres / 2500.0f);
            } else {
                if (!pc_track_asphalt(g_pc_car_x.load(), g_pc_car_z.load()))
                    g_pc_car_dust = std::min(1.0f, g_pc_car_dust.load() + metres / 2500.0f);
                float d = g_pc_car_dirt.load();
                d = g_pc_on_water.load() ? std::min(1.0f, d + 1.0f / 90.0f) : std::max(0.0f, d - 1.0f / 3600.0f);
                g_pc_car_dirt = d;
            }
        } else {
            g_pc_on_water = false;
            g_pc_car_dirt = 0.0f;
            g_pc_car_dust = 0.0f;
            g_pc_car_snow = 0.0f;
        }
        g_pc_racing = racing;
        // (testing: SR2_PILOT=gain steers a PC track's race along the points of its "light" file, about 25 m ahead)
        static const char* pilot = getenv("SR2_PILOT");
        if (pilot && racing && g_pc_track.load() >= 0) {
            const std::vector<float>& line = tracks()[g_pc_track.load()].light;
            const float x = g_pc_car_x.load(), z = g_pc_car_z.load();
            size_t near = 0, n = line.size() / 3;
            float best = 1e30f;
            for (size_t i = 0; i < n; i++) {
                const float d = (line[i * 3] - x) * (line[i * 3] - x) + (line[i * 3 + 1] - z) * (line[i * 3 + 1] - z);
                if (d < best) best = d, near = i;
            }
            size_t to = near;
            for (int k = 0; k < 40 && std::hypot(line[to * 3] - x, line[to * 3 + 1] - z) < 25.0f; k++) to = (to + 1) % n;
            static float px, pz, hx, hz;
            if (std::hypot(x - px, z - pz) > 0.02f) hx = x - px, hz = z - pz;
            px = x, pz = z;
            const float tx = line[to * 3] - x, tz = line[to * 3 + 1] - z;
            const float angle = std::atan2(hx * tz - hz * tx, hx * tx + hz * tz);
            g_inputs.steer = uint8_t(std::clamp(128.0f + float(atof(pilot)) * angle, 16.0f, 240.0f));
            static int tick;
            if (++tick % 300 == 0) printf("[pilot] point %zu of %zu, off %.0f, car %.0f %.0f\n", near, n, std::sqrt(best), x, z);
        }
    }
    if (rd32(SEQUENCE) != 1 || rd32(SELECT_STEP) == 3) {
        pc_track_select(-1);
        return;
    }
    replay_cameras();
    lay_marks();
    static int records_tick;
    if (++records_tick % 60 == 0) track_records_save(g_pc_track.load());
    stats_game_cheated();   // not DESERT: no records under its name
}
