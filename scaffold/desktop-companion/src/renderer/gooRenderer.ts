import type {
  BehaviorDirective,
  CursorSample,
  RenderPalette,
  ViewportBounds,
} from "../types";
import type { BlobPhysicsSnapshot } from "../physics/blobPhysics";

const SVG_NS = "http://www.w3.org/2000/svg";

function el<K extends keyof SVGElementTagNameMap>(
  tag: K,
  attrs: Record<string, string | number> = {},
): SVGElementTagNameMap[K] {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    node.setAttribute(k, String(v));
  }
  return node;
}

/**
 * Dual-layer SVG metaball renderer:
 * - Filtered goo layer (`feGaussianBlur` + `feColorMatrix` alpha threshold `18 -7`)
 *   seamlessly merges core, orbiting spring lobes, drag tendril, and split droplets.
 * - Crisp unfiltered layer above the goo renders expressive cursor-tracking eyes,
 *   blinking, cheek highlights, and sleep Zzz bubbles.
 */
export class GooRenderer {
  private svg: SVGSVGElement;
  private layerTrails: SVGGElement;
  private layerShadow: SVGGElement;
  private layerGoo: SVGGElement;
  private layerFace: SVGGElement;
  private layerFx: SVGGElement;

  private stopLight: SVGStopElement;
  private stopMid: SVGStopElement;
  private stopDark: SVGStopElement;

  private shadowEllipse: SVGEllipseElement;
  private coreCircle: SVGCircleElement;
  private dragCircle: SVGCircleElement;
  private satCircles: SVGCircleElement[] = [];
  private dropletCircles: Map<number, SVGCircleElement> = new Map();
  private trailCircles: Map<number, SVGCircleElement> = new Map();

  // Crisp unfiltered face elements
  private faceGroup: SVGGElement;
  private leftSclera: SVGEllipseElement;
  private rightSclera: SVGEllipseElement;
  private leftPupil: SVGCircleElement;
  private rightPupil: SVGCircleElement;
  private leftGlint: SVGCircleElement;
  private rightGlint: SVGCircleElement;
  private happyArcs: SVGPathElement;
  private sleepArcs: SVGPathElement;
  private mouthPath: SVGPathElement;
  private highlightEllipse: SVGEllipseElement;
  private zzzTexts: SVGTextElement[] = [];

  private blinkTimer = 2.6;
  private blinkProgress = 0;

