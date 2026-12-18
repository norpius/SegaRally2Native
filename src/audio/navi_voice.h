// The PC version's navigator on the PC tracks (tracks/<name>/nav): a phrase is a list of words (0-70, the order of
// the 71 voices of SEGA RALLY 2.exe), each a WAV in res/navi/m (male) or res/navi/f, played one after the other over
// the game's own audio (AudioOut's extra, app.cpp). The arcade courses keep the arcade's own voices untouched.
// Words are read from disk the first time they are said, on the caller's thread.
#pragma once
#include <cstddef>

void navi_voice_say(const int* words, int count);   // a phrase; one still being said is cut after its word
void navi_voice_stop();                             // silence at once (menu, pause, race left)
void navi_voice_set(bool female, float gain);       // gain 0..1.5, 1 = as recorded
// Audio thread: adds the voice to `frames` frames of `channels` floats at `rate` Hz (the front pair)
void navi_voice_mix(float* out, size_t frames, int channels, int rate);
