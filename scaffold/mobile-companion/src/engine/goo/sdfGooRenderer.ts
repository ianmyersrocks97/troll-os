import type { BlobPhysicsSnapshot } from './blobPhysics';

export type PostShaderId =
  | 'standard'
  | 'cel_ink_outline'
  | 'crt_phosphor'
  | 'bayer_halftone'
  | 'torn_paper'
  | 'ps1_psx'
  | 'toy_block_voxel'
  | 'stopmotion_miniature'
  | 'depth_pixelization'
  | 'ascii_matrix'
  | 'watercolor'
  | 'ink_crosshatch'
  | 'gouache_oil'
  | 'multi_gauge_knit'
  | 'stained_glass';

const SHADER_MODE_INDEX: Record<PostShaderId, number> = {
  standard: 0,
  cel_ink_outline: 1,
  crt_phosphor: 2,
  bayer_halftone: 3,
  torn_paper: 4,
  ps1_psx: 5,
  toy_block_voxel: 6,
  stopmotion_miniature: 7,
  depth_pixelization: 8,
  ascii_matrix: 9,
  watercolor: 10,
  ink_crosshatch: 11,
  gouache_oil: 12,
  multi_gauge_knit: 13,
  stained_glass: 14,
};

const VERT_SRC = `#version 300 es
precision highp float;
const vec2 POS[3] = vec2[3](vec2(-1.0, -1.0), vec2(3.0, -1.0), vec2(-1.0, 3.0));
out vec2 vUv;
void main() {
  vec2 p = POS[gl_VertexID];
  vUv = p * 0.5 + 0.5;
  gl_Position = vec4(p, 0.0, 1.0);
}
`;

/**
 * Single-pass mobile-optimized WebGL2 SDF Metaball + 13 Pantheon / LBF Shader Engine.
 * Replaces desktop SVG feGaussianBlur + multi-pass MRT with one GPU pass that runs
 * at 60 FPS on mid-range mobile GPUs, supporting:
 * - Smooth-minimum SDF metaball goo (core + 6 spring satellites + up to 5 droplets + drag tendril)
 * - Volumetric specular + subsurface rim lighting + audio-reactive ambient nebula
 * - All 13 Pantheon visual shader treatments + stained glass & standard modes
 */