  constructor(svg: SVGSVGElement, satelliteCount = 6) {
    this.svg = svg;
    this.layerTrails = svg.querySelector("#layer-trails") as SVGGElement;
    this.layerShadow = svg.querySelector("#layer-shadow") as SVGGElement;
    this.layerGoo = svg.querySelector("#layer-goo") as SVGGElement;
    this.layerFace = svg.querySelector("#layer-face") as SVGGElement;
    this.layerFx = svg.querySelector("#layer-fx") as SVGGElement;

    this.stopLight = svg.querySelector("#grad-stop-light") as SVGStopElement;
    this.stopMid = svg.querySelector("#grad-stop-mid") as SVGStopElement;
    this.stopDark = svg.querySelector("#grad-stop-dark") as SVGStopElement;

    // Ground/ledge contact shadow
    this.shadowEllipse = el("ellipse", {
      fill: "rgba(8, 15, 32, 0.28)",
      rx: 34,
      ry: 7,
      opacity: 0,
    });
    this.layerShadow.appendChild(this.shadowEllipse);

    // Goo metaball nodes
    this.coreCircle = el("circle", { fill: "url(#trolly-body-grad)", r: 34 });
    this.layerGoo.appendChild(this.coreCircle);

    this.dragCircle = el("circle", { fill: "url(#trolly-body-grad)", r: 0 });
    this.layerGoo.appendChild(this.dragCircle);

    for (let i = 0; i < satelliteCount; i++) {
      const c = el("circle", { fill: "url(#trolly-body-grad)", r: 20 });
      this.satCircles.push(c);
      this.layerGoo.appendChild(c);
    }

    // Crisp unfiltered face above the goo filter
    this.faceGroup = el("g");
    this.highlightEllipse = el("ellipse", {
      cx: -12,
      cy: -16,
      rx: 11,
      ry: 5.5,
      fill: "rgba(255, 255, 255, 0.36)",
      transform: "rotate(-22 -12 -16)",
    });

    this.leftSclera = el("ellipse", { cx: -12, cy: -3, rx: 7.5, ry: 8.5, fill: "#ffffff" });
    this.rightSclera = el("ellipse", { cx: 12, cy: -3, rx: 7.5, ry: 8.5, fill: "#ffffff" });
    this.leftPupil = el("circle", { cx: -12, cy: -3, r: 4.1, fill: "#0f172a" });
    this.rightPupil = el("circle", { cx: 12, cy: -3, r: 4.1, fill: "#0f172a" });
    this.leftGlint = el("circle", { cx: -13.5, cy: -5, r: 1.5, fill: "#ffffff" });
    this.rightGlint = el("circle", { cx: 10.5, cy: -5, r: 1.5, fill: "#ffffff" });

    this.happyArcs = el("path", {
      d: "M -18 -2 Q -12 -10 -6 -2 M 6 -2 Q 12 -10 18 -2",
      fill: "none",
      stroke: "#0f172a",
      "stroke-width": 3,
      "stroke-linecap": "round",
      opacity: 0,
    });
    this.sleepArcs = el("path", {
      d: "M -18 -1 Q -12 4 -6 -1 M 6 -1 Q 12 4 18 -1",
      fill: "none",
      stroke: "#0f172a",
      "stroke-width": 2.6,
      "stroke-linecap": "round",
      opacity: 0,
    });
    this.mouthPath = el("path", {
      d: "M -5 9 Q 0 13 5 9",
      fill: "none",
      stroke: "#0f172a",
      "stroke-width": 2.4,
      "stroke-linecap": "round",
      opacity: 0.78,
    });

    this.faceGroup.append(
      this.highlightEllipse,
      this.leftSclera,
      this.rightSclera,
      this.leftPupil,
      this.rightPupil,
      this.leftGlint,
      this.rightGlint,
      this.happyArcs,
      this.sleepArcs,
      this.mouthPath,
    );
    this.layerFace.appendChild(this.faceGroup);

    // Floating Zzz sleep bubbles
    for (let i = 0; i < 3; i++) {
      const z = el("text", {
        fill: "#e0e7ff",
        stroke: "#1e1b4b",
        "stroke-width": 2.5,
        "paint-order": "stroke",
        "font-family": "system-ui, -apple-system, sans-serif",
        "font-weight": 800,
        "font-size": 14 + i * 3,
        opacity: 0,
      });
      z.textContent = "Z";
      this.zzzTexts.push(z);
      this.layerFx.appendChild(z);
    }
  }

  public resize(bounds: ViewportBounds): void {
    this.svg.setAttribute("viewBox", `0 0 ${bounds.width} ${bounds.height}`);
    this.svg.setAttribute("width", String(bounds.width));
    this.svg.setAttribute("height", String(bounds.height));
  }

