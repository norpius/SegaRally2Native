#version 450
// SR2_PC_SCENE (test): a PC stage's scenery and sky, in track coordinates
layout(push_constant) uniform P { mat4 now; mat4 before; } p;
layout(location = 0) in vec3 pos;
layout(location = 1) in vec2 uv;
layout(location = 2) in vec4 color;
layout(location = 0) out vec2 v_uv;
layout(location = 1) out vec4 v_color;
layout(location = 2) out vec4 clip_now;
layout(location = 3) out vec4 clip_before;
layout(location = 4) out vec3 v_pos;   // on the track, metres
void main() {
    gl_Position = p.now * vec4(pos, 1.0);
    v_uv = uv;
    v_pos = pos;
    v_color = color;
    clip_now = gl_Position;
    clip_before = p.before * vec4(pos, 1.0);
}
