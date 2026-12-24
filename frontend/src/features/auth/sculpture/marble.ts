import { Color, MeshPhysicalMaterial, Vector3 } from "three";

/** Shared by every marbled surface, so the whole sculpture flows on one clock. */
interface MarbleClock {
  value: number;
}

/** Gradient noise and the marble itself: bands of a noise field that is bent by another one. */
const NOISE = /* glsl */ `
uniform float uTime;
uniform float uSeed;
vec3 marbleHash(vec3 p) {
  p = vec3(dot(p, vec3(127.1, 311.7, 74.7)), dot(p, vec3(269.5, 183.3, 246.1)), dot(p, vec3(113.5, 271.9, 124.6)));
  return -1.0 + 2.0 * fract(sin(p) * 43758.5453123);
}
float marbleNoise(vec3 p) {
  vec3 i = floor(p);
  vec3 f = fract(p);
  vec3 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  return mix(
    mix(mix(dot(marbleHash(i), f),
            dot(marbleHash(i + vec3(1, 0, 0)), f - vec3(1, 0, 0)), u.x),
        mix(dot(marbleHash(i + vec3(0, 1, 0)), f - vec3(0, 1, 0)),
            dot(marbleHash(i + vec3(1, 1, 0)), f - vec3(1, 1, 0)), u.x), u.y),
    mix(mix(dot(marbleHash(i + vec3(0, 0, 1)), f - vec3(0, 0, 1)),
            dot(marbleHash(i + vec3(1, 0, 1)), f - vec3(1, 0, 1)), u.x),
        mix(dot(marbleHash(i + vec3(0, 1, 1)), f - vec3(0, 1, 1)),
            dot(marbleHash(i + vec3(1, 1, 1)), f - vec3(1, 1, 1)), u.x), u.y), u.z);
}
`;

const VERTEX_HEAD = /* glsl */ `
${NOISE}
uniform float uSwell;
varying vec3 vMarble;
vec3 swell(vec3 n) {
  vec3 q = n * 1.25 + uSeed + vec3(0.0, uTime * 0.07, uTime * 0.05);
  float d = marbleNoise(q) + 0.38 * marbleNoise(q * 2.1 + 4.0);
  return n * (1.0 + uSwell * d);
}
`;

/** The blob: a unit sphere pushed along its normals, with normals rebuilt from two neighbours. */
const SWELL_NORMAL = /* glsl */ `
vec3 marbleDir = normalize(position);
vec3 marbleT = normalize(cross(marbleDir, abs(marbleDir.y) < 0.9 ? vec3(0, 1, 0) : vec3(1, 0, 0)));
vec3 marbleB = cross(marbleDir, marbleT);
vec3 marbleP = swell(marbleDir);
vec3 marbleU = swell(normalize(marbleDir + marbleT * 0.012));
vec3 marbleV = swell(normalize(marbleDir + marbleB * 0.012));
vec3 objectNormal = normalize(cross(marbleU - marbleP, marbleV - marbleP));
vMarble = marbleDir;
`;

/** The ring: pattern space follows the tube, so the streaks run along it and meet at the seam. */
const RING_NORMAL = /* glsl */ `
vec3 objectNormal = vec3(normal);
float ringU = uv.x * 6.2831853;
float ringV = uv.y * 6.2831853 + ringU;
vMarble = vec3(cos(ringV) * 0.62, sin(ringV) * 0.62, 0.0) + vec3(sin(ringU), cos(ringU), sin(ringU)) * 0.42;
`;