  public render(
    phys: BlobPhysicsSnapshot,
    directive: BehaviorDirective,
    palette: RenderPalette,
    cursor: CursorSample | null,
    dt: number,
  ): void {
    // 1. Update smooth color-mood gradient.
    this.stopLight.setAttribute("stop-color", palette.light);
    this.stopMid.setAttribute("stop-color", palette.mid);
    this.stopDark.setAttribute("stop-color", palette.dark);

    // 2. Contact shadow under floor / window ledge perch.
    if (phys.contact === "floor" || phys.contact === "ledge") {
      const rx = (34 + directive.sleepFactor * 16) * phys.squashX;
      this.shadowEllipse.setAttribute("cx", phys.core.x.toFixed(1));
      this.shadowEllipse.setAttribute("cy", (phys.core.y + phys.core.radius - 1).toFixed(1));
      this.shadowEllipse.setAttribute("rx", rx.toFixed(1));
      this.shadowEllipse.setAttribute("ry", (6.5 - directive.sleepFactor * 1.5).toFixed(1));
      this.shadowEllipse.setAttribute("opacity", "0.9");
    } else {
      this.shadowEllipse.setAttribute("opacity", "0");
    }

    // 3. Core + satellite metaball circles.
    const coreR = phys.core.radius * (1 - directive.sleepFactor * 0.08);
    this.coreCircle.setAttribute("cx", phys.core.x.toFixed(1));
    this.coreCircle.setAttribute("cy", phys.core.y.toFixed(1));
    this.coreCircle.setAttribute("r", coreR.toFixed(1));

    if (phys.isDragging && phys.dragPoint) {
      const midX = (phys.core.x + phys.dragPoint.x) * 0.5;
      const midY = (phys.core.y + phys.dragPoint.y) * 0.5;
      this.dragCircle.setAttribute("cx", midX.toFixed(1));
      this.dragCircle.setAttribute("cy", midY.toFixed(1));
      this.dragCircle.setAttribute("r", "16");
    } else {
      this.dragCircle.setAttribute("r", "0");
    }

    for (let i = 0; i < this.satCircles.length; i++) {
      const node = phys.satellites[i];
      const c = this.satCircles[i];
      if (!node) continue;
      c.setAttribute("cx", node.x.toFixed(1));
      c.setAttribute("cy", node.y.toFixed(1));
      c.setAttribute("r", node.radius.toFixed(1));
    }

    // 4. Temporary split droplets inside the same goo filter so they merge & split seamlessly.
    const activeDropIds = new Set<number>();
    for (const d of phys.droplets) {
      activeDropIds.add(d.id);
      let c = this.dropletCircles.get(d.id);
      if (!c) {
        c = el("circle", { fill: "url(#trolly-body-grad)" });
        this.dropletCircles.set(d.id, c);
        this.layerGoo.appendChild(c);
      }
      c.setAttribute("cx", d.x.toFixed(1));
      c.setAttribute("cy", d.y.toFixed(1));
      c.setAttribute("r", d.radius.toFixed(1));
    }
    for (const [id, c] of this.dropletCircles) {
      if (!activeDropIds.has(id)) {
        c.remove();
        this.dropletCircles.delete(id);
      }
    }

    // 5. Fading slime trails (Mischief Mode).
    const activeTrailIds = new Set<number>();
    for (const m of phys.slimeMarks) {
      activeTrailIds.add(m.id);
      let c = this.trailCircles.get(m.id);
      if (!c) {
        c = el("circle", { fill: palette.mid });
        this.trailCircles.set(m.id, c);
        this.layerTrails.appendChild(c);
      }
      c.setAttribute("cx", m.x.toFixed(1));
      c.setAttribute("cy", m.y.toFixed(1));
      c.setAttribute("r", m.radius.toFixed(1));
      c.setAttribute("fill", palette.mid);
      c.setAttribute("opacity", m.alpha.toFixed(2));
    }
    for (const [id, c] of this.trailCircles) {
      if (!activeTrailIds.has(id)) {
        c.remove();
        this.trailCircles.delete(id);
      }
    }

    // 6. Crisp unfiltered eyes & expressions above the goo layer.
    this.renderFace(phys, directive, cursor, dt);
  }

