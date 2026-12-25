// Tier 3: Cosmic Flight Dash — supersonic star-burst warp & mach rings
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

  float rays = pow(max(0.0, abs(cos(angle * 8.0 + uTime * 5.0))), 6.0) * (1.0 - smoothstep(0.04, 0.55, d));
  float m1 = (d - fract(uProgress * 2.2) * 0.45) / 0.025;
  float m2 = (d - fract(uProgress * 2.2 + 0.5) * 0.45) / 0.032;
  float machRing1 = exp(-(m1 * m1));
  float machRing2 = exp(-(m2 * m2));
  float core = 1.0 - smoothstep(0.0, 0.18, d);

  float fade = smoothstep(0.0, 0.1, uProgress) * (1.0 - smoothstep(0.75, 1.0, uProgress));
  float field = (rays * 0.85 + (machRing1 + machRing2) * 0.65 + core) * fade;

  vec3 col = mix(uColor, vec3(0.88, 0.97, 1.0), clamp(core + machRing1 * 0.5, 0.0, 1.0));
  float alpha = clamp(field * uIntensity, 0.0, 1.0);

  gl_FragColor = vec4(col * (1.2 + core * 1.1), alpha);
}
