import type { MoodPresetId, RippleMotifId, Vec2, ViewportBounds } from "../types";

const SVG_NS = "http://www.w3.org/2000/svg";
const WAVE_DURATION = 1.5;
const WAVE2_DELAY = 0.22;
const TAU = Math.PI * 2;
const ASCII_GLYPHS = "01@#*=+~:/\\oO";

export interface DualRippleState {
  active: boolean;
  elapsed: number;
  duration: number;
  origin: Vec2;
  maxRadius: number;
  fromStyle: MoodPresetId;
  toStyle: MoodPresetId;
  fromMotif: RippleMotifId;
  toMotif: RippleMotifId;
  outRadius: number;
  inRadius: number;
  outAlpha: number;
  inAlpha: number;
}

const MOTIF_COLORS: Record<RippleMotifId, { stroke: string; accent: string }> = {
  ascii: { stroke: "#ffffff", accent: "#a5f3fc" },
  cel_ink: { stroke: "#0b0b12", accent: "#ff625c" },
  crt_scan: { stroke: "#65eed9", accent: "#22d3ee" },
  bayer_dots: { stroke: "#56ef85", accent: "#021308" },
  origami_fold: { stroke: "#f3ce91", accent: "#815032" },
  ps1_poly: { stroke: "#ef73ce", accent: "#947bef" },
  toy_blocks: { stroke: "#eac280", accent: "#5c928c" },
  clay_sculpt: { stroke: "#efb486", accent: "#b85a40" },
  depth_pixel: { stroke: "#40eff9", accent: "#f264ce" },
  watercolor_wash: { stroke: "#687ca3", accent: "#f5efe6" },
  ink_hatch: { stroke: "#262629", accent: "#c8c6bc" },
  gouache_dab: { stroke: "#ffcd69", accent: "#b23749" },
  knit_yarn: { stroke: "#f4c38a", accent: "#ac654d" },
};

const easeOut = (t: number) => 1 - Math.pow(1 - Math.max(0, Math.min(1, t)), 2.2);

/**
 * Pure state machine for Trolly's dual-wave style-specific transition ripple:
 * - Wave 1 (outRadius) radiates first in the OLD style's motif (dissolving the previous look).
 * - Wave 2 (inRadius) follows staggered behind in the NEW style's motif (unfolding the new look).
 */
export class DualStyleRipple {
  public state: DualRippleState = {
    active: false,
    elapsed: WAVE_DURATION,
    duration: WAVE_DURATION,
    origin: { x: 640, y: 360 },
    maxRadius: 900,
    fromStyle: "ocean",
    toStyle: "ocean",
    fromMotif: "ascii",
    toMotif: "ascii",
    outRadius: 0,
    inRadius: 0,
    outAlpha: 0,
    inAlpha: 0,
  };

  public trigger(
    fromStyle: MoodPresetId,
    toStyle: MoodPresetId,
    fromMotif: RippleMotifId,
    toMotif: RippleMotifId,
    origin: Vec2,
    viewport: ViewportBounds,
    calmMode: boolean,
  ): boolean {
    const corners = [
      Math.hypot(origin.x, origin.y),
      Math.hypot(viewport.width - origin.x, origin.y),
      Math.hypot(origin.x, viewport.height - origin.y),
      Math.hypot(viewport.width - origin.x, viewport.height - origin.y),
    ];
    const maxRadius = Math.max(...corners) + 48;

    this.state = {
      active: !calmMode && fromStyle !== toStyle,
      elapsed: calmMode ? WAVE_DURATION : 0,
      duration: WAVE_DURATION,
      origin: { x: origin.x, y: origin.y },
      maxRadius,
      fromStyle,
      toStyle,
      fromMotif,
      toMotif,
      outRadius: 0,
      inRadius: 0,
      outAlpha: calmMode ? 0 : 1,
      inAlpha: 0,
    };
    return this.state.active;
  }