  private renderFace(
    phys: BlobPhysicsSnapshot,
    directive: BehaviorDirective,
    cursor: CursorSample | null,
    dt: number,
  ): void {
    // Organic blink timer.
    this.blinkTimer -= dt;
    if (this.blinkTimer <= 0) {
      this.blinkProgress = 1;
      this.blinkTimer = 2.4 + Math.abs(Math.sin(phys.time * 1.7)) * 3.2;
    }
    if (this.blinkProgress > 0) {
      this.blinkProgress = Math.max(0, this.blinkProgress - dt * 7.5);
    }

    const tilt = Math.max(-18, Math.min(18, phys.core.vx * 0.025));
    const faceOffsetY = directive.sleepFactor * 11;
    this.faceGroup.setAttribute(
      "transform",
      `translate(${phys.core.x.toFixed(1)}, ${(phys.core.y + faceOffsetY).toFixed(1)}) rotate(${tilt.toFixed(1)}) scale(${(0.95 + (phys.squashX - 1) * 0.35).toFixed(3)}, ${(0.95 + (phys.squashY - 1) * 0.35).toFixed(3)})`,
    );

    const expr = directive.expression;
    const eyesOpen = expr !== "happy" && expr !== "sleepy";
    const openOp = eyesOpen ? "1" : "0";
    this.leftSclera.setAttribute("opacity", openOp);
    this.rightSclera.setAttribute("opacity", openOp);
    this.leftPupil.setAttribute("opacity", openOp);
    this.rightPupil.setAttribute("opacity", openOp);
    this.leftGlint.setAttribute("opacity", openOp);
    this.rightGlint.setAttribute("opacity", openOp);

    this.happyArcs.setAttribute("opacity", expr === "happy" ? "1" : "0");
    this.sleepArcs.setAttribute("opacity", expr === "sleepy" ? "1" : "0");

    if (eyesOpen) {
      const blinkScale = 1 - Math.sin(this.blinkProgress * Math.PI) * 0.88;
      const baseRy = expr === "startled" || expr === "whee" ? 10.2 : 8.4;
      const baseRx = expr === "startled" ? 8.8 : 7.4;
      const ry = Math.max(1.2, baseRy * blinkScale);

      this.leftSclera.setAttribute("rx", baseRx.toFixed(1));
      this.leftSclera.setAttribute("ry", ry.toFixed(1));
      this.rightSclera.setAttribute("rx", baseRx.toFixed(1));
      this.rightSclera.setAttribute("ry", ry.toFixed(1));

      // Cursor tracking pupils.
      let lookX = 0;
      let lookY = 0;
      if (cursor) {
        const dx = cursor.x - phys.core.x;
        const dy = cursor.y - phys.core.y;
        const d = Math.hypot(dx, dy);
        if (d > 1) {
          const mag = Math.min(3.2, d / 42);
          lookX = (dx / d) * mag;
          lookY = (dy / d) * mag;
        }
      }

      const pupilR = expr === "startled" ? 2.6 : expr === "mischief" ? 3.8 : 4.1;
      this.leftPupil.setAttribute("cx", (-12 + lookX).toFixed(1));
      this.leftPupil.setAttribute("cy", (-3 + lookY).toFixed(1));
      this.leftPupil.setAttribute("r", pupilR.toFixed(1));

      this.rightPupil.setAttribute("cx", (12 + lookX).toFixed(1));
      this.rightPupil.setAttribute("cy", (-3 + lookY).toFixed(1));
      this.rightPupil.setAttribute("r", pupilR.toFixed(1));

      this.leftGlint.setAttribute("cx", (-13.3 + lookX * 0.65).toFixed(1));
      this.leftGlint.setAttribute("cy", (-5 + lookY * 0.65).toFixed(1));
      this.rightGlint.setAttribute("cx", (10.7 + lookX * 0.65).toFixed(1));
      this.rightGlint.setAttribute("cy", (-5 + lookY * 0.65).toFixed(1));
    }

    // Expressive mouth
    if (expr === "happy") {
      this.mouthPath.setAttribute("d", "M -7 7 Q 0 15 7 7");
    } else if (expr === "startled" || expr === "whee") {
      this.mouthPath.setAttribute("d", "M -3 10 A 3 3.5 0 1 0 3 10 A 3 3.5 0 1 0 -3 10");
    } else if (expr === "mischief") {
      this.mouthPath.setAttribute("d", "M -7 9 Q 1 14 8 6");
    } else if (expr === "sleepy") {
      this.mouthPath.setAttribute("d", "M -3 9 Q 0 11 3 9");
    } else {
      this.mouthPath.setAttribute("d", "M -5 9 Q 0 13 5 9");
    }

    // Floating Zzz bubbles during SLEEP_PUDDLE
    for (let i = 0; i < this.zzzTexts.length; i++) {
      const z = this.zzzTexts[i];
      if (directive.sleepFactor > 0.45) {
        const cycle = (phys.time * 0.42 + i / 3) % 1;
        const zx = phys.core.x + 18 + cycle * 26 + Math.sin(cycle * 6 + i) * 5;
        const zy = phys.core.y - 18 - cycle * 44;
        const alpha = Math.sin(cycle * Math.PI) * directive.sleepFactor;
        z.setAttribute("x", zx.toFixed(1));
        z.setAttribute("y", zy.toFixed(1));
        z.setAttribute("opacity", alpha.toFixed(2));
      } else {
        z.setAttribute("opacity", "0");
      }
    }
  }
}