const FRAGMENT_HEAD = /* glsl */ `
${NOISE}
uniform float uBands;
uniform vec3 uFlow;
uniform vec3 uDeep;
uniform vec3 uPink;
uniform vec3 uTeal;
uniform vec3 uWhite;
varying vec3 vMarble;
vec3 marble(vec3 p) {
  p += uSeed;
  float t = uTime * 0.04;
  vec3 bend = vec3(marbleNoise(p * 1.1 + t), marbleNoise(p * 1.1 + 5.2 - t), marbleNoise(p * 1.1 + 9.7));
  // A steady slope through the noise keeps the bands flowing instead of closing into rings.
  float field = dot(p, uFlow) + 0.8 * marbleNoise(p * 0.8 + bend * 1.5);
  float phase = field * uBands + bend.x * 2.4;
  float wave = 0.5 + 0.5 * sin(phase);
  float vein = 0.5 + 0.5 * sin(phase * 3.0 + bend.y * 3.0);
  // Bands thinner than a few pixels melt into their average instead of shimmering.
  float blur = smoothstep(0.35, 1.6, fwidth(phase));
  vec3 c = mix(uDeep, uPink, smoothstep(0.2, 0.36, wave));
  c = mix(c, uWhite, smoothstep(0.62, 0.74, wave));
  c = mix(c, uTeal, smoothstep(0.82, 0.9, wave));
  c = mix(c, uDeep, 0.8 * smoothstep(0.965, 0.995, wave));
  c = mix(c, uDeep, 0.35 * smoothstep(0.9, 0.99, vein));
  return mix(c, mix(uPink, uTeal, 0.4) * 0.6, blur);
}
`;

/**
 * Polished liquid marble: pink, white and pale teal bands over dark blue under a clear,
 * slightly iridescent coat. It is three's physical material with the pattern added, so the
 * studio lights and reflections work as usual.
 */
function createMarble(
  shape: "blob" | "ring",
  { bands, seed, swell = 0 }: { bands: number; seed: number; swell?: number },
  clock: MarbleClock,
): MeshPhysicalMaterial {
  const material = new MeshPhysicalMaterial({
    roughness: 0.24,
    metalness: 0.12,
    clearcoat: 1,
    clearcoatRoughness: 0.06,
    iridescence: 0.7,
    iridescenceIOR: 1.35,
    iridescenceThicknessMinimum: 180,
    iridescenceThicknessMaximum: 420,
  });
  material.defines = { ...material.defines, USE_UV: "" };
  material.customProgramCacheKey = () => `marble-${shape}`;
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, {
      uTime: clock,
      uSeed: { value: seed },
      uSwell: { value: swell },
      uBands: { value: bands },
      uFlow: { value: shape === "ring" ? new Vector3(0.5, 0.2, 0) : new Vector3(0.62, 0.22, 0.3) },
      uDeep: { value: new Color("#111439") },
      uPink: { value: new Color("#ff78ac") },
      uTeal: { value: new Color("#a8d5e3") },
      uWhite: { value: new Color("#f8f8f9") },
    });
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", `#include <common>\n${VERTEX_HEAD}`)
      .replace("#include <beginnormal_vertex>", shape === "blob" ? SWELL_NORMAL : RING_NORMAL);
    if (shape === "blob") {
      shader.vertexShader = shader.vertexShader.replace(
        "#include <begin_vertex>",
        "vec3 transformed = marbleP;",
      );
    }
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", `#include <common>\n${FRAGMENT_HEAD}`)
      .replace(
        "#include <color_fragment>",
        "#include <color_fragment>\ndiffuseColor.rgb = marble(vMarble);",
      );
  };
  return material;
}

/** The materials of the sculpture and the one clock that moves them. */
export function createMarbles<Orb extends { seed: number }>(orbList: readonly Orb[]) {
  const clock: MarbleClock = { value: 0 };
  const body = createMarble("blob", { bands: 11, seed: 1.7, swell: 0.5 }, clock);
  const ring = createMarble("ring", { bands: 9, seed: 5.3 }, clock);
  const orbs = orbList.map((orb) => ({
    orb,
    material: createMarble("blob", { bands: 6, seed: orb.seed }, clock),
  }));
  return {
    body,
    ring,
    orbs,
    /** Moves the pattern on and returns the time so far, in seconds. */
    advance(step: number) {
      clock.value += step;
      return clock.value;
    },
    dispose() {
      [body, ring, ...orbs.map((o) => o.material)].forEach((material) => {
        material.dispose();
      });
    },
  };
}
