import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";

// Major UPI cities (real coordinates). Used for the decorative login globe only; no data is implied.
const CITIES: [string, number, number][] = [
  ["Mumbai", 19.076, 72.8777], ["Delhi", 28.6139, 77.209], ["Bengaluru", 12.9716, 77.5946], ["Hyderabad", 17.385, 78.4867],
  ["Chennai", 13.0827, 80.2707], ["Kolkata", 22.5726, 88.3639], ["Pune", 18.5204, 73.8567], ["Ahmedabad", 23.0225, 72.5714],
  ["Jaipur", 26.9124, 75.7873], ["Lucknow", 26.8467, 80.9462], ["Patna", 25.5941, 85.1376], ["Guwahati", 26.1445, 91.7362],
  ["Kochi", 9.9312, 76.2673], ["Bhopal", 23.2599, 77.4126], ["Chandigarh", 30.7333, 76.7794], ["Indore", 22.7196, 75.8577],
];
const R = 1.6;

export function latLon(lat: number, lon: number, r = R): THREE.Vector3 {
  const phi = THREE.MathUtils.degToRad(90 - lat);
  const theta = THREE.MathUtils.degToRad(lon + 180);
  return new THREE.Vector3(-r * Math.sin(phi) * Math.cos(theta), r * Math.cos(phi), r * Math.sin(phi) * Math.sin(theta));
}

function Arc({ from, to, color, speed, phase }: { from: THREE.Vector3; to: THREE.Vector3; color: string; speed: number; phase: number }) {
  const points = useMemo(() => {
    const mid = from.clone().add(to).multiplyScalar(0.5);
    mid.setLength(R + 0.06 + from.distanceTo(to) * 0.45);
    return new THREE.QuadraticBezierCurve3(from, mid, to).getPoints(48);
  }, [from, to]);
  const ref = useRef<{ material: { dashOffset: number } }>(null);
  useFrame((_, dt) => { if (ref.current) ref.current.material.dashOffset -= dt * speed; });
  return (
    <Line ref={ref as never} points={points} color={color} lineWidth={2.4} transparent opacity={0.95}
      dashed dashSize={0.12} gapSize={0.22} dashOffset={phase} toneMapped={false} />
  );
}

/** Night-side globe turned to India: graticule, glowing city points, payment arcs travelling between cities. */
export default function IndiaGlobe() {
  const group = useRef<THREE.Group>(null);
  const pts = useMemo(() => CITIES.map(([, la, lo]) => latLon(la, lo, R + 0.005)), []);
  const arcs = useMemo(() => {
    const pairs: [number, number][] = [[0, 1], [0, 2], [1, 5], [2, 3], [3, 4], [6, 1], [7, 8], [9, 10], [11, 5], [12, 2], [13, 1], [14, 1], [15, 0], [4, 5], [8, 2]];
    const colors = ["#a78bfa", "#22d3ee", "#2dd4bf", "#f472b6"];
    return pairs.map(([a, b], i) => ({ from: pts[a], to: pts[b], color: colors[i % colors.length], speed: 0.6 + (i % 4) * 0.25, phase: i * 0.37 }));
  }, [pts]);
  // India (lon ~78E) faces the camera at y = 192 degrees; sway gently around it instead of spinning away
  useFrame(({ clock }) => {
    if (!group.current) return;
    group.current.rotation.y = 3.1 + Math.sin(clock.elapsedTime * 0.15) * 0.18;
  });
  return (
    <>
      <ambientLight intensity={0.4} />
      <directionalLight position={[3, 2, 4]} intensity={1.2} color="#a5b4fc" />
      {/* start with India facing the camera, tilted slightly */}
      <group ref={group} rotation={[0.42, 3.1, 0]}>
        <mesh>
          <sphereGeometry args={[R, 64, 64]} />
          <meshStandardMaterial color="#0b1030" roughness={0.9} metalness={0.1} emissive="#120b3a" emissiveIntensity={0.6} />
        </mesh>
        <mesh>
          <sphereGeometry args={[R + 0.002, 48, 24]} />
          <meshBasicMaterial color="#818cf8" wireframe transparent opacity={0.07} />
        </mesh>
        {pts.map((p, i) => (
          <mesh key={i} position={p}>
            <sphereGeometry args={[0.022, 12, 12]} />
            <meshBasicMaterial color={i % 3 === 0 ? "#22d3ee" : "#c4b5fd"} toneMapped={false} />
          </mesh>
        ))}
        {arcs.map((a, i) => <Arc key={i} {...a} />)}
      </group>
      {/* atmosphere: a larger back-facing shell with additive blending */}
      {/* atmosphere: layered faint shells fade out instead of a hard ring */}
      {[1.03, 1.06, 1.1, 1.15].map((sc, i) => (
        <mesh key={sc} scale={sc}>
          <sphereGeometry args={[R, 48, 48]} />
          <meshBasicMaterial color={i % 2 ? "#22d3ee" : "#8b5cf6"} transparent opacity={0.05 - i * 0.008} side={THREE.BackSide} blending={THREE.AdditiveBlending} depthWrite={false} />
        </mesh>
      ))}
    </>
  );
}
