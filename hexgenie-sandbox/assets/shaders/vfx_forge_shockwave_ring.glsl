// Tier 1: Street Shockwave Slam — expanding seismic impact ring + cracked dust aura
uniform float uTime;
uniform vec2 uResolution;
uniform float uIntensity;
uniform vec2 uOrigin;
uniform float uProgress;
uniform vec3 uColor;
varying vec2 vUv;

float hash21(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

void main() {
  vec2 centered = vUv - uOrigin;
  float aspect = uResolution.x / max(1.0, uResolution.y);
  centered.x *= aspect;
  float dist = length(centered);
  float angle = atan(centered.y, centered.x);

  float radius = mix(0.06, 0.48, pow(max(0.0, clamp(uProgress, 0.0, 1.0)), 0.72));
  float thickness = mix(0.09, 0.025, uProgress);
  float ringDelta = (dist - radius) / max(0.004, thickness);
  float ring = exp(-(ringDelta * ringDelta));

  float radialSpikes = 0.65 + 0.35 * sin(angle * 18.0 + uTime * 7.0);
  float grit = hash21(floor(vUv * 64.0 + uTime * 3.0));
  float innerGlow = (1.0 - smoothstep(0.0, max(0.001, radius), dist)) * (1.0 - uProgress) * 0.45;

  float fade = smoothstep(0.0, 0.08, uProgress) * (1.0 - smoothstep(0.7, 1.0, uProgress));
  float alpha = clamp((ring * radialSpikes + innerGlow) * fade * uIntensity, 0.0, 1.0);
  vec3 core = mix(uColor, vec3(1.0, 0.96, 0.84), ring * 0.75 + grit * 0.12);

  gl_FragColor = vec4(core * (1.1 + ring * 0.9), alpha);
}
