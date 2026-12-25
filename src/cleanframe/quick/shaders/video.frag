#version 440
layout(std140, binding = 0) uniform Values {
    vec4 place; vec4 size; vec4 shape; vec4 across; vec4 down; vec4 yuv; vec4 k; vec4 lens; vec4 look;
    vec4 colors[5]; vec4 parts[16];
} u;
layout(binding = 1) uniform sampler2D y0;  // The picture with its repairs.
layout(binding = 2) uniform sampler2D u0;
layout(binding = 3) uniform sampler2D v0;
layout(binding = 4) uniform sampler2D y1;  // The original, only inside the repaired parts.
layout(binding = 5) uniform sampler2D u1;
layout(binding = 6) uniform sampler2D v1;
layout(binding = 7) uniform sampler2D masks;
layout(location = 0) in vec2 p;
layout(location = 0) out vec4 color;

const vec3 AROUND = vec3(0.039, 0.047, 0.063);
const int ORIGINAL = 0, CLEANED = 1, BESIDE = 2, ABOVE = 3, SIDES = 4, DIFFERENCE = 5;

vec3 rgb(vec3 s) {
    float l = (s.x - u.yuv.x) / u.yuv.y, b0 = (s.y - u.yuv.z) / u.yuv.w, r0 = (s.z - u.yuv.z) / u.yuv.w;
    float r = l + 2.0 * (1.0 - u.k.x) * r0, b = l + 2.0 * (1.0 - u.k.y) * b0;
    // Colours that no screen can show must not count as a difference.
    return clamp(vec3(r, (l - u.k.x * r - u.k.y * b) / (1.0 - u.k.x - u.k.y), b), 0.0, 1.0);
}
vec2 video(vec2 shown) { return vec2(dot(u.across.xyz, vec3(shown, 1.0)), dot(u.down.xyz, vec3(shown, 1.0))); }
bool outside(vec2 at) { return any(lessThan(at, vec2(0.0))) || any(greaterThanEqual(at, u.size.xy)); }
bool repaired(vec2 at) {
    for (int i = 0; i < int(u.look.w); i++)
        if (all(greaterThanEqual(at, u.parts[i].xy)) && all(lessThan(at, u.parts[i].zw))) return true;
    return false;
}
vec3 picture(vec2 at, bool clean, bool sharp) {
    if (sharp) at = floor(at) + 0.5;
    vec2 uv = at / u.size.xy;
    if (!clean && repaired(at)) return rgb(vec3(textureLod(y1, uv, 0.0).r, textureLod(u1, uv, 0.0).r, textureLod(v1, uv, 0.0).r));
    return rgb(vec3(textureLod(y0, uv, 0.0).r, textureLod(u0, uv, 0.0).r, textureLod(v0, uv, 0.0).r));
}
vec4 tint(int n, float strength) { float a = u.colors[n].a * strength; return vec4(u.colors[n].rgb * a, a); }
vec4 mark(vec2 at) {
    if (outside(at)) return vec4(0.0);
    vec4 m = texelFetch(masks, ivec2(floor(at)), 0);  // painted, fully replaced, how strongly, protected or other
    int view = int(u.k.w);
    bool kept = m.a > 0.75, other = m.a > 0.25 && !kept, paint = m.r > 0.5, core = m.g > 0.5, soft = m.b > 0.0 && !core;
    if (view == 1) return paint ? tint(0, 1.0) : vec4(0.0);
    if (view == 2) return core ? tint(1, 1.0) : vec4(0.0);
    if (view == 3) return soft ? tint(2, 0.4 + 0.6 * m.b) : vec4(0.0);
    if (view == 4) return m.b > 0.0 ? tint(0, 1.0) : other ? tint(4, 1.0) : vec4(0.0);
    if (view == 6) return kept ? tint(3, 1.0) : vec4(0.0);
    if (kept) return tint(3, 1.0);
    if (paint) return tint(0, core ? 1.0 : 0.45);
    if (core) return tint(1, 1.0);
    if (soft) return tint(2, 0.35 + 0.65 * m.b);
    return other ? tint(4, 1.0) : vec4(0.0);
}
// One pixel of the screen: the average of n by n places in it, so that a shrunk picture does not flicker.
vec3 shown(vec2 at, float unit, bool clean, bool difference) {
    int n = clamp(int(ceil(unit * length(u.across.xy))), 1, 4);
    bool sharp = unit <= 0.3334;
    vec3 sum = vec3(0.0);
    vec4 marks = vec4(0.0);
    int view = int(u.k.w);
    vec3 strength = vec3(0.0);
    for (int i = 0; i < n * n; i++) {
        vec2 q = video(at + ((vec2(float(i % n), float(i / n)) + 0.5) / float(n) - 0.5) * unit);
        if (outside(q)) { sum += AROUND; continue; }
        if (difference) sum += clamp(abs(picture(q, true, sharp) - picture(q, false, sharp)) * u.k.z, 0.0, 1.0);
        else sum += picture(q, clean, sharp);
        if (view == 5) {  // White as strongly as the selected area replaces it. Other areas in their colour.
            vec4 m = texelFetch(masks, ivec2(floor(q)), 0);
            strength += m.b > 0.0 || m.a < 0.25 || m.a > 0.75 ? vec3(m.b) : u.colors[4].rgb;
        }
        if (view >= 0 && view != 5) marks += mark(q);
    }
    sum /= float(n * n); marks /= float(n * n);
    if (view == 5) return strength / float(n * n);
    if (view < 0) return sum;
    return sum * (1.0 - marks.a) + marks.rgb;
}
vec3 shade(vec2 at, float unit, int mode, bool second) {
    if (outside(video(at))) return AROUND;
    if (mode == DIFFERENCE) return shown(at, unit, true, true);
    return shown(at, unit, mode == ORIGINAL ? false : mode == CLEANED ? true : second, false);
}
void main() {
    int mode = int(u.shape.z);
    if (u.lens.w > 0.0 && all(lessThan(abs(p - u.lens.xy), vec2(u.lens.z)))) {
        vec2 at = u.look.xy + (p - u.lens.xy) * u.lens.w;
        bool second = mode == SIDES || mode == BESIDE || mode == ABOVE;
        vec3 c = shade(at, u.lens.w, mode, second);
        if (u.look.z > 0.0 && u.lens.w < 0.2 && !outside(video(at))) {
            vec2 cell = fract(at) / u.lens.w;
            if (cell.x < 1.0 || cell.y < 1.0) c = mix(c, vec3(step(dot(c, vec3(0.3, 0.6, 0.1)), 0.5)), 0.22);
        }
        color = vec4(c, 1.0);
        return;
    }
    vec2 q = p;
    bool second = true;
    if (mode == SIDES) { float half_ = floor(u.size.z * 0.5); second = q.x >= half_; if (second) q.x -= half_; }
    else if (mode == BESIDE) second = q.x >= u.shape.w;
    else if (mode == ABOVE) second = q.y >= u.shape.w;
    color = vec4(shade(u.place.xy + q * u.place.z, u.place.z, mode, second), 1.0);
}