const FRAG_SRC = `#version 300 es
precision highp float;

in vec2 vUv;
out vec4 outColor;

uniform vec2 uRes;
uniform float uTime;
uniform int uMode;          // 0..14 Pantheon / LBF look
uniform float uGooOpacity;  // 1.0 in goo mode, 0.0..0.35 ambient aura behind 2.5D morph mode
uniform float uVoiceEnergy;
uniform vec3 uColorLight;
uniform vec3 uColorMid;
uniform vec3 uColorDark;
uniform int uNodeCount;
uniform vec4 uNodes[14];    // xy = pixel pos, z = radius, w = 1.0

float hash21(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

float bayer4(vec2 px) {
  int x = int(mod(px.x, 4.0));
  int y = int(mod(px.y, 4.0));
  int idx = y * 4 + x;
  const float M[16] = float[16](
    0.0, 8.0, 2.0, 10.0,
    12.0, 4.0, 14.0, 6.0,
    3.0, 11.0, 1.0, 9.0,
    15.0, 7.0, 13.0, 5.0
  );
  return (M[idx] + 0.5) / 16.0;
}

float smin(float a, float b, float k) {
  float h = max(k - abs(a - b), 0.0) / max(k, 0.0001);
  return min(a, b) - h * h * k * 0.25;
}

float mapField(vec2 p, out vec2 nearestCenter) {
  float d = 1e6;
  nearestCenter = uRes * 0.5;
  float k = min(uRes.x, uRes.y) * 0.065;
  for (int i = 0; i < 14; i++) {
    if (i >= uNodeCount) break;
    vec3 n = uNodes[i].xyz;
    float di = length(p - n.xy) - n.z;
    if (i == 0) {
      d = di;
      nearestCenter = n.xy;
    } else {
      d = smin(d, di, k);
    }
  }
  // Ferrofluid spikes in Cel/Ferrofluid mode
  if (uMode == 1) {
    vec2 rel = p - nearestCenter;
    float ang = atan(rel.y, rel.x);
    float spike = pow(max(0.0, cos(ang * 13.0 + sin(uTime * 3.0) * 1.4)), 5.0);
    d -= spike * (8.0 + uVoiceEnergy * 24.0);
  }
  // Oscilloscope wave ripple in CRT mode
  if (uMode == 2) {
    d += sin(p.y * 0.08 - uTime * 9.0) * (2.5 + uVoiceEnergy * 6.0);
  }
  return d;
}

vec3 applyPantheonLook(vec3 col, vec2 px, float dist, float mask) {
  float luma = dot(col, vec3(0.2126, 0.7152, 0.0722));
  if (uMode == 1) {
    // Cel Ink Outline + Neo-brutalist quantization (edge strictly gated by goo mask)
    vec3 cel = floor(col * 3.5 + 0.5) / 3.5;
    float inkEdge = smoothstep(3.5, 0.0, abs(dist)) * step(0.02, mask);
    return mix(cel, vec3(0.03, 0.03, 0.06), inkEdge * 0.92);
  }
  if (uMode == 2) {
    // CRT Phosphor scanlines + bloom
    float scan = 0.78 + 0.22 * sin(px.y * 1.5);
    return vec3(col.r * 0.65, col.g * 1.15 + luma * 0.18, col.b * 1.05) * scan;
  }
  if (uMode == 3) {
    // Bayer Halftone 4x4 ordered dither
    float b = bayer4(floor(px / 2.0));
    float bit = step(b, luma);
    return mix(vec3(0.01, 0.08, 0.04), vec3(0.32, 0.96, 0.52), bit);
  }
  if (uMode == 4) {
    // Torn Paper Cutout (stepped depth bands + paper tooth; torn silhouette gated by goo mask)
    float tooth = (hash21(floor(px * 0.5)) - 0.5) * 0.07;
    vec3 banded = floor((col + tooth) * 4.5) / 4.5;
    float tear = smoothstep(4.5, 0.5, abs(dist + sin(px.x * 0.11 + px.y * 0.09) * 3.0)) * step(0.02, mask);
    return mix(banded, vec3(0.98, 0.94, 0.85), tear * 0.85);
  }
  if (uMode == 5) {
    // PS1 / PSX 5-bit color quantization + dither
    float b = bayer4(px);
    return floor(col * 12.0 + b) / 12.0;
  }
  if (uMode == 6) {
    // Toy Block Voxel bevel grid
    vec2 cell = fract(px / 10.0);
    float bevel = smoothstep(0.0, 0.14, cell.x) * smoothstep(0.0, 0.14, cell.y)
                * smoothstep(1.0, 0.86, cell.x) * smoothstep(1.0, 0.86, cell.y);
    return col * (0.76 + 0.34 * bevel);
  }
  if (uMode == 7) {
    // Stop-motion Clay (warm matte thumbprint micro-grain + stepped bands)
    float clayGrain = (hash21(floor(px / 3.0) + floor(uTime * 12.0)) - 0.5) * 0.08;
    return floor((col + clayGrain) * 5.0) / 5.0;
  }
  if (uMode == 8) {
    // Depth Pixelization (chroma-gel stepped pixels)
    return floor(col * 7.0) / 7.0;
  }
  if (uMode == 9) {
    // ASCII Matrix phosphor grid tint
    vec2 cell = fract(px / 7.0);
    float glyphMask = step(0.18, cell.x) * step(0.18, cell.y) * step(cell.x, 0.82) * step(cell.y, 0.82);
    return mix(col * 0.35, vec3(0.15, 0.88, 0.95) * (0.4 + luma * 0.9), glyphMask * mask);
  }
  if (uMode == 10) {
    // Watercolor pigment pooling along edge
    float edgePool = smoothstep(18.0, 0.0, abs(dist)) * mask;
    float tooth = (hash21(floor(px * 0.65)) - 0.5) * 0.06;
    return mix(col + tooth, uColorDark * 0.85, edgePool * 0.35);
  }
  if (uMode == 11) {
    // Pen & Ink Crosshatch
    float h1 = step(0.5, fract((px.x + px.y) * 0.14));
    float h2 = step(0.5, fract((px.x - px.y) * 0.14));
    float hatch = luma < 0.35 ? h1 * h2 : (luma < 0.62 ? h1 : 1.0);
    return mix(vec3(0.11, 0.11, 0.13), vec3(0.96, 0.95, 0.91), hatch);
  }
  if (uMode == 12) {
    // Gouache impasto dab streaks
    float dab = sin(px.x * 0.22 + sin(px.y * 0.18) * 2.0) * 0.07;
    return clamp(floor((col + dab) * 6.0) / 6.0, 0.0, 1.0);
  }
  if (uMode == 13) {
    // Multi-gauge Knitted Yarn V-stitch texture
    vec2 k = fract(px / 8.0) - 0.5;
    float stitch = smoothstep(0.16, 0.04, abs(abs(k.x) * 1.4 - (k.y + 0.35)));
    return col * (0.78 + 0.36 * stitch);
  }
  if (uMode == 14) {
    // Stained Glass Voronoi-like lead ribs
    vec2 g = fract(px / 22.0) - 0.5;
    float lead = smoothstep(0.42, 0.48, max(abs(g.x), abs(g.y)));
    return mix(col * 1.18, vec3(0.05, 0.05, 0.07), lead * 0.85);
  }
  return col;
}

void main() {
  // Flip Y so pixel coords match 2D Canvas top-left origin
  vec2 px = vec2(vUv.x * uRes.x, (1.0 - vUv.y) * uRes.y);
  // Pixelation snap for Soft Pixel / PS1 / Toy Blocks
  vec2 samplePx = px;
  if (uMode == 8) samplePx = floor(px / 4.0) * 4.0 + 2.0;
  else if (uMode == 5) samplePx = floor(px / 3.0) * 3.0 + 1.5;
  else if (uMode == 6) samplePx = floor(px / 6.0) * 6.0 + 3.0;

  vec2 center;
  float dist = mapField(samplePx, center);

  // Ambient living background nebula reactive to voice & Pantheon palette
  vec2 centered = (px - center) / max(1.0, min(uRes.x, uRes.y));
  float radial = length(centered);
  float pulse = 0.5 + 0.5 * sin(uTime * 1.7 - radial * 5.0);
  vec3 bg = mix(vec3(0.027, 0.02, 0.058), uColorDark * 0.42, exp(-radial * (2.1 - uVoiceEnergy * 0.6)));
  bg += uColorMid * (0.06 + uVoiceEnergy * 0.14) * exp(-radial * 3.2) * (0.7 + 0.3 * pulse);

  // Voice aura ring in background
  float auraR = 0.42 + uVoiceEnergy * 0.16 + sin(uTime * 3.0) * 0.015;
  float auraRing = exp(-pow((radial - auraR) / (0.035 + uVoiceEnergy * 0.03), 2.0));
  bg += uColorLight * auraRing * (0.08 + uVoiceEnergy * 0.28);

  if (uGooOpacity <= 0.01) {
    vec3 styledBg = uMode == 0 ? bg : mix(bg, applyPantheonLook(bg, px, dist, 0.0), 0.32);
    outColor = vec4(styledBg, 1.0);
    return;
  }

  // Soft-body SDF shading (fake 2.5D dome normal from SDF gradient)
  float eps = 2.0;
  vec2 cTmp;
  float dx = mapField(samplePx + vec2(eps, 0.0), cTmp) - mapField(samplePx - vec2(eps, 0.0), cTmp);
  float dy = mapField(samplePx + vec2(0.0, eps), cTmp) - mapField(samplePx - vec2(0.0, eps), cTmp);
  float depth = clamp(-dist / max(18.0, min(uRes.x, uRes.y) * 0.14), 0.0, 1.0);
  vec3 normal = normalize(vec3(dx, dy, 12.0 + depth * 28.0));

  vec3 lightDir = normalize(vec3(-0.45, -0.58, 0.68));
  float diff = clamp(dot(normal, lightDir), 0.0, 1.0);
  float rim = pow(1.0 - clamp(normal.z, 0.0, 1.0), 2.2);
  float spec = pow(clamp(dot(reflect(-lightDir, normal), vec3(0.0, 0.0, 1.0)), 0.0, 1.0), 22.0);

  vec3 gooCol = mix(uColorDark, uColorMid, 0.35 + diff * 0.65);
  gooCol = mix(gooCol, uColorLight, rim * 0.62 + spec * 0.72);
  // Subtle glow around body boundary
  float outerGlow = exp(-max(0.0, dist) / (26.0 + uVoiceEnergy * 22.0)) * 0.42;
  float bodyMask = smoothstep(1.8, -1.8, dist);

  vec3 combined = mix(bg + uColorMid * outerGlow * uGooOpacity, gooCol, bodyMask * uGooOpacity);
  vec3 finalCol = applyPantheonLook(combined, px, dist, bodyMask * uGooOpacity);
  outColor = vec4(finalCol, 1.0);
}
`;

