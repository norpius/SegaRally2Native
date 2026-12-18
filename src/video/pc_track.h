// Tracks imported from Sega Rally 2 PC: one folder each in tracks/ (road.bin
// from sr2pc_stage/strada.py, scene.bin from esporta.py, card.png), made by
// sr2pc_stage/nuova_pista.py (and a "stage" file: its code in the PC game, 1_2). They are
// chosen in PLAY > 10 YEAR CHAMPIONSHIP (frontend.cpp), in the folders' order, not in SELECT
// COURSE, which stays the arcade's. A track races as DESERT, its collision data written over DESERT's
// in memory while chosen, and its scenery drawn in place of DESERT's.
#pragma once
#include <atomic>
#include <cstdint>
#include <mutex>
#include <string>
#include <vector>

constexpr int PC_TRACKS_MAX = 64;

// the track being raced, -1 none (set by the runtime, read by the renderer)
inline std::atomic<int> g_pc_track{-1};
// the player's car while a PC track is raced (written by pc_track_frame): track position, speed (m/s), and whether the
// race is running (not the countdown, not the replay); the helicopter's flight is timed on it
inline std::atomic<float> g_pc_car_x{0}, g_pc_car_y{0}, g_pc_car_z{0}, g_pc_car_speed{0};
inline std::atomic<bool> g_pc_racing{false};
inline std::atomic<bool> g_pc_on_water{false};     // the player's car is over water (a puddle: the track's "water" file); the dust fans turn blue
// how dirty the player's imported car is, 0..1 each (the PC cars' body_dirt0/1/2 pictures, laid over the body):
inline std::atomic<float> g_pc_car_dust{0};        // dust: rises off the tarmac, full after about a lap (2.5 km)
inline std::atomic<float> g_pc_car_dirt{0};        // mud: rises in a puddle, wears off over a minute
inline std::atomic<float> g_pc_car_snow{0};        // snow: on a snow track, instead of the two above
inline std::atomic<float> g_pc_car_brake{0};   // how hard the player brakes, 0..1 (the imported car's tail lights glow with it)
inline std::atomic<float> g_pc_car_flame_a{0}, g_pc_car_flame_b{0};   // the imported car's exhaust flames, 0..1 each (braking pops), by its exhaust.txt's nodes
inline std::atomic<double> g_pc_race_seconds{0};   // the race's clock (game time: the helicopter's flight follows it)

// The imported cars (cars/<NAME>/car.bin, from sr2pc_stage/auto): the menu lists them after the arcade's eight and the race draws the one
// chosen in place of the Impreza (which stays the Impreza when none is). 1-based; 0 is the arcade's own car
inline std::atomic<int> g_pc_car_choice{0};
int pc_car_count();
std::string pc_car_dir(int n);            // "cars/<NAME>"
std::wstring pc_car_name(int n);          // the menu's name (cars/<NAME>/name.txt, else the folder's)

int pc_track_count();                  // folders with road.bin and scene.bin
std::string pc_track_dir(int track);   // "tracks/<name>"
uint32_t pc_track_best(int track);   // its best time, ticks of 1/6000 s (0: none yet)
std::string pc_track_name(int track);  // its name as shown: the folder's, in capitals, "SEA CLIFF"
std::string pc_track_stage(int track); // its code in the PC game ("1_2": group 1, stage 2), "" if the folder has none
float pc_track_plume();                // the player's snow plume's size (speed and bend)
bool pc_track_snowy();                 // the raced one is a snow track (its folder has a "snow" file)
bool pc_track_snow_dirt();             // the car gets snowed on there (a "snow" or "snowdirt" file)
// the raced track is tarmac there (x, z on the track; its "asphalt" file: a point of the racing line each)
bool pc_track_asphalt(float x, float z);
// the track's baked light on the road there, 0.4 (a tunnel) .. 1 (the sun): its "light" file
float pc_track_light(float x, float z);
// the raced track has water (a puddle, ground code 4) within about 3 m of x, z: its "water" file (x, z a cell's middle)
bool pc_track_water(float x, float z);
// The tyre marks the port lays on a PC track's tarmac (braking, sliding, wheelspin): quads of
// pc.vert's vertices in track coordinates, a ring; written by pc_track_frame, drawn by pc_draw
struct PcMarkVertex {
    float pos[3], uv[2];
    uint32_t color;   // RGBA8, R in the low byte
};
constexpr size_t PC_MARK_VERTICES = 6 * 6000;
struct PcMarks {
    std::mutex lock;
    std::vector<PcMarkVertex> vertices;
    size_t next = 0;           // where the next quad goes once the ring is full
    uint32_t generation = 0;   // changes with the vertices
};
inline PcMarks g_pc_marks;

// the track's checkpoint (tracks/<name>/gates, sr2pc_stage/traguardi.py): the track points (0..255) where its checkpoint arches stand
std::vector<float> pc_track_checkpoints(int track);
uint32_t pc_track_id();                // hash of the raced folder's name, 0 none (the 2D "when" lines)
void pc_track_select(int track);       // write its road into the ROM in memory (-1: put DESERT's back)
void pc_navi_voice(int mode);          // who reads the notes on a PC track: 0 the arcade's voice, 1 the 10 Year's (tracks/<name>/nav)
bool pc_track_replay();                // a PC track is on and the game is in its replay (phase 3)
void pc_replay_speed_step(int dir);    // the end-of-race replay's speed: slower (-1) or faster (+1)
float pc_replay_speed();
float pc_replay_zoom();                 // the lens of the replay's PC camera, as a factor on the game's (1 outside the replay)
unsigned pc_replay_speed_stamp();       // changes with each step (to show the speed)
void pc_track_frame();                 // back to DESERT once the race is left
