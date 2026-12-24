import { Environment, Float, Lightformer } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useRef, useState } from "react";
import { NeutralToneMapping, type Group, type Mesh } from "three";

import { createMarbles } from "@/features/auth/sculpture/marble";

/** The three small spheres: position, radius, seed of the pattern. */
const ORBS = [
  { position: [-1.62, 1.12, 0.2], radius: 0.24, seed: 3.1 },
  { position: [1.78, -0.42, 0.5], radius: 0.3, seed: 7.4 },
  { position: [-1.5, -1.42, 0.7], radius: 0.4, seed: 11.8 },
] as const;

/** Soft boxes around the object. They are drawn once into the reflection map, nothing is downloaded. */
function Studio() {
  return (
    <>
      <Environment resolution={256} frames={1}>
        <color attach="background" args={["#4a4f8c"]} />
        <Lightformer form="rect" intensity={9} position={[-3, 4, 3]} scale={[5, 2.4, 1]} />
        <Lightformer form="rect" intensity={6} position={[4, 1.5, 2]} scale={[1, 5, 1]} />
        <Lightformer
          form="rect"
          intensity={5}
          color="#a8d5e3"
          position={[3, -3, -2]}
          scale={[4, 2, 1]}
        />
        <Lightformer
          form="circle"
          intensity={4}
          color="#ff78ac"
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

function Marbles() {
  const [marble] = useState(() => createMarbles(ORBS));
  const body = useRef<Mesh>(null);
  const ring = useRef<Group>(null);
  const hoop = useRef<Mesh>(null);

  useEffect(
    () => () => {
      marble.dispose();
    },
    [marble],
  );

  useFrame((_, delta) => {
    // A tab that was in the background comes back where it left off, without a jump.
    const step = Math.min(delta, 1 / 20);
    const time = marble.advance(step);
    if (body.current) body.current.rotation.y += step * 0.12;
    if (hoop.current) hoop.current.rotation.z += step * 0.1;
    if (ring.current) {
      ring.current.rotation.x = 1.02 + Math.sin(time * 0.28) * 0.07;
      ring.current.rotation.y = 0.72 + Math.sin(time * 0.21) * 0.1;
    }
  });

  return (
    <Float speed={1.1} rotationIntensity={0.18} floatIntensity={0.35}>
      <mesh ref={body} material={marble.body} receiveShadow scale={1.16}>
        <sphereGeometry args={[1, 192, 144]} />
      </mesh>
      <group ref={ring} rotation={[1.02, 0.72, 0]}>
        <mesh ref={hoop} material={marble.ring} castShadow>
          <torusGeometry args={[1.78, 0.2, 48, 220]} />
        </mesh>
      </group>
      {marble.orbs.map(({ orb, material }) => (
        <Float key={orb.seed} speed={1.4} rotationIntensity={0.8} floatIntensity={0.5}>
          <mesh position={orb.position} scale={orb.radius} material={material}>
            <sphereGeometry args={[1, 64, 48]} />
          </mesh>
        </Float>
      ))}
    </Float>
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
 * The sign-in sculpture: a slow liquid-marble form, a tilted ring crossing it and three small
 * spheres. Loaded on demand by SculptureScene; it draws only while it is `active`.
 */
export default function Sculpture({
  active,
  onReady,
  onLost,
}: {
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
      dpr={[1, 1.75]}
      frameloop={compiled && active ? "always" : "never"}
      camera={{ position: [0, 0, 9], fov: 31 }}
      gl={{ alpha: true, antialias: true, toneMapping: NeutralToneMapping }}
      onCreated={({ gl }) => {
        gl.domElement.addEventListener("webglcontextlost", onLost);
      }}
    >
      <Studio />
      <Marbles />
      <Prepare onCompiled={markCompiled} />
      <FirstFrame onReady={onReady} />
    </Canvas>
  );
}