  public step(dt: number, calmMode: boolean): boolean {
    if (!this.state.active) return false;
    if (calmMode) {
      this.state.active = false;
      this.state.outAlpha = 0;
      this.state.inAlpha = 0;
      return false;
    }

    this.state.elapsed += Math.max(0, dt);
    const t1 = Math.min(1, this.state.elapsed / (this.state.duration - WAVE2_DELAY));
    const t2 = Math.max(
      0,
      Math.min(1, (this.state.elapsed - WAVE2_DELAY) / (this.state.duration - WAVE2_DELAY)),
    );

    this.state.outRadius = easeOut(t1) * this.state.maxRadius;
    this.state.inRadius = easeOut(t2) * this.state.maxRadius;
    this.state.outAlpha = t1 < 1 ? Math.sin(Math.min(1, t1 * 1.15) * Math.PI) * 0.92 : 0;
    this.state.inAlpha = t2 > 0 && t2 < 1 ? Math.sin(t2 * Math.PI) * 0.95 : 0;

    if (this.state.elapsed >= this.state.duration) {
      this.state.active = false;
      this.state.outAlpha = 0;
      this.state.inAlpha = 0;
      return false;
    }
    return true;
  }
}

/** SVG overlay renderer for Trolly's dual-wave style-specific ripple rings. */
export class DualRippleSvgRenderer {
  private layer: SVGGElement;

  constructor(layer: SVGGElement) {
    this.layer = layer;
  }

  public render(state: DualRippleState): void {
    this.layer.replaceChildren();
    if (!state.active) return;

    if (state.outAlpha > 0.02 && state.outRadius > 6) {
      this.paintMotifWave(state.fromMotif, state.origin, state.outRadius, state.outAlpha, state.elapsed, 0);
    }
    if (state.inAlpha > 0.02 && state.inRadius > 6) {
      this.paintMotifWave(state.toMotif, state.origin, state.inRadius, state.inAlpha, state.elapsed, 1);
    }
  }

