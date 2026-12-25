// Tier 4: Kaiju Dorsal Atomic Beam — Cherenkov singularity core & thermal wave distortion
uniform float uTime;
uniform vec2 uResolution;
uniform float uIntensity;
uniform vec2 uOrigin;
uniform float uProgress;
uniform vec3 uColor;
varying vec2 vUv;

void main() {
  vec2 p = vUv - uOrigin;
  float aspect = uResolution.x / max(1.0, uResolution.y);
  p.x *= aspect;

  float d = length(p);
  float angle = atan(p.y, p.x);

  // Singularity event-horizon pulse + Cherenkov beam envelope
  float charge = smoothstep(0.0, 0.25, uProgress);
  float release = smoothstep(0.22, 0.35, uProgress);
  float tailFade = 1.0 - smoothstep(0.82, 1.0, uProgress);

  float hDelta = (d - mix(0.24, 0.13, release)) / 0.035;
  float horizon = exp(-(hDelta * hDelta));
  float bDelta = p.y / mix(0.14, 0.075, release);
  float beamBand = exp(-(bDelta * bDelta)) * smoothstep(-0.1, 0.6, p.x) * release;
  float thermalWave = 0.5 + 0.5 * sin(d * 38.0 - uTime * 16.0 + sin(angle * 6.0) * 1.5);
  float corona = (1.0 - smoothstep(0.06, 0.48, d)) * thermalWave * 0.6;

  float energy = (horizon * 1.15 + beamBand * 1.35 + corona) * charge * tailFade;
  vec3 cherenkov = mix(uColor, vec3(0.45, 0.88, 1.0), clamp(beamBand * 0.7 + thermalWave * 0.25, 0.0, 1.0));
  vec3 whiteHot = mix(cherenkov, vec3(1.0, 0.96, 1.0), clamp(horizon * 0.8 + beamBand * 0.65, 0.0, 1.0));

  float alpha = clamp(energy * uIntensity, 0.0, 1.0);
  gl_FragColor = vec4(whiteHot * (1.25 + beamBand * 1.1), alpha);
}
