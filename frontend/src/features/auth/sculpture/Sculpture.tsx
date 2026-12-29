import { Environment, Float, Lightformer } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { NeutralToneMapping, type Group, type Mesh } from "three";

import { createMetal } from "@/features/auth/sculpture/metal";
import type { Theme } from "@/lib/theme";

/** The three small spheres: position, radius, seed of the pattern. */
const ORBS = [
  { position: [-1.62, 1.12, 0.2], radius: 0.24, seed: 3.1 },
  { position: [1.78, -0.42, 0.5], radius: 0.3, seed: 7.4 },
  { position: [-1.5, -1.42, 0.7], radius: 0.4, seed: 11.8 },
] as const;

/**
 * Soft boxes around the object. They are drawn into the reflection map once per theme; nothing
 * is downloaded. The room is brighter in the light theme.
 */
function Studio({ theme }: { theme: Theme }) {
  const room = theme === "dark" ? 0.3 : 0.6;
  return (
    <>
      <Environment key={theme} resolution={256} frames={1}>
        <color attach="background" args={[room, room * 0.88, room * 0.7]} />
        <Lightformer
          form="rect"
          color="blanchedalmond"
          intensity={9}
          position={[-3, 4, 3]}
          scale={[5, 2.4, 1]}
        />
        <Lightformer
          form="rect"
          color="blanchedalmond"
          intensity={7}
          position={[4, 1.5, 2]}
          scale={[1, 5, 1]}
        />
        <Lightformer
          form="rect"
          color="blanchedalmond"
          intensity={4}
          position={[3, -3, -2]}
          scale={[4, 2, 1]}
        />
        <Lightformer
          form="circle"
          color="blanchedalmond"
          intensity={4}
          position={[-4, -2, 1]}
          scale={2.4}
        />
      </Environment>
      <directionalLight
        castShadow
        position={[-3, 5, 5]}
        intensity={2.6}
        shadow-mapSize={[1024, 1024]}
        shadow-radius={8}
        shadow-normalBias={0.05}
        shadow-camera-left={-3}
        shadow-camera-right={3}
        shadow-camera-top={3}
        shadow-camera-bottom={-3}
      />
    </>
  );
}

function Metal({ theme }: { theme: Theme }) {
  const [metal] = useState(() => createMetal(ORBS));
  const tilt = useRef<Group>(null);
  const pointer = useRef({ x: 0, y: 0 });
  const body = useRef<Mesh>(null);
  const ring = useRef<Group>(null);
  const hoop = useRef<Mesh>(null);

  useEffect(
    () => () => {
      metal.dispose();
    },
    [metal],
  );

  useLayoutEffect(() => {
    metal.paint();
  }, [metal, theme]);

  // The canvas lets clicks through, so the pointer is followed across the whole page.
  useEffect(() => {
    const moved = (event: PointerEvent) => {
      pointer.current.x = (event.clientX / window.innerWidth) * 2 - 1;
      pointer.current.y = (event.clientY / window.innerHeight) * 2 - 1;
    };
    window.addEventListener("pointermove", moved);
    return () => {
      window.removeEventListener("pointermove", moved);
    };
  }, []);

  useFrame((_, delta) => {
    // A tab that was in the background comes back where it left off, without a jump.
    const step = Math.min(delta, 1 / 20);
    const time = metal.advance(step);
    if (body.current) body.current.rotation.y += step * 0.12;
    if (tilt.current) {
      // Leans a little towards the pointer, and takes its time.
      const ease = 1 - Math.exp(-step * 3);
      tilt.current.rotation.x += (pointer.current.y * 0.16 - tilt.current.rotation.x) * ease;
      tilt.current.rotation.y += (pointer.current.x * 0.22 - tilt.current.rotation.y) * ease;
    }
    if (hoop.current) hoop.current.rotation.z += step * 0.1;
    if (ring.current) {
      ring.current.rotation.x = 1.02 + Math.sin(time * 0.28) * 0.07;
      ring.current.rotation.y = 0.72 + Math.sin(time * 0.21) * 0.1;
    }
  });

  return (
    <group ref={tilt}>
      <Float speed={1.1} rotationIntensity={0.18} floatIntensity={0.35}>
        <mesh ref={body} material={metal.body} receiveShadow scale={1.16}>
          <sphereGeometry args={[1, 192, 144]} />
        </mesh>
        <group ref={ring} rotation={[1.02, 0.72, 0]}>
          <mesh ref={hoop} material={metal.ring} castShadow>
            <torusGeometry args={[1.78, 0.2, 48, 220]} />
          </mesh>
        </group>
        {metal.orbs.map(({ orb, material }) => (
          <Float key={orb.seed} speed={1.4} rotationIntensity={0.8} floatIntensity={0.5}>
            <mesh position={orb.position} scale={orb.radius} material={material}>
              <sphereGeometry args={[1, 64, 48]} />
            </mesh>
          </Float>
        ))}
      </Float>
    </group>
  );
}

/** Compiles the shaders off the main thread where the browser can, then reports. */
function Prepare({ onCompiled }: { onCompiled: () => void }) {
  const { gl, scene, camera } = useThree();
  useEffect(() => {
    let live = true;
    void gl.compileAsync(scene, camera).then(() => {
      if (live) onCompiled();
    });
    return () => {
      live = false;
    };
  }, [gl, scene, camera, onCompiled]);
  return null;
}

/** Tells the page once a finished frame is on screen, so the still image can fade out. */
function FirstFrame({ onReady }: { onReady: () => void }) {
  const frames = useRef(0);
  useFrame(() => {
    frames.current += 1;
    if (frames.current === 3) onReady();
  });
  return null;
}

/**
 * The sign-in sculpture: a slow liquid-metal form, a tilted ring crossing it and three small
 * spheres. Loaded on demand by SculptureScene; it draws only while it is `active`.
 */
export default function Sculpture({
  theme,
  active,
  onReady,
  onLost,
}: {
  theme: Theme;
  active: boolean;
  onReady: () => void;
  onLost: () => void;
}) {
  const [compiled, setCompiled] = useState(false);
  const [markCompiled] = useState(() => () => {
    setCompiled(true);
  });
  return (
    <Canvas
      shadows="percentage"
      dpr={[1, 1.5]}
      frameloop={compiled && active ? "always" : "never"}
      camera={{ position: [0, 0, 9], fov: 31 }}
      gl={{ alpha: true, antialias: true, toneMapping: NeutralToneMapping }}
      onCreated={({ gl }) => {
        gl.domElement.addEventListener("webglcontextlost", onLost);
      }}
    >
      <Studio theme={theme} />
      <Metal theme={theme} />
      <Prepare onCompiled={markCompiled} />
      <FirstFrame onReady={onReady} />
    </Canvas>
  );
}
