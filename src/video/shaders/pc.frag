#version 450
layout(set = 0, binding = 0) uniform sampler2D tex;
// SKY: blended over what is behind, no depth; otherwise solid scenery with cut-outs and haze
layout(constant_id = 0) const uint SKY = 0u;
// extra.x: the water's clock (s); extra.y: this batch is water
layout(push_constant) uniform P { layout(offset = 128) vec4 haze; vec4 extra; } p;
layout(location = 0) in vec2 v_uv;
layout(location = 1) in vec4 v_color;
layout(location = 2) in vec4 clip_now;
layout(location = 3) in vec4 clip_before;
layout(location = 4) in vec3 v_pos;
layout(location = 0) out vec4 out_color;
layout(location = 1) out vec4 out_motion;
layout(location = 2) out vec4 out_glow;
// The PC pictures of the ground are stretched over 20-50 m each, and enlarging
// them adds nothing: a grain of our own, laid on the track in metres
// (a whole-number hash: fract(sin()) showed the lattice as fine lines)
float hash(ivec2 i) {
    uint h = uint(i.x) * 0x8da6b343u + uint(i.y) * 0xd8163841u;
    h = (h ^ (h >> 13)) * 0x5bd1e995u;
    return float((h ^ (h >> 15)) & 0xffffu) / 65535.0;
}
// gradientless noise, each size turned its own way so that no grid lines up
float value_noise(vec2 x) {
    ivec2 i = ivec2(floor(x));
    vec2 f = fract(x);
    f = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    return mix(mix(hash(i), hash(i + ivec2(1, 0)), f.x), mix(hash(i + ivec2(0, 1)), hash(i + ivec2(1, 1)), f.x), f.y);
}
// height of the grain, -0.5 to 0.5; the sizes too small for a pixel left out
float grain(vec2 m, float footprint) {
    const float size[4] = float[](0.55, 0.21, 0.085, 0.034);
    const float weight[4] = float[](0.30, 0.28, 0.25, 0.17);
    float h = 0.0;
    for (int i = 0; i < 4; i++)
        h += weight[i] * clamp(2.0 - 2.0 * footprint / size[i], 0.0, 1.0) * (value_noise(mat2(0.8, 0.6, -0.6, 0.8) * (i % 2 == 0 ? m : m.yx) / size[i] + float(i) * 17.3) - 0.5);
    return h;
}
// Water (the PC game's sea): the picture drifts two ways at once at two scales, so that the ripples cross and never repeat
// at a glance, and a slow swell of light runs over it
vec4 water() {
    float t = p.extra.x;
    vec3 a = texture(tex, v_uv + vec2(0.021, 0.012) * t, -0.5).rgb;
    vec3 b = texture(tex, v_uv * 1.37 + vec2(-0.015, 0.019) * t + 0.37, -0.5).rgb;
    vec3 w = mix(a, b, 0.5);
    float swell = sin(v_pos.x * 0.35 + t * 0.9) * sin(v_pos.z * 0.29 - t * 0.7);
    return vec4(w * (1.0 + 0.10 * swell), 1.0) * v_color;
}
void main() {
    vec4 c = p.extra.y > 0.5 ? water() : texture(tex, v_uv, -0.5) * v_color;
    if (SKY == 0u && c.a < 0.5) discard;
    vec2 ndc = clip_now.xy / clip_now.w;
    vec2 px_per_ndc = 1.0 / vec2(dFdx(ndc.x), dFdy(ndc.y));
    out_motion = vec4((clip_before.xy / clip_before.w - ndc) * px_per_ndc, 0.0, SKY != 0u ? c.a : 0.0);
    if (SKY != 0u) {
        out_color = c;
    } else {
        vec3 n = normalize(cross(dFdx(v_pos), dFdy(v_pos)));
        float flat_ground = p.extra.y > 0.5 ? 0.0 : smoothstep(0.6, 0.85, abs(n.y)) * (1.0 - smoothstep(25.0, 55.0, clip_now.w));
        if (flat_ground > 0.0) {
            float footprint = min(length(fwidth(v_pos.xz)) * 0.5, 1.0);
            float h = grain(v_pos.xz, footprint);
            float relief = h - grain(v_pos.xz + vec2(0.022, 0.014), footprint);   // lit from one side
            c.rgb *= 1.0 + flat_ground * (0.22 * h + 0.75 * relief - 0.025);
        }
        // the faces turn from one another: a soft light from above and one side (the baked light of the PC game only
        // says lit or in shadow, so walls and ceilings of a tunnel came out in one flat grey)
        if (p.extra.y < 0.5) {
            float lam = clamp(dot(n, normalize(vec3(0.45, 0.78, 0.40))), -1.0, 1.0);
            c.rgb *= 0.80 + 0.30 * lam + 0.10 * (1.0 - abs(n.y));
        }
        // a light haze towards the horizon's colour, from 80 m out
        float fog = 0.75 * (1.0 - exp(-max(clip_now.w - 80.0, 0.0) * p.haze.w));
        out_color = vec4(mix(c.rgb * 1.12, p.haze.rgb, fog), 1.0);
    }
    out_glow = vec4(0.0);
}