  private paintMotifWave(
    motif: RippleMotifId,
    origin: Vec2,
    radius: number,
    alpha: number,
    elapsed: number,
    waveIndex: number,
  ): void {
    const palette = MOTIF_COLORS[motif];
    const g = document.createElementNS(SVG_NS, "g");
    g.setAttribute("opacity", alpha.toFixed(2));

    // Base soft halo ring
    const ring = document.createElementNS(SVG_NS, "circle");
    ring.setAttribute("cx", origin.x.toFixed(1));
    ring.setAttribute("cy", origin.y.toFixed(1));
    ring.setAttribute("r", radius.toFixed(1));
    ring.setAttribute("fill", "none");
    ring.setAttribute("stroke", palette.accent);
    ring.setAttribute("stroke-width", motif === "watercolor_wash" ? "18" : "5");
    ring.setAttribute("stroke-opacity", motif === "watercolor_wash" ? "0.35" : "0.45");
    if (motif === "bayer_dots" || motif === "crt_scan") {
      ring.setAttribute("stroke-dasharray", motif === "bayer_dots" ? "6 6" : "14 6");
    }
    g.appendChild(ring);

    const count = Math.min(44, Math.max(12, Math.floor((TAU * radius) / 34)));
    const spin = elapsed * (waveIndex === 0 ? 0.55 : -0.7);

    for (let i = 0; i < count; i++) {
      const a = (i / count) * TAU + spin;
      const x = origin.x + Math.cos(a) * radius;
      const y = origin.y + Math.sin(a) * radius;
      const deg = (a * 180) / Math.PI + 90;

      if (motif === "ascii") {
        const t = document.createElementNS(SVG_NS, "text");
        t.setAttribute("x", x.toFixed(1));
        t.setAttribute("y", y.toFixed(1));
        t.setAttribute("fill", palette.stroke);
        t.setAttribute("font-family", "ui-monospace, monospace");
        t.setAttribute("font-weight", "800");
        t.setAttribute("font-size", "14");
        t.setAttribute("text-anchor", "middle");
        t.setAttribute("dominant-baseline", "central");
        t.setAttribute("transform", `rotate(${deg.toFixed(1)} ${x.toFixed(1)} ${y.toFixed(1)})`);
        t.textContent = ASCII_GLYPHS[(i + Math.floor(elapsed * 2.5)) % ASCII_GLYPHS.length];
        g.appendChild(t);
      } else if (motif === "origami_fold" || motif === "ps1_poly") {
        // Faceted triangular origami paper folds / low-poly angular shards
        const s = motif === "origami_fold" ? 11 : 9;
        const p = document.createElementNS(SVG_NS, "polygon");
        p.setAttribute("points", `${-s},${s * 0.7} 0,${-s} ${s},${s * 0.7}`);
        p.setAttribute("fill", i % 2 === 0 ? palette.stroke : palette.accent);
        p.setAttribute("stroke", "#1e1b18");
        p.setAttribute("stroke-width", "1.4");
        p.setAttribute(
          "transform",
          `translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${(deg + (i % 2 ? 180 : 0)).toFixed(1)})`,
        );
        g.appendChild(p);
      } else if (motif === "toy_blocks" || motif === "depth_pixel" || motif === "bayer_dots") {
        // Generic chamfered matte toy blocks / stepped pixel tiles / Bayer dither squares
        const s = motif === "bayer_dots" ? 7 : 10;
        const r = document.createElementNS(SVG_NS, "rect");
        r.setAttribute("x", (x - s / 2).toFixed(1));
        r.setAttribute("y", (y - s / 2).toFixed(1));
        r.setAttribute("width", String(s));
        r.setAttribute("height", String(s));
        r.setAttribute("rx", motif === "toy_blocks" ? "2.5" : "0");
        r.setAttribute("fill", i % 2 === 0 ? palette.stroke : palette.accent);
        r.setAttribute("transform", `rotate(${deg.toFixed(1)} ${x.toFixed(1)} ${y.toFixed(1)})`);
        g.appendChild(r);
      } else if (motif === "knit_yarn" || motif === "ink_hatch") {
        // Interlocking V-stitches for knitted yarn / diagonal pen crosshatch strokes
        const path = document.createElementNS(SVG_NS, "path");
        path.setAttribute(
          "d",
          motif === "knit_yarn" ? "M -6 -5 L 0 6 L 6 -5" : "M -7 -5 L 7 5 M -7 5 L 7 -5",
        );
        path.setAttribute("fill", "none");
        path.setAttribute("stroke", i % 2 === 0 ? palette.stroke : palette.accent);
        path.setAttribute("stroke-width", motif === "knit_yarn" ? "2.8" : "1.8");
        path.setAttribute("stroke-linecap", "round");
        path.setAttribute("transform", `translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${deg.toFixed(1)})`);
        g.appendChild(path);
      } else {
        // Cel ink splatters, clay beads, watercolor blooms, gouache impasto dabs, CRT pulses
        const c = document.createElementNS(SVG_NS, "ellipse");
        const rx = motif === "gouache_dab" ? 11 : motif === "cel_ink" ? 8 + (i % 3) * 3 : 7;
        const ry = motif === "gouache_dab" ? 5 : motif === "crt_scan" ? 3 : rx;
        c.setAttribute("cx", x.toFixed(1));
        c.setAttribute("cy", y.toFixed(1));
        c.setAttribute("rx", String(rx));
        c.setAttribute("ry", String(ry));
        c.setAttribute("fill", i % 3 === 0 ? palette.accent : palette.stroke);
        c.setAttribute("transform", `rotate(${deg.toFixed(1)} ${x.toFixed(1)} ${y.toFixed(1)})`);
        g.appendChild(c);
      }
    }

    this.layer.appendChild(g);
  }
}
