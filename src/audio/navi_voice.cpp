#include "navi_voice.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <deque>
#include <map>
#include <mutex>
#include <string>
#include <vector>

namespace {

// The order of the voices (SEGA RALLY 2.exe, 0xcc7fc), without the m / f
const char* const WORDS[71] = {
    "030", "050", "070", "100", "150", "200", "300", "400", "500", "600", "700", "800", "900", "beaut", "bridge", "bump",
    "caution", "checkp", "concen", "congra", "crest", "doublet", "easyl", "easyr", "excell", "finish", "go", "great",
    "hairpinl", "hairpinr", "hazard", "hurry", "ice", "in_gra", "in_tar", "jump", "keep_l", "keep_r", "k_left", "k_right",
    "long", "maybe", "med_l", "med_r", "narrow", "no", "oh", "ohno", "one", "open", "outstan", "ov_bump", "ov_cres",
    "o_h_l", "o_h_r", "perfect", "slip", "sudden", "three", "th_kink", "tighten", "turn_ar", "two", "v_l", "v_v_l",
    "water", "wide", "wow", "w_done", "w_out", "ydgreat"};

struct Clip {
    std::vector<float> pcm;   // mono
    int rate = 22050;
};

std::mutex g_lock;
std::map<std::string, Clip> g_clips;   // by path: an empty one = not there
std::deque<const Clip*> g_queue;       // words still to say
const Clip* g_now = nullptr;
double g_pos = 0;                      // in the clip's samples
int g_gap = 0;                         // frames of silence before the next word
bool g_female = false;
float g_gain = 1.0f;

uint32_t le32(const uint8_t* p) { return p[0] | p[1] << 8 | p[2] << 16 | uint32_t(p[3]) << 24; }
uint16_t le16(const uint8_t* p) { return uint16_t(p[0] | p[1] << 8); }

// 16-bit PCM WAV, mono or stereo (the left channel)
bool decode(const std::vector<uint8_t>& b, Clip& c) {
    if (b.size() < 12 || memcmp(b.data(), "RIFF", 4) || memcmp(b.data() + 8, "WAVE", 4)) return false;
    int channels = 0, bits = 0, format = 0;
    for (size_t p = 12; p + 8 <= b.size();) {
        size_t size = le32(&b[p + 4]), body = p + 8;
        size = std::min(size, b.size() - body);
        if (!memcmp(&b[p], "fmt ", 4) && size >= 16) {
            format = le16(&b[body]), channels = le16(&b[body + 2]), c.rate = int(le32(&b[body + 4])), bits = le16(&b[body + 14]);
        } else if (!memcmp(&b[p], "data", 4)) {
            if (format != 1 || bits != 16 || channels < 1 || channels > 2 || c.rate < 8000 || c.rate > 192000) return false;
            const size_t n = size / (size_t(channels) * 2);
            c.pcm.resize(n);
            for (size_t i = 0; i < n; i++) c.pcm[i] = float(int16_t(le16(&b[body + i * size_t(channels) * 2]))) / 32768.0f;
            return n > 0;
        }
        p = body + size + (size & 1);
    }
    return false;
}

// (with g_lock held)
const Clip* clip(int word) {
    if (word < 0 || word >= 71) return nullptr;
    const std::string path = std::string("res/navi/") + (g_female ? "f/f" : "m/m") + WORDS[word] + ".wav";
    auto it = g_clips.find(path);
    if (it == g_clips.end()) {
        Clip c;
        std::vector<uint8_t> bytes;
        if (FILE* f = fopen(path.c_str(), "rb")) {
            uint8_t buf[4096];
            for (size_t n; (n = fread(buf, 1, sizeof buf, f)) > 0;) bytes.insert(bytes.end(), buf, buf + n);
            fclose(f);
        }
        if (!decode(bytes, c)) c.pcm.clear();
        it = g_clips.emplace(path, std::move(c)).first;
    }
    return it->second.pcm.empty() ? nullptr : &it->second;
}

}  // namespace

void navi_voice_say(const int* words, int count) {
    std::lock_guard<std::mutex> lock(g_lock);
    g_queue.clear();   // (a new phrase takes the place of what was still to come; the word being said ends)
    for (int i = 0; i < count; i++)
        if (const Clip* c = clip(words[i])) g_queue.push_back(c);
}

void navi_voice_stop() {
    std::lock_guard<std::mutex> lock(g_lock);
    g_queue.clear();
    g_now = nullptr;
}

void navi_voice_set(bool female, float gain) {
    std::lock_guard<std::mutex> lock(g_lock);
    g_female = female;
    g_gain = std::clamp(gain, 0.0f, 1.5f);
}

void navi_voice_mix(float* out, size_t frames, int channels, int rate) {
    if (channels < 2 || rate <= 0) return;
    std::unique_lock<std::mutex> lock(g_lock, std::try_to_lock);
    if (!lock.owns_lock()) return;   // (a phrase is being set: the next buffer)
    for (size_t i = 0; i < frames; i++) {
        if (!g_now) {
            if (g_gap > 0) { g_gap--; continue; }
            if (g_queue.empty()) return;
            g_now = g_queue.front();
            g_queue.pop_front();
            g_pos = 0;
        }
        const size_t n = g_now->pcm.size(), a = size_t(g_pos);
        if (a + 1 >= n) {
            g_now = nullptr;
            g_gap = rate / 12;   // a breath between the words
            continue;
        }
        const float t = float(g_pos - double(a));
        const float v = (g_now->pcm[a] + (g_now->pcm[a + 1] - g_now->pcm[a]) * t) * g_gain * 0.5f;
        float* o = out + i * size_t(channels);
        o[0] = std::clamp(o[0] + v, -1.0f, 1.0f);
        o[1] = std::clamp(o[1] + v, -1.0f, 1.0f);
        g_pos += double(g_now->rate) / double(rate);
    }
}
