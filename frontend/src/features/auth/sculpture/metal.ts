import { Color, MeshPhysicalMaterial, Vector3 } from "three";

/** Shared by every metal surface, so the whole sculpture flows on one clock. */
interface MetalClock {
  value: number;
}

/** Gradient noise and the bands of metal: bands of a noise field that is bent by another one. */
const NOISE = /* glsl */ `
uniform float uTime;
uniform float uSeed;
vec3 metalHash(vec3 p) {
  p = vec3(dot(p, vec3(127.1, 311.7, 74.7)), dot(p, vec3(269.5, 183.3, 246.1)), dot(p, vec3(113.5, 271.9, 124.6)));
  return -1.0 + 2.0 * fract(sin(p) * 43758.5453123);
}
float metalNoise(vec3 p) {
  vec3 i = floor(p);
  vec3 f = fract(p);
  vec3 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  return mix(
    mix(mix(dot(metalHash(i), f),
            dot(metalHash(i + vec3(1, 0, 0)), f - vec3(1, 0, 0)), u.x),
        mix(dot(metalHash(i + vec3(0, 1, 0)), f - vec3(0, 1, 0)),
            dot(metalHash(i + vec3(1, 1, 0)), f - vec3(1, 1, 0)), u.x), u.y),
    mix(mix(dot(metalHash(i + vec3(0, 0, 1)), f - vec3(0, 0, 1)),
            dot(metalHash(i + vec3(1, 0, 1)), f - vec3(1, 0, 1)), u.x),
        mix(dot(metalHash(i + vec3(0, 1, 1)), f - vec3(0, 1, 1)),
            dot(metalHash(i + vec3(1, 1, 1)), f - vec3(1, 1, 1)), u.x), u.y), u.z);
}
`;

const VERTEX_HEAD = /* glsl */ `
${NOISE}
uniform float uSwell;
varying vec3 vMetal;
vec3 swell(vec3 n) {
  vec3 q = n * 1.25 + uSeed + vec3(0.0, uTime * 0.07, uTime * 0.05);
  float d = metalNoise(q) + 0.55 * metalNoise(q * 2.4 + 4.0);
  return n * (1.0 + uSwell * d);
}
`;

/** The blob: a unit sphere pushed along its normals, with normals rebuilt from two neighbours. */
const SWELL_NORMAL = /* glsl */ `
vec3 metalDir = normalize(position);
vec3 metalT = normalize(cross(metalDir, abs(metalDir.y) < 0.9 ? vec3(0, 1, 0) : vec3(1, 0, 0)));
vec3 metalB = cross(metalDir, metalT);
vec3 metalP = swell(metalDir);
vec3 metalU = swell(normalize(metalDir + metalT * 0.012));
vec3 metalV = swell(normalize(metalDir + metalB * 0.012));
vec3 objectNormal = normalize(cross(metalU - metalP, metalV - metalP));
vMetal = metalDir;
`;

/** The ring: pattern space follows the tube, so the streaks run along it and meet at the seam. */
const RING_NORMAL = /* glsl */ `
vec3 objectNormal = vec3(normal);
float ringU = uv.x * 6.2831853;
float ringV = uv.y * 6.2831853 + ringU;
vMetal = vec3(cos(ringV) * 0.62, sin(ringV) * 0.62, 0.0) + vec3(sin(ringU), cos(ringU), sin(ringU)) * 0.42;
`;

