#version 440
layout(std140, binding = 0) uniform Values {
    vec4 place;  // video pixels at the item's left top corner, video pixels per screen pixel, unused
    vec4 size;   // video width, height; item width, height in screen pixels
    vec4 yuv;    // black, range of luma, middle, range of chroma
    vec4 k;      // kr, kb, mode, split position in screen pixels
    vec4 marks;  // opacity, paint, expansion, feather
    vec4 more;   // y up or down, gain, shown marks: 0 layers, 2 blending; pixel grid
} u;
layout(location = 0) out vec2 p;
void main() {
    vec2 c = vec2(float((gl_VertexIndex << 1) & 2), float(gl_VertexIndex & 2));
    p = c * u.size.zw;
    vec2 at = c * 2.0 - 1.0;
    gl_Position = vec4(at.x, at.y * u.more.x, 0.0, 1.0);
}