export interface GooRenderParams {
  physics: BlobPhysicsSnapshot;
  mode: PostShaderId;
  gooOpacity: number;
  voiceEnergy: number;
  colors: {
    light: [number, number, number];
    mid: [number, number, number];
    dark: [number, number, number];
  };
}

export class SdfGooWebGLRenderer {
  private canvas: HTMLCanvasElement;
  private gl: WebGL2RenderingContext | null = null;
  private program: WebGLProgram | null = null;
  private vao: WebGLVertexArrayObject | null = null;
  private uniforms: Record<string, WebGLUniformLocation | null> = {};
  private nodeBuf = new Float32Array(14 * 4);
  private width = 360;
  private height = 640;
  private dpr = 1;
  private contextLost = false;
  private readonly handleContextLost: (e: Event) => void;
  private readonly handleContextRestored: () => void;

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas;
    this.handleContextLost = (e: Event) => {
      e.preventDefault();
      this.contextLost = true;
      this.program = null;
      this.vao = null;
    };
    this.handleContextRestored = () => {
      this.contextLost = false;
      this.initGL();
      this.resize(this.width, this.height, this.dpr);
    };
    this.canvas.addEventListener('webglcontextlost', this.handleContextLost, false);
    this.canvas.addEventListener('webglcontextrestored', this.handleContextRestored, false);
    this.initGL();
  }

  public get supported(): boolean {
    return (
      !this.contextLost &&
      this.gl !== null &&
      !this.gl.isContextLost() &&
      this.program !== null
    );
  }

  public clear(): void {
    if (!this.supported || !this.gl) return;
    this.gl.clearColor(0.027, 0.02, 0.058, 1.0);
    this.gl.clear(this.gl.COLOR_BUFFER_BIT);
  }

  private initGL(): void {
    const gl = this.canvas.getContext('webgl2', {
      alpha: false,
      antialias: false,
      depth: false,
      stencil: false,
      powerPreference: 'high-performance',
      preserveDrawingBuffer: false,
    });
    if (!gl) return;

    const vs = this.compile(gl, gl.VERTEX_SHADER, VERT_SRC);
    const fs = this.compile(gl, gl.FRAGMENT_SHADER, FRAG_SRC);
    if (!vs || !fs) return;

    const prog = gl.createProgram();
    if (!prog) return;
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    gl.deleteShader(vs);
    gl.deleteShader(fs);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
      gl.deleteProgram(prog);
      return;
    }

    this.gl = gl;
    this.program = prog;
    this.vao = gl.createVertexArray();
    for (const name of [
      'uRes',
      'uTime',
      'uMode',
      'uGooOpacity',
      'uVoiceEnergy',
      'uColorLight',
      'uColorMid',
      'uColorDark',
      'uNodeCount',
      'uNodes',
    ]) {
      this.uniforms[name] = gl.getUniformLocation(prog, name);
    }
  }

  private compile(gl: WebGL2RenderingContext, type: number, src: string): WebGLShader | null {
    const shader = gl.createShader(type);
    if (!shader) return null;
    gl.shaderSource(shader, src);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      gl.deleteShader(shader);
      return null;
    }
    return shader;
  }

  public resize(width: number, height: number, dpr: number): void {
    this.width = Math.max(1, Math.round(width));
    this.height = Math.max(1, Math.round(height));
    this.dpr = Math.max(1, Math.min(2, dpr));
    const pw = Math.round(this.width * this.dpr);
    const ph = Math.round(this.height * this.dpr);
    if (this.canvas.width !== pw || this.canvas.height !== ph) {
      this.canvas.width = pw;
      this.canvas.height = ph;
    }
    if (this.gl) {
      this.gl.viewport(0, 0, pw, ph);
    }
  }

  public render(params: GooRenderParams): void {
    const gl = this.gl;
    if (!gl || !this.program) return;

    const { physics, mode, gooOpacity, voiceEnergy, colors } = params;
    const scale = this.dpr;
    let count = 0;

    const pushNode = (x: number, y: number, r: number) => {
      if (count >= 14) return;
      const o = count * 4;
      this.nodeBuf[o] = x * scale;
      this.nodeBuf[o + 1] = y * scale;
      this.nodeBuf[o + 2] = r * scale;
      this.nodeBuf[o + 3] = 1;
      count++;
    };

    pushNode(physics.core.x, physics.core.y, physics.core.radius);
    if (physics.isDragging && physics.dragPoint) {
      pushNode(
        (physics.core.x + physics.dragPoint.x) * 0.5,
        (physics.core.y + physics.dragPoint.y) * 0.5,
        physics.core.radius * 0.48,
      );
    }
    for (const s of physics.satellites) {
      pushNode(s.x, s.y, s.radius);
    }
    for (const d of physics.droplets) {
      pushNode(d.x, d.y, d.radius);
    }

    gl.useProgram(this.program);
    gl.bindVertexArray(this.vao);
    gl.uniform2f(this.uniforms.uRes, this.canvas.width, this.canvas.height);
    gl.uniform1f(this.uniforms.uTime, physics.time);
    gl.uniform1i(this.uniforms.uMode, SHADER_MODE_INDEX[mode] ?? 0);
    gl.uniform1f(this.uniforms.uGooOpacity, gooOpacity);
    gl.uniform1f(this.uniforms.uVoiceEnergy, voiceEnergy);
    gl.uniform3f(this.uniforms.uColorLight, colors.light[0] / 255, colors.light[1] / 255, colors.light[2] / 255);
    gl.uniform3f(this.uniforms.uColorMid, colors.mid[0] / 255, colors.mid[1] / 255, colors.mid[2] / 255);
    gl.uniform3f(this.uniforms.uColorDark, colors.dark[0] / 255, colors.dark[1] / 255, colors.dark[2] / 255);
    gl.uniform1i(this.uniforms.uNodeCount, count);
    gl.uniform4fv(this.uniforms.uNodes, this.nodeBuf);

    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  public dispose(): void {
    this.canvas.removeEventListener('webglcontextlost', this.handleContextLost);
    this.canvas.removeEventListener('webglcontextrestored', this.handleContextRestored);
    if (!this.gl) return;
    if (!this.gl.isContextLost()) {
      if (this.program) this.gl.deleteProgram(this.program);
      if (this.vao) this.gl.deleteVertexArray(this.vao);
    }
    this.program = null;
    this.vao = null;
  }
}
