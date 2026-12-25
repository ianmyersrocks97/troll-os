// Tier 2: Elemental Fireball — turbulent plasma orb + ember corona
uniform float uTime;
uniform vec2 uResolution;
uniform float uIntensity;
uniform vec2 uOrigin;
uniform float uProgress;
uniform vec3 uColor;
varying vec2 vUv;

float hash(vec2 p) {
  return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
}

float noise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(
    mix(hash(i + vec2(0.0, 0.0)), hash(i + vec2(1.0, 0.0)), u.x),
    mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x),
    u.y
  );
}

float fbm(vec2 p) {
  float value = 0.0;
  float amp = 0.5;
  for (int i = 0; i < 4; i++) {
    value += amp * noise(p);
    p = p * 2.05 + vec2(1.7, 9.2);
    amp *= 0.5;
  }
  return value;
}

void main() {
  vec2 p = vUv - uOrigin;
  float aspect = uResolution.x / max(1.0, uResolution.y);
  p.x *= aspect;
  float d = length(p);

  float turb = fbm(p * 6.5 - vec2(uTime * 3.8, uTime * 2.2));
  float coreRadius = mix(0.11, 0.22, sin(clamp(uProgress, 0.0, 1.0) * 3.14159));
  float fireball = 1.0 - smoothstep(0.0, coreRadius + 0.14, d - (turb - 0.5) * 0.14);
  float hotCore = 1.0 - smoothstep(0.0, max(0.001, coreRadius * 0.65), d);

  float fade = smoothstep(0.0, 0.12, uProgress) * (1.0 - smoothstep(0.78, 1.0, uProgress));
  vec3 ember = mix(uColor, vec3(1.0, 0.85, 0.28), clamp(turb * 1.2, 0.0, 1.0));
  vec3 col = mix(ember, vec3(1.0, 0.98, 0.92), hotCore);

  float alpha = clamp((fireball * 0.9 + hotCore * 0.6) * fade * uIntensity, 0.0, 1.0);
  gl_FragColor = vec4(col * (1.15 + hotCore * 1.2), alpha);
}
