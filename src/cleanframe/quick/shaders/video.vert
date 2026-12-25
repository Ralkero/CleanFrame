#version 440
layout(std140, binding = 0) uniform Values {
    vec4 place;     // display position of the item's left top corner, display units per screen pixel, up or down
    vec4 size;      // video width and height, item width and height in screen pixels
    vec4 shape;     // display width and height, mode, split position in screen pixels
    vec4 across;    // video x from display x, y, 1
    vec4 down;      // video y from display x, y, 1
    vec4 yuv;       // black, range of luma, middle, range of chroma
    vec4 k;         // kr, kb, gain of the difference, which masks to show
    vec4 lens;      // middle of the magnifier on the item, half its size, display units per screen pixel; 0: off
    vec4 look;      // display position under the magnifier, pixel grid, number of repaired parts
    vec4 colors[5]; // paint, expansion, soft edge, protected, other areas; with opacity
    vec4 parts[16]; // repaired parts: left, top, right, bottom in video pixels
} u;
layout(location = 0) out vec2 p;
void main() {
    vec2 c = vec2(float((gl_VertexIndex << 1) & 2), float(gl_VertexIndex & 2));
    p = c * u.size.zw;
    vec2 at = c * 2.0 - 1.0;
    gl_Position = vec4(at.x, at.y * u.place.w, 0.0, 1.0);
}