const FRAGMENT_HEAD = /* glsl */ `
${NOISE}
uniform float uBands;
uniform vec3 uFlow;
uniform vec3 uDeep;
uniform vec3 uGold;
uniform vec3 uPale;
uniform vec3 uWarm;
varying vec3 vMetal;
vec3 metal(vec3 p) {
  p += uSeed;
  float t = uTime * 0.04;
  vec3 bend = vec3(metalNoise(p * 1.1 + t), metalNoise(p * 1.1 + 5.2 - t), metalNoise(p * 1.1 + 9.7));
  // A steady slope through the noise keeps the bands flowing instead of closing into rings.
  float field = dot(p, uFlow) + 0.8 * metalNoise(p * 0.8 + bend * 1.5);
  float phase = field * uBands + bend.x * 2.4;
  float wave = 0.5 + 0.5 * sin(phase);
  float vein = 0.5 + 0.5 * sin(phase * 3.0 + bend.y * 3.0);
  // Bands thinner than a few pixels melt into their average instead of shimmering.
  float blur = smoothstep(0.35, 1.6, fwidth(phase));
  vec3 c = mix(uDeep, uGold, smoothstep(0.02, 0.34, wave));
  c = mix(c, uPale, smoothstep(0.46, 0.76, wave));
  c = mix(c, uWarm, smoothstep(0.84, 0.98, wave));
  c = mix(c, uDeep, 0.3 * smoothstep(0.9, 0.99, vein));
  return mix(c, mix(uGold, uWarm, 0.5) * 0.8, blur);
}
`;

/** The four colours of the metal, read from the theme's tokens in styles/index.css. */
const TONES = { uDeep: "deep", uGold: "gold", uPale: "pale", uWarm: "warm" } as const;
type Tones = Record<keyof typeof TONES, { value: Color }>;

/**
 * Polished liquid metal: gold and pale bands over a dark base. It is three's physical material
 * with the pattern added, so the studio lights and reflections work as usual.
 */
function createSurface(
  shape: "blob" | "ring",
  { bands, seed, swell = 0 }: { bands: number; seed: number; swell?: number },
  clock: MetalClock,
  tones: Tones,
): MeshPhysicalMaterial {
  const material = new MeshPhysicalMaterial({
    roughness: 0.26,
    metalness: 0.62,
    clearcoat: 0.7,
    clearcoatRoughness: 0.12,
  });
  material.defines = { ...material.defines, USE_UV: "" };
  material.customProgramCacheKey = () => `metal-${shape}`;
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, {
      uTime: clock,
      uSeed: { value: seed },
      uSwell: { value: swell },
      uBands: { value: bands },
      uFlow: { value: shape === "ring" ? new Vector3(0.5, 0.2, 0) : new Vector3(0.62, 0.22, 0.3) },
      ...tones,
    });
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", `#include <common>\n${VERTEX_HEAD}`)
      .replace("#include <beginnormal_vertex>", shape === "blob" ? SWELL_NORMAL : RING_NORMAL);
    if (shape === "blob") {
      shader.vertexShader = shader.vertexShader.replace(
        "#include <begin_vertex>",
        "vec3 transformed = metalP;",
      );
    }
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", `#include <common>\n${FRAGMENT_HEAD}`)
      .replace(
        "#include <color_fragment>",
        "#include <color_fragment>\ndiffuseColor.rgb = metal(vMetal);",
      );
  };
  return material;
}

/** The materials of the sculpture, with the one clock and the one set of colours they share. */
export function createMetal<Orb extends { seed: number }>(orbList: readonly Orb[]) {
  const clock: MetalClock = { value: 0 };
  const tones: Tones = {
    uDeep: { value: new Color() },
    uGold: { value: new Color() },
    uPale: { value: new Color() },
    uWarm: { value: new Color() },
  };
  const body = createSurface("blob", { bands: 11, seed: 1.7, swell: 0.15 }, clock, tones);
  const ring = createSurface("ring", { bands: 7, seed: 5.3 }, clock, tones);
  const orbs = orbList.map((orb) => ({
    orb,
    material: createSurface("blob", { bands: 4, seed: orb.seed }, clock, tones),
  }));
  return {
    body,
    ring,
    orbs,
    /** Takes the colours of the theme on screen; nothing has to be compiled again. */
    paint() {
      const style = getComputedStyle(document.documentElement);
      for (const key of Object.keys(TONES) as (keyof typeof TONES)[]) {
        tones[key].value.set(style.getPropertyValue(`--metal-${TONES[key]}`).trim());
      }
    },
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
