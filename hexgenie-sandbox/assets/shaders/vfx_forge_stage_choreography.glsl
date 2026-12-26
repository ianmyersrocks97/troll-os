// Truly Data-Driven Multi-Stage Choreography Overlay Shader
// Stage weights uStageAura / uStageConstruct / uStageSlash are driven directly
// from StageChoreographyRenderer's active stage timeline (never hardcoded to 3 stages).
uniform float uTime;
uniform vec2 uResolution;
uniform float uIntensity;
uniform vec2 uOrigin;
uniform float uProgress;
uniform vec3 uColor;
uniform float uStageAura;
uniform float uStageConstruct;
uniform float uStageSlash;
uniform float uStageBeam;
uniform float uStageBurst;
varying vec2 vUv;

float hash21(vec2 p) {
  p = fract(p * vec2(234.34, 435.345));
  p += dot(p, p + 34.23);
  return fract(p.x * p.y);
}

float slashArc(vec2 p, float angle, float offset, float width) {
  float c = cos(angle);
  float s = sin(angle);
  vec2 q = vec2(p.x * c - p.y * s, p.x * s + p.y * c);
  float d = (q.y - offset) / max(0.002, width);
  float mask = 1.0 - smoothstep(0.08, 0.56, abs(q.x));
  return exp(-(d * d)) * mask;
}

void main() {
  vec2 p = vUv - uOrigin;
  float aspect = uResolution.x / max(1.0, uResolution.y);
  p.x *= aspect;

  float dist = length(p);
  float angle = atan(p.y, p.x);
  float env = smoothstep(0.0, 0.06, uProgress) * (1.0 - smoothstep(0.90, 1.0, uProgress));

  // Orbiting summon aura
  float rDelta = (dist - mix(0.14, 0.34, clamp(uProgress * 1.8, 0.0, 1.0))) / 0.055;
  float aura = exp(-(rDelta * rDelta)) * (0.55 + 0.45 * sin(angle * 10.0 - uTime * 9.0)) * uStageAura;

  // Construct elevation glow
  float lx = (p.x + 0.32) / 0.14;
  float rx = (p.x - 0.32) / 0.14;
  float flanks = (exp(-(lx * lx)) + exp(-(rx * rx))) * (0.5 + 0.5 * sin(p.x * 56.0 + uTime * 4.0));
  float constructsGlow = flanks * (1.0 - smoothstep(0.0, 0.46, abs(p.y))) * uStageConstruct * 0.85;

  // Directional slash arcs & swarm motes (ONLY when uStageSlash > 0)
  float sl1 = slashArc(p, 0.52, sin(uTime * 11.0) * 0.12, 0.011);
  float sl2 = slashArc(p, -0.68, cos(uTime * 13.0) * 0.14, 0.010);
  float sl3 = slashArc(p, 0.14, sin(uTime * 17.0 + 1.4) * 0.16, 0.009);
  float sl4 = slashArc(p, -0.22, cos(uTime * 19.0 + 2.1) * 0.10, 0.009);
  float slashes = (sl1 + sl2 + sl3 + sl4) * uStageSlash;

  vec2 flowUv = vUv * vec2(24.0, 14.0) + vec2(-uTime * 4.5, sin(vUv.x * 9.0 + uTime * 3.0) * 1.2);
  vec2 cellUv = fract(flowUv) - 0.5;
  float moteDot = 1.0 - smoothstep(0.06, 0.30, length(cellUv));
  float motes = step(0.84, hash21(floor(flowUv))) * moteDot * (1.0 - smoothstep(0.04, 0.65, dist)) * uStageSlash;

  // Channeled beam core band (ONLY when uStageBeam > 0)
  float bDelta = p.y / 0.085;
  float beam = exp(-(bDelta * bDelta)) * (1.0 - smoothstep(0.0, 0.65, abs(p.x))) * uStageBeam;

  // Expanding radial burst ring (ONLY when uStageBurst > 0)
  float burstDelta = (dist - mix(0.08, 0.52, fract(uProgress * 1.5))) / 0.045;
  float burst = exp(-(burstDelta * burstDelta)) * uStageBurst;

  vec3 highlight = mix(uColor, vec3(1.0, 0.96, 0.98), 0.72);
  vec3 metalTint = mix(uColor, vec3(0.92, 0.96, 1.0), 0.55);

  vec3 col = uColor * (aura * 1.1 + motes * 1.2 + beam * 1.25 + burst * 1.15)
    + metalTint * constructsGlow
    + highlight * (slashes * 1.35 + beam * 0.65 + burst * 0.45);

  float alpha = clamp(
    (aura * 0.65 + constructsGlow * 0.5 + slashes * 0.88 + motes * 0.6 + beam * 0.85 + burst * 0.8) * env * uIntensity,
    0.0,
    1.0
  );

  gl_FragColor = vec4(col, alpha);
}
