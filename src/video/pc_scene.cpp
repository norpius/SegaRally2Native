// The scenery of a track imported from Sega Rally 2 PC (pc_track.h; made by
// sr2pc_stage/esporta.py), drawn with the game's camera in place of DESERT's
// (R3DSceneBuilder hides that one).
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "pc_track.h"
#include "r3d_renderer.h"

#include "pc.frag.h"
#include "pc.vert.h"

void R3DRenderer::pc_free() {
    if (pc_images_.empty() && !pc_vertices_.buffer && !pc_pool_) return;
    vkDeviceWaitIdle(dev_);   // frames in flight may still read them
    for (Image& img : pc_images_) destroy_image(img);
    pc_images_.clear();
    pc_sets_.clear();
    pc_batches_.clear();
    destroy_buffer(pc_vertices_);
    destroy_buffer(pc_marks_);
    destroy_buffer(pc_heli_buf_);
    for (auto& v : pc_heli_) v.clear();
    pc_heli_path_.clear();
    pc_heli_start_ = -1.0;
    pc_heli_armed_ = true;
    pc_mark_set_ = VK_NULL_HANDLE;
    pc_marks_seen_ = pc_marks_count_ = 0;
    if (pc_pool_) vkDestroyDescriptorPool(dev_, pc_pool_, nullptr);
    pc_pool_ = VK_NULL_HANDLE;
    pc_loaded_ = -1;
}

// Between frames: the raced track's scenery in place of the one loaded (the
// last one stays for the next race)
void R3DRenderer::pc_prepare() {
    const int track = g_pc_track.load();
    if (track < 0 || track == pc_tried_) return;
    pc_free();
    pc_tried_ = track;
    if (pc_load((pc_track_dir(track) + "/scene.bin").c_str())) {
        pc_loaded_ = track;
        pc_load_actors(pc_track_dir(track) + "/actors.bin");
    }
}

void R3DRenderer::pc_load_actors(const std::string& path) {
    FILE* f = fopen(path.c_str(), "rb");
    if (!f) return;
    uint32_t magic = 0, tex = 0, n[3] = {}, frames = 0, meet = 0;
    float hub[3] = {}, tail[3] = {}, fps = 60.0f;
    bool ok = fread(&magic, 4, 1, f) == 1 && magic == 0x32414350u && fread(&tex, 4, 1, f) == 1 && fread(n, 4, 3, f) == 3 &&
              fread(hub, 4, 3, f) == 3 && fread(tail, 4, 3, f) == 3 && fread(&frames, 4, 1, f) == 1 && fread(&fps, 4, 1, f) == 1 && fread(&meet, 4, 1, f) == 1 &&
              tex < pc_sets_.size() && frames > 1 && frames < 100000 && n[0] < 100000 && n[1] < 10000 && n[2] < 10000;
    for (int i = 0; ok && i < 3; i++) {
        pc_heli_[i].resize(n[i]);
        ok = fread(pc_heli_[i].data(), sizeof(PcActorVertex), n[i], f) == n[i];
    }
    if (ok) {
        pc_heli_path_.resize(size_t(frames) * 12);   // per frame: x y z and the 3x3 rotation (model -> track, rows)
        ok = fread(pc_heli_path_.data(), 4, pc_heli_path_.size(), f) == pc_heli_path_.size();
    }
    fclose(f);
    const size_t total = size_t(n[0]) + n[1] + n[2];
    if (ok) ok = create_buffer(pc_heli_buf_, 2 * total * sizeof(PcActorVertex), VK_BUFFER_USAGE_VERTEX_BUFFER_BIT);
    if (!ok) {
        for (auto& v : pc_heli_) v.clear();
        pc_heli_path_.clear();
        return;
    }
    memcpy(pc_heli_hub_, hub, sizeof(hub));
    memcpy(pc_heli_tailpos_, tail, sizeof(tail));
    pc_heli_tex_ = tex;
    pc_heli_fps_ = fps;
    pc_heli_meet_ = meet < frames ? meet : 0;
    printf("[track] helicopter: %u frames\n", frames);
}

