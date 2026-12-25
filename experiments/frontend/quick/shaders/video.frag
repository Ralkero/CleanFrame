#version 440
layout(std140, binding = 0) uniform Values { vec4 place; vec4 size; vec4 yuv; vec4 k; vec4 marks; vec4 more; } u;
layout(binding = 1) uniform sampler2D y0;
layout(binding = 2) uniform sampler2D u0;
layout(binding = 3) uniform sampler2D v0;
layout(binding = 4) uniform sampler2D y1;
layout(binding = 5) uniform sampler2D u1;
layout(binding = 6) uniform sampler2D v1;
layout(binding = 7) uniform sampler2D masks;
layout(location = 0) in vec2 p;
layout(location = 0) out vec4 color;

vec3 rgb(float y, float cb, float cr) {
    float l = (y - u.yuv.x) / u.yuv.y, b0 = (cb - u.yuv.z) / u.yuv.w, r0 = (cr - u.yuv.z) / u.yuv.w;
    float r = l + 2.0 * (1.0 - u.k.x) * r0, b = l + 2.0 * (1.0 - u.k.y) * b0;
    return vec3(r, (l - u.k.x * r - u.k.y * b) / (1.0 - u.k.x - u.k.y), b);
}
vec2 video(vec2 q) { return u.place.xy + q * u.place.z; }
vec3 picture(vec2 at, bool clean) {
    if (u.place.z <= 0.3334) at = floor(at) + 0.5;
    vec2 uv = at / u.size.xy;
    if (clean) return rgb(textureLod(y1, uv, 0.0).r, textureLod(u1, uv, 0.0).r, textureLod(v1, uv, 0.0).r);
    return rgb(textureLod(y0, uv, 0.0).r, textureLod(u0, uv, 0.0).r, textureLod(v0, uv, 0.0).r);
}
vec3 averaged(bool clean, int n) {
    vec3 sum = vec3(0.0);
    for (int i = 0; i < n * n; i++)
        sum += picture(video(p + (vec2(float(i % n), float(i / n)) + 0.5) / float(n) - 0.5), clean);
    return clamp(sum / float(n * n), 0.0, 1.0);
}
vec4 mark(vec2 at) {
    ivec2 q = ivec2(floor(at));
    if (any(lessThan(q, ivec2(0))) || any(greaterThanEqual(q, ivec2(u.size.xy)))) return vec4(0.0);
    vec4 m = texelFetch(masks, q, 0);  // paint, core, alpha, other areas
    if (m.r > 0.5 && u.marks.y > 0.5) return vec4(vec3(1.0, 0.322, 0.408) * (m.g > 0.5 ? 1.0 : 0.45), 1.0);
    if (m.g > 0.5 && m.r <= 0.5 && u.marks.z > 0.5) return vec4(1.0, 0.604, 0.239, 1.0);
    if (m.g <= 0.5 && m.b > 0.0 && u.marks.w > 0.5) { float s = 0.35 + 0.65 * m.b; return vec4(vec3(1.0, 0.878, 0.29) * s, s); }
    if (m.a > 0.5) return vec4(0.718, 0.549, 1.0, 1.0);
    return vec4(0.0);
}
void main() {
    vec2 at = video(p);
    if (any(lessThan(at, vec2(0.0))) || any(greaterThanEqual(at, u.size.xy))) { color = vec4(0.039, 0.047, 0.063, 1.0); return; }
    int n = clamp(int(ceil(u.place.z)), 1, 4);
    int mode = int(u.k.z);
    bool clean = mode == 1 || (mode == 2 && p.x >= u.k.w);
    vec3 c = mode == 3 ? vec3(0.03) + clamp(abs(averaged(true, n) - averaged(false, n)) * u.more.y, 0.0, 1.0) : averaged(clean, n);
    if (u.more.z > 1.5) c = vec3(texelFetch(masks, clamp(ivec2(floor(at)), ivec2(0), ivec2(u.size.xy) - 1), 0).b);
    else if (u.marks.x > 0.0) {
        vec4 sum = vec4(0.0);
        for (int i = 0; i < n * n; i++) sum += mark(video(p + (vec2(float(i % n), float(i / n)) + 0.5) / float(n) - 0.5));
        sum /= float(n * n);
        c = c * (1.0 - sum.a * u.marks.x) + sum.rgb * u.marks.x;
    }
    color = vec4(c, 1.0);
}
