// Draws the video and what is marked on it. Everything is worked out per screen pixel, from the video's own samples.

struct Uniforms {
    // From screen pixels (relative to the pane) to video pixels: x = m.xy * p + t.x, y = m.zw * p + t.y
    m: vec4f,
    t: vec4f,      // tx, ty, screen pixels per video pixel, magnified (1) or not
    size: vec4f,   // video width, height; pane width, height
    yuv: vec4f,    // black, range of luma, middle, range of chroma; as texture values
    k: vec4f,      // kr, kb, chroma width, chroma height
    view: vec4f,   // mode, split position in screen pixels, opacity, difference gain
    show: vec4f,   // paint, expansion, feather, other areas (0 or 1)
    more: vec4f,   // protection, view of the masks (0 layers, 1 effective, 2 blending), pixel grid, unused
};

@group(0) @binding(0) var<uniform> u: Uniforms;
@group(1) @binding(0) var y0: texture_2d<f32>;
@group(1) @binding(1) var u0: texture_2d<f32>;
@group(1) @binding(2) var v0: texture_2d<f32>;
@group(1) @binding(3) var y1: texture_2d<f32>;
@group(1) @binding(4) var u1: texture_2d<f32>;
@group(1) @binding(5) var v1: texture_2d<f32>;
@group(1) @binding(6) var smooth_: sampler;
@group(2) @binding(0) var masks: texture_2d<f32>;

struct Out { @builtin(position) at: vec4f, @location(0) p: vec2f };

@vertex
fn vs(@builtin(vertex_index) i: u32) -> Out {
    let c = vec2f(f32((i << 1u) & 2u), f32(i & 2u));
    var o: Out;
    o.at = vec4f(c * vec2f(2.0, -2.0) + vec2f(-1.0, 1.0), 0.0, 1.0);
    o.p = c * u.size.zw;
    return o;
}

fn to_rgb(y: f32, cb: f32, cr: f32) -> vec3f {
    let l = (y - u.yuv.x) / u.yuv.y;
    let b0 = (cb - u.yuv.z) / u.yuv.w;
    let r0 = (cr - u.yuv.z) / u.yuv.w;
    let r = l + 2.0 * (1.0 - u.k.x) * r0;
    let b = l + 2.0 * (1.0 - u.k.y) * b0;
    let g = (l - u.k.x * r - u.k.y * b) / (1.0 - u.k.x - u.k.y);
    return vec3f(r, g, b);
}

fn picture(at: vec2f, clean: bool) -> vec3f {
    // At high magnification every video pixel is a sharp square.
    let p = select(at, floor(at) + 0.5, u.t.z >= 3.0);
    let uv = p / u.size.xy;
    if (clean) {
        return to_rgb(textureSampleLevel(y1, smooth_, uv, 0.0).r, textureSampleLevel(u1, smooth_, uv, 0.0).r,
                      textureSampleLevel(v1, smooth_, uv, 0.0).r);
    }
    return to_rgb(textureSampleLevel(y0, smooth_, uv, 0.0).r, textureSampleLevel(u0, smooth_, uv, 0.0).r,
                  textureSampleLevel(v0, smooth_, uv, 0.0).r);
}

fn video(p: vec2f) -> vec2f {
    return vec2f(dot(u.m.xy, p) + u.t.x, dot(u.m.zw, p) + u.t.y);
}

fn averaged(p: vec2f, clean: bool, n: i32) -> vec3f {
    var sum = vec3f(0.0);
    for (var i = 0; i < n * n; i++) {
        let o = (vec2f(f32(i % n), f32(i / n)) + 0.5) / f32(n) - 0.5;
        sum += picture(video(p + o), clean);
    }
    return clamp(sum / f32(n * n), vec3f(0.0), vec3f(1.0));
}

const PAINT = vec3f(1.0, 0.322, 0.408);
const EXPAND = vec3f(1.0, 0.604, 0.239);
const FEATHER = vec3f(1.0, 0.878, 0.290);
const OTHER = vec3f(0.718, 0.549, 1.0);
const PROTECT = vec3f(0.271, 0.839, 0.690);

// Colour, already multiplied, and strength of the marks on one video pixel.
fn mark(at: vec2f) -> vec4f {
    let q = vec2i(floor(at));
    if (any(q < vec2i(0)) || any(q >= vec2i(u.size.xy))) { return vec4f(0.0); }
    let m = textureLoad(masks, q, 0); // paint, core, alpha, flags
    let flags = u32(m.a * 255.0 + 0.5);
    let painted = m.r > 0.5;
    let core = m.g > 0.5;
    if (u.more.x > 0.5 && (flags & 2u) != 0u) { return vec4f(PROTECT, 1.0); }
    if (u.more.y > 0.5) {
        if (core || m.b > 0.0) {
            return vec4f(mix(PAINT, FEATHER, 1.0 - m.b), 1.0);
        }
    } else {
        if (painted && u.show.x > 0.5) {
            // Paint that shrinking takes away again is darker.
            return vec4f(PAINT * select(0.45, 1.0, core), 1.0);
        }
        if (core && !painted && u.show.y > 0.5) { return vec4f(EXPAND, 1.0); }
        if (!core && m.b > 0.0 && u.show.z > 0.5) {
            let s = 0.35 + 0.65 * m.b;
            return vec4f(FEATHER * s, s);
        }
    }
    if ((flags & 1u) != 0u && u.show.w > 0.5) { return vec4f(OTHER, 1.0); }
    return vec4f(0.0);
}

@fragment
fn fs(in: Out) -> @location(0) vec4f {
    let at = video(in.p);
    if (any(at < vec2f(0.0)) || any(at >= u.size.xy)) {
        if (u.t.w > 0.5) { return vec4f(0.04, 0.047, 0.063, 1.0); }
        discard;
    }
    let zoom = u.t.z;
    let n = clamp(i32(ceil(1.0 / zoom)), 1, 4);
    let mode = i32(u.view.x);
    var clean = mode == 1;
    if (mode == 2) { clean = in.p.x >= u.view.y; }
    if (mode == 3) { clean = in.p.y >= u.view.y; }
    var c: vec3f;
    if (mode == 4) {
        let d = abs(averaged(in.p, true, n) - averaged(in.p, false, n));
        c = vec3f(0.03) + clamp(d * u.view.w, vec3f(0.0), vec3f(1.0));
    } else {
        c = averaged(in.p, clean, n);
    }
    if (u.more.y > 1.5) { // What is blended in, as a grey picture.
        let q = clamp(vec2i(floor(at)), vec2i(0), vec2i(u.size.xy) - 1);
        c = vec3f(textureLoad(masks, q, 0).b);
    } else if (u.view.z > 0.0) {
        var sum = vec4f(0.0);
        for (var i = 0; i < n * n; i++) {
            let o = (vec2f(f32(i % n), f32(i / n)) + 0.5) / f32(n) - 0.5;
            sum += mark(video(in.p + o));
        }
        sum /= f32(n * n);
        c = c * (1.0 - sum.a * u.view.z) + sum.rgb * u.view.z;
    }
    if (u.more.z > 0.5 && zoom >= 7.0) {
        let d = abs(fract(at + 0.5) - 0.5) * zoom;
        if (min(d.x, d.y) < 0.5) { c = mix(c, vec3f(0.5), 0.28); }
    }
    return vec4f(c, 1.0);
}
