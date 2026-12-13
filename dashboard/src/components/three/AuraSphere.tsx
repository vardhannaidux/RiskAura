import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";

/**
 * The "aura": ~2,400 particles on a sphere that breathe and ripple; `energy` (0..1, e.g. live decision rate)
 * makes the ripples stronger and faster, and `alert` (0..1, flagged share) shifts the colour towards rose.
 */
export default function AuraSphere({ energy = 0.2, alert = 0 }: { energy?: number; alert?: number }) {
  const N = 2400;
  const points = useRef<THREE.Points>(null);
  const { base, colors } = useMemo(() => {
    const base = new Float32Array(N * 3);
    const colors = new Float32Array(N * 3);
    const violet = new THREE.Color("#8b5cf6"), cyan = new THREE.Color("#22d3ee"), teal = new THREE.Color("#2dd4bf");
    const golden = Math.PI * (3 - Math.sqrt(5));
    for (let i = 0; i < N; i++) {
      const y = 1 - (i / (N - 1)) * 2;
      const r = Math.sqrt(1 - y * y);
      const th = golden * i;
      base.set([Math.cos(th) * r * 1.5, y * 1.5, Math.sin(th) * r * 1.5], i * 3);
      const c = violet.clone().lerp(cyan, (y + 1) / 2).lerp(teal, Math.max(0, Math.sin(th)) * 0.3);
      colors.set([c.r, c.g, c.b], i * 3);
    }
    return { base, colors };
  }, []);
  const positions = useMemo(() => base.slice(), [base]);
  const rose = useMemo(() => new THREE.Color("#fb7185"), []);
  const live = useRef({ energy, alert });
  live.current = { energy, alert };

  useFrame(({ clock }) => {
    const p = points.current;
    if (!p) return;
    const t = clock.elapsedTime;
    const e = 0.04 + live.current.energy * 0.12;
    const speed = 0.8 + live.current.energy * 1.8;
    const pos = p.geometry.attributes.position.array as Float32Array;
    for (let i = 0; i < N; i++) {
      const bx = base[i * 3], by = base[i * 3 + 1], bz = base[i * 3 + 2];
      const w = 1 + e * Math.sin(t * speed + by * 3.1 + bx * 1.7) + e * 0.6 * Math.sin(t * 0.7 * speed + bz * 4.3);
      pos[i * 3] = bx * w; pos[i * 3 + 1] = by * w; pos[i * 3 + 2] = bz * w;
    }
    p.geometry.attributes.position.needsUpdate = true;
    p.rotation.y = t * 0.08;
    p.rotation.x = Math.sin(t * 0.1) * 0.15;
    const mat = p.material as THREE.PointsMaterial;
    mat.color.setRGB(1, 1, 1).lerp(rose, Math.min(0.7, live.current.alert));
  });

  return (
    <>
      <points ref={points}>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[positions, 3]} />
          <bufferAttribute attach="attributes-color" args={[colors, 3]} />
        </bufferGeometry>
        <pointsMaterial size={0.035} vertexColors transparent opacity={0.95} sizeAttenuation blending={THREE.AdditiveBlending} depthWrite={false} />
      </points>
      <mesh>
        <sphereGeometry args={[1.05, 32, 32]} />
        <meshBasicMaterial color="#4c1d95" transparent opacity={0.12} blending={THREE.AdditiveBlending} depthWrite={false} />
      </mesh>
      <mesh scale={1.35}>
        <sphereGeometry args={[1.05, 32, 32]} />
        <meshBasicMaterial color="#22d3ee" transparent opacity={0.05} side={THREE.BackSide} blending={THREE.AdditiveBlending} depthWrite={false} />
      </mesh>
    </>
  );
}