bool R3DRenderer::pc_load(const char* path) {
    FILE* f = fopen(path, "rb");
    if (!f) return false;
    auto u32 = [&] {
        uint32_t v = 0;
        if (fread(&v, 4, 1, f) != 1) v = 0;
        return v;
    };
    if (u32() != 0x32534350u) {   // "PCS2"
        fclose(f);
        return false;
    }
    if (fread(pc_haze_, 4, 3, f) != 3) pc_haze_[0] = 0;
    pc_haze_[3] = 0.0022f;
    const uint32_t textures = u32();
    if (!textures || textures > 512) {
        fclose(f);
        return false;
    }

    if (!pc_sampler_) {
        VkSamplerCreateInfo si{VK_STRUCTURE_TYPE_SAMPLER_CREATE_INFO};
        si.magFilter = si.minFilter = VK_FILTER_LINEAR;
        si.mipmapMode = VK_SAMPLER_MIPMAP_MODE_LINEAR;
        si.addressModeU = si.addressModeV = si.addressModeW = VK_SAMPLER_ADDRESS_MODE_REPEAT;
        si.anisotropyEnable = VK_TRUE;   // the road far ahead: no steps between polygons
        si.maxAnisotropy = 16.0f;
        si.maxLod = VK_LOD_CLAMP_NONE;
        vkCreateSampler(dev_, &si, nullptr, &pc_sampler_);
        VkDescriptorSetLayoutBinding b{0, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, 1, VK_SHADER_STAGE_FRAGMENT_BIT, nullptr};
        VkDescriptorSetLayoutCreateInfo li{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO};
        li.bindingCount = 1;
        li.pBindings = &b;
        vkCreateDescriptorSetLayout(dev_, &li, nullptr, &pc_set_layout_);
    }
    VkDescriptorPoolSize size{VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, textures + 1};
    VkDescriptorPoolCreateInfo pi{VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO};
    pi.maxSets = textures + 1;
    pi.poolSizeCount = 1;
    pi.pPoolSizes = &size;
    vkCreateDescriptorPool(dev_, &pi, nullptr, &pc_pool_);

    std::vector<uint8_t> rgba;
    for (uint32_t i = 0; i < textures; i++) {
        const uint32_t w = u32(), h = u32();
        SlotUpload up;
        if (!w || !h || w > 4096 || h > 4096 || (rgba.resize(size_t(w) * h * 4), fread(rgba.data(), 1, rgba.size(), f)) != rgba.size() ||
            !begin_slot(int(w), int(h), rgba, up)) {
            fclose(f);
            return false;
        }
        VkDescriptorSetAllocateInfo ai{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO};
        ai.descriptorPool = pc_pool_;
        ai.descriptorSetCount = 1;
        ai.pSetLayouts = &pc_set_layout_;
        VkDescriptorSet set = VK_NULL_HANDLE;
        vkAllocateDescriptorSets(dev_, &ai, &set);
        vk_->run_once([&](VkCommandBuffer cmd) { record_slot(cmd, up); });
        finish_slot(set, 0, pc_sampler_, 0, up, false, true);
        pc_images_.push_back(replacements_.back());   // ours, to free with the track
        replacements_.pop_back();
        pc_sets_.push_back(set);
    }
    {   // the tyre marks' picture: white, soft at its two edges
        std::vector<uint8_t> mark(32 * 4 * 4, 255);
        for (int i = 0; i < 32 * 4; i++) {
            const float u = ((i % 32) + 0.5f) / 32.0f, edge = std::min(u, 1.0f - u);
            mark[i * 4 + 3] = uint8_t(255.0f * std::min(1.0f, edge * 5.0f) * ((i % 32) % 5 == 2 ? 0.75f : 1.0f));
        }
        SlotUpload up;
        if (begin_slot(32, 4, mark, up)) {
            VkDescriptorSetAllocateInfo ai{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO};
            ai.descriptorPool = pc_pool_;
            ai.descriptorSetCount = 1;
            ai.pSetLayouts = &pc_set_layout_;
            vkAllocateDescriptorSets(dev_, &ai, &pc_mark_set_);
            vk_->run_once([&](VkCommandBuffer cmd) { record_slot(cmd, up); });
            finish_slot(pc_mark_set_, 0, pc_sampler_, 0, up, false, true);
            pc_images_.push_back(replacements_.back());
            replacements_.pop_back();
            create_buffer(pc_marks_, PC_MARK_VERTICES * sizeof(PcMarkVertex), VK_BUFFER_USAGE_VERTEX_BUFFER_BIT);
        }
    }
    const uint32_t batches = u32();
    for (uint32_t i = 0; i < batches && i < 4096; i++) {
        PcBatch batch;
        batch.texture = u32();
        batch.first = u32();
        batch.count = u32();
        batch.sky = u32();
        if (batch.texture < pc_sets_.size()) pc_batches_.push_back(batch);
    }
    const uint32_t vertices = u32();
    const size_t bytes = size_t(vertices) * 24;
    if (!vertices || vertices > 20000000 || !create_buffer(pc_vertices_, bytes, VK_BUFFER_USAGE_VERTEX_BUFFER_BIT) ||
        fread(pc_vertices_.mapped, 1, bytes, f) != bytes) {
        fclose(f);
        return false;
    }
    fclose(f);
    printf("[track] %u triangles, %u textures from %s\n", vertices / 3, textures, path);
    if (pc_pipeline_) return pc_sky_ != VK_NULL_HANDLE;

    VkPushConstantRange range{VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0, 160};
    VkPipelineLayoutCreateInfo pl{VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
    pl.setLayoutCount = 1;
    pl.pSetLayouts = &pc_set_layout_;
    pl.pushConstantRangeCount = 1;
    pl.pPushConstantRanges = &range;
    vkCreatePipelineLayout(dev_, &pl, nullptr, &pc_layout_);
    auto module = [&](const uint32_t* code, size_t n) {
        VkShaderModuleCreateInfo mi{VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO};
        mi.codeSize = n;
        mi.pCode = code;
        VkShaderModule m = VK_NULL_HANDLE;
        vkCreateShaderModule(dev_, &mi, nullptr, &m);
        return m;
    };
    VkShaderModule vs = module(spv_pc_vert, sizeof(spv_pc_vert)), fs = module(spv_pc_frag, sizeof(spv_pc_frag));
    pc_pipeline_ = make_pipeline({.vs = vs, .fs = fs, .layout = pc_layout_, .color = VK_FORMAT_R16G16B16A16_SFLOAT,
                                  .depth = true, .depth_write = true, .vertex_input = true, .samples = samples_,
                                  .motion = dlaa_.ready(), .glow = true, .stencil = true, .pc_vertex = true});
    pc_sky_ = make_pipeline({.vs = vs, .fs = fs, .layout = pc_layout_, .color = VK_FORMAT_R16G16B16A16_SFLOAT,
                             .depth = true, .blend = true, .vertex_input = true, .samples = samples_,
                             .motion = dlaa_.ready(), .glow = true, .stencil = true, .pc_vertex = true, .constant0 = 1});   // SKY
    vkDestroyShaderModule(dev_, vs, nullptr);
    vkDestroyShaderModule(dev_, fs, nullptr);
    return pc_pipeline_ != VK_NULL_HANDLE && pc_sky_ != VK_NULL_HANDLE;
}

// proj: the viewport's lens at this image and at the previous one; view: the
// game camera (track to view space) then and now, blended as the models are
void R3DRenderer::pc_draw(VkCommandBuffer cmd, const R3DViewport& v, const float* proj, const float* proj_before,
                          float t, float before) {
    if (!pc_pipeline_ || !pc_sky_ || pc_loaded_ != g_pc_track.load()) return;
    // (the sky keeps the camera's turning only: it is centred on it)
    auto mvp = [&](const float* p, float at, bool sky, float* out) {
        float view[16];
        for (int i = 0; i < 16; i++) view[i] = v.pc_prev[i] + (v.pc_view[i] - v.pc_prev[i]) * at;
        if (sky) view[12] = view[13] = view[14] = 0.0f;
        for (int c = 0; c < 4; c++)
            for (int r = 0; r < 4; r++)
                out[c * 4 + r] = p[r] * view[c * 4] + p[4 + r] * view[c * 4 + 1] + p[8 + r] * view[c * 4 + 2] +
                                 p[12 + r] * view[c * 4 + 3];
    };
    const VkShaderStageFlags stages = VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT;
    VkDeviceSize zero = 0;
    vkCmdBindVertexBuffers(cmd, 0, 1, &pc_vertices_.buffer, &zero);
    uint32_t bound = ~0u;
    const float water_time = float(std::fmod(std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(), 3600.0));
    for (const PcBatch& batch : pc_batches_) {   // the sky's first, in the file's order
        if (batch.sky != bound) {
            bound = batch.sky;
            float push[40] = {};
            mvp(proj, t, bound == 1, push);
            mvp(proj_before, before, bound == 1, push + 16);
            memcpy(push + 32, pc_haze_, sizeof(pc_haze_));
            push[36] = water_time;                // the water's clock, seconds
            push[37] = bound == 2 ? 1.0f : 0.0f;  // this batch is water
            vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, bound == 1 ? pc_sky_ : pc_pipeline_);
            vkCmdPushConstants(cmd, pc_layout_, stages, 0, sizeof(push), push);
        }
        vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, pc_layout_, 0, 1, &pc_sets_[batch.texture], 0, nullptr);
        vkCmdDraw(cmd, batch.count, 1, batch.first, 0);
    }
    if (!pc_heli_path_.empty() && pc_heli_buf_.buffer) {   // the helicopter's flight
        const double now = std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
        const size_t frames = pc_heli_path_.size() / 12;
        const float* p0 = pc_heli_path_.data();
        static float test_off[3] = {};
        static const float heli_speed = getenv("SR2_HELI_SPEED") ? float(atof(getenv("SR2_HELI_SPEED"))) : 1.0f;   // test knob: the flight's speed
        static const float near_override = getenv("SR2_HELI_NEAR") ? float(atof(getenv("SR2_HELI_NEAR"))) : 0.0f;   // test knob: start the flight this near (m) the meeting point
        static const double first_seen = now;
        static const double test_delay = getenv("SR2_HELI_DELAY") ? atof(getenv("SR2_HELI_DELAY")) : 0.0;   // test knob: seconds before the first flight may start
        // the flight is timed on the player's car: it starts when the car is as far from the point where the flight
        // passes nearest the road as the car travels in the time the helicopter takes to get there plus 2.5 s: the helicopter
        // gets there first and flies on ahead of the car, in view
        const bool racing = g_pc_racing.load();
        const float* pm = p0 + size_t(pc_heli_meet_) * 12;
        const float mx = g_pc_car_x.load() - pm[0], my = g_pc_car_y.load() - pm[1], mz = g_pc_car_z.load() - pm[2];
        const float meet_dist = std::sqrt(mx * mx + my * my + mz * mz);
        const float lead = near_override > 0 ? near_override : std::max(g_pc_car_speed.load(), 20.0f) * (float(pc_heli_meet_) / (pc_heli_fps_ * heli_speed) + 2.5f);
        { static int n = 0; if (getenv("SR2_HELI_DBG") && (n++ % 120) == 0) printf("[heli] racing %d car %.0f %.0f %.0f speed %.0f meet-dist %.0f lead %.0f\n", racing, g_pc_car_x.load(), g_pc_car_y.load(), g_pc_car_z.load(), g_pc_car_speed.load(), meet_dist, lead); }
        if (!racing) pc_heli_armed_ = true;
        if (pc_heli_start_ < 0 && pc_heli_armed_ && racing && meet_dist < lead && now - first_seen >= test_delay) {
            pc_heli_start_ = g_pc_race_seconds.load();
            pc_heli_armed_ = false;
            if (getenv("SR2_HELI_DBG")) printf("[heli] START (car %.0f m from the meeting point)\n", meet_dist);
            if (getenv("SR2_HELI_TEST")) {   // test: the flight starts just ahead of the camera
                const float* V = v.pc_view;
                for (int i = 0; i < 3; i++)
                    test_off[i] = -(V[i * 4] * V[12] + V[i * 4 + 1] * V[13] + V[i * 4 + 2] * V[14]) - p0[i] + (i == 1 ? 3.0f : i == 2 ? 30.0f : 0.0f);
            }
        }
        if (meet_dist > lead + 700.0f) pc_heli_armed_ = true;
        if (pc_heli_start_ >= 0 && !racing && !getenv("SR2_HELI_TEST")) pc_heli_start_ = -1.0;
        const double f = pc_heli_start_ < 0 ? -1.0 : (g_pc_race_seconds.load() - pc_heli_start_) * pc_heli_fps_ * heli_speed;
        if (pc_heli_start_ >= 0 && (f < 0.0 || f >= double(frames - 1))) pc_heli_start_ = -1.0;
        if (pc_heli_start_ >= 0) {
            const size_t i = size_t(f);
            const float k = float(f - double(i));
            float s[12];
            for (int j = 0; j < 12; j++) s[j] = pc_heli_path_[i * 12 + j] + (pc_heli_path_[(i + 1) * 12 + j] - pc_heli_path_[i * 12 + j]) * k;
            {   // (the blend of two rotations is not one: put its axes back at right angles)
                float* m = s + 3;
                auto norm = [](float* v) { const float l = std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]); for (int c = 0; c < 3; c++) v[c] /= l > 1e-6f ? l : 1.0f; };
                float c0[3] = {m[0], m[3], m[6]}, c1[3] = {m[1], m[4], m[7]}, c2[3];
                norm(c1);
                const float d = c0[0] * c1[0] + c0[1] * c1[1] + c0[2] * c1[2];
                for (int c = 0; c < 3; c++) c0[c] -= d * c1[c];
                norm(c0);
                c2[0] = c0[1] * c1[2] - c0[2] * c1[1]; c2[1] = c0[2] * c1[0] - c0[0] * c1[2]; c2[2] = c0[0] * c1[1] - c0[1] * c1[0];
                const float sgn = (m[2] * c2[0] + m[5] * c2[1] + m[8] * c2[2]) < 0 ? -1.0f : 1.0f;
                for (int c = 0; c < 3; c++) { m[c * 3] = c0[c]; m[c * 3 + 1] = c1[c]; m[c * 3 + 2] = c2[c] * sgn; }
            }
            for (int j = 0; j < 3; j++) s[j] += test_off[j];
            if (getenv("SR2_HELI_DBG")) { static int c = 0; if ((c++ % 30) == 0) printf("[heli] flight t=%.2f frame %.0f pos %.0f %.0f %.0f car %.0f %.0f %.0f\n", g_pc_race_seconds.load(), f, s[0], s[1], s[2], g_pc_car_x.load(), g_pc_car_y.load(), g_pc_car_z.load()); }
            const float* M = s + 3;
            auto place = [&](const float* q, float* o) {   // model -> track: the rotation of the flight's file, then the position
                o[0] = M[0] * q[0] + M[1] * q[1] + M[2] * q[2] + s[0];
                o[1] = M[3] * q[0] + M[4] * q[1] + M[5] * q[2] + s[1];
                o[2] = M[6] * q[0] + M[7] * q[1] + M[8] * q[2] + s[2];
            };
            const float spin = float(now * 38.0), tail_spin = float(now * 70.0);
            const size_t total = pc_heli_[0].size() + pc_heli_[1].size() + pc_heli_[2].size();
            PcActorVertex* out = reinterpret_cast<PcActorVertex*>(pc_heli_buf_.mapped) + (pc_heli_flip_ ^= 1) * total;
            size_t n = 0;
            for (int part = 0; part < 3; part++)
                for (const PcActorVertex& vtx : pc_heli_[part]) {
                    float q[3] = {vtx.pos[0], vtx.pos[1], vtx.pos[2]};
                    if (part == 1) {   // main rotor: about the mast
                        const float c = std::cos(spin), sn = std::sin(spin);
                        q[0] = vtx.pos[0] * c + vtx.pos[2] * sn + pc_heli_hub_[0];
                        q[2] = -vtx.pos[0] * sn + vtx.pos[2] * c + pc_heli_hub_[2];
                        q[1] = vtx.pos[1] + pc_heli_hub_[1];
                    } else if (part == 2) {   // tail rotor: about the sideways axis
                        const float c = std::cos(tail_spin), sn = std::sin(tail_spin);
                        q[1] = vtx.pos[1] * c - vtx.pos[2] * sn + pc_heli_tailpos_[1];
                        q[2] = vtx.pos[1] * sn + vtx.pos[2] * c + pc_heli_tailpos_[2];
                        q[0] = vtx.pos[0] + pc_heli_tailpos_[0];
                    }
                    out[n] = vtx;
                    place(q, out[n].pos);
                    n++;
                }
            float push[40] = {};
            mvp(proj, t, false, push);
            mvp(proj_before, before, false, push + 16);
            memcpy(push + 32, pc_haze_, sizeof(pc_haze_));
            vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, pc_pipeline_);
            vkCmdPushConstants(cmd, pc_layout_, stages, 0, sizeof(push), push);
            vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, pc_layout_, 0, 1, &pc_sets_[pc_heli_tex_], 0, nullptr);
            VkDeviceSize off = VkDeviceSize(pc_heli_flip_) * total * sizeof(PcActorVertex);
            vkCmdBindVertexBuffers(cmd, 0, 1, &pc_heli_buf_.buffer, &off);
            vkCmdDraw(cmd, uint32_t(n), 1, 0, 0);
            vkCmdBindVertexBuffers(cmd, 0, 1, &pc_vertices_.buffer, &zero);
        }
    }
    if (!pc_marks_.buffer || !pc_mark_set_) return;
    {
        std::lock_guard<std::mutex> hold(g_pc_marks.lock);
        if (g_pc_marks.generation != pc_marks_seen_) {
            pc_marks_seen_ = g_pc_marks.generation;
            pc_marks_count_ = uint32_t(g_pc_marks.vertices.size());
            memcpy(pc_marks_.mapped, g_pc_marks.vertices.data(), pc_marks_count_ * sizeof(PcMarkVertex));
        }
    }
    if (!pc_marks_count_) return;
    float push[40] = {};
    mvp(proj, t, false, push);
    mvp(proj_before, before, false, push + 16);
    memcpy(push + 32, pc_haze_, sizeof(pc_haze_));
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, pc_sky_);   // blended, depth tested, not written
    vkCmdPushConstants(cmd, pc_layout_, stages, 0, sizeof(push), push);
    vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, pc_layout_, 0, 1, &pc_mark_set_, 0, nullptr);
    vkCmdBindVertexBuffers(cmd, 0, 1, &pc_marks_.buffer, &zero);
    vkCmdDraw(cmd, pc_marks_count_, 1, 0, 0);
}
