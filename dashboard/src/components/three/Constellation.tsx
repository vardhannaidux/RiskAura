import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";

export interface StarNode { id: string; weight: number; hot?: boolean }
export interface StarEdge { source: string; target: string }

/** Tiny 3D force layout (repulsion + springs), deterministic, run once for <= ~120 nodes. */
export function layout3d(nodes: StarNode[], edges: StarEdge[], iters = 160): Map<string, THREE.Vector3> {
  const pos = new Map<string, THREE.Vector3>();
  nodes.forEach((n, i) => {
    const a = i * 2.399, y = 1 - (i / Math.max(1, nodes.length - 1)) * 2, r = Math.sqrt(1 - y * y);
    pos.set(n.id, new THREE.Vector3(Math.cos(a) * r, y, Math.sin(a) * r).multiplyScalar(1.6));
  });
  const ids = nodes.map((n) => n.id);
  for (let k = 0; k < iters; k++) {
    const f = new Map(ids.map((id) => [id, new THREE.Vector3()]));
    for (let i = 0; i < ids.length; i++) for (let j = i + 1; j < ids.length; j++) {
      const d = pos.get(ids[i])!.clone().sub(pos.get(ids[j])!);
      const l = Math.max(0.15, d.length());
      d.multiplyScalar(0.02 / (l * l));
      f.get(ids[i])!.add(d); f.get(ids[j])!.sub(d);
    }
    for (const e of edges) {
      const a = pos.get(e.source), b = pos.get(e.target);
      if (!a || !b) continue;
      const d = b.clone().sub(a);
      d.multiplyScalar((d.length() - 0.7) * 0.05);
      f.get(e.source)!.add(d); f.get(e.target)!.sub(d);
    }
    for (const id of ids) {
      const p = pos.get(id)!;
      p.add(f.get(id)!).multiplyScalar(0.995);
      if (p.length() > 2.2) p.setLength(2.2);
    }
  }
  return pos;
}

/** A ring as a slowly turning 3D constellation: hubs glow rose, members violet/cyan, links as faint lines. */
export default function Constellation({ nodes, edges }: { nodes: StarNode[]; edges: StarEdge[] }) {
  const group = useRef<THREE.Group>(null);
  const pos = useMemo(() => layout3d(nodes, edges), [nodes, edges]);
  const lines = useMemo(() => {
    const arr: number[] = [];
    for (const e of edges) {
      const a = pos.get(e.source), b = pos.get(e.target);
      if (a && b) arr.push(a.x, a.y, a.z, b.x, b.y, b.z);
    }
    return new Float32Array(arr);
  }, [edges, pos]);
  useFrame(({ clock }) => {
    if (!group.current) return;
    group.current.rotation.y = clock.elapsedTime * 0.12;
    group.current.rotation.x = Math.sin(clock.elapsedTime * 0.15) * 0.2;
  });
  return (
    <group ref={group}>
      <lineSegments>
        <bufferGeometry><bufferAttribute attach="attributes-position" args={[lines, 3]} /></bufferGeometry>
        <lineBasicMaterial color="#818cf8" transparent opacity={0.35} blending={THREE.AdditiveBlending} />
      </lineSegments>
      {nodes.map((n, i) => {
        const p = pos.get(n.id)!;
        const s = 0.05 + n.weight * 0.1;
        return (
          <group key={n.id} position={p}>
            <mesh><sphereGeometry args={[s, 16, 16]} /><meshBasicMaterial color={n.hot ? "#fb7185" : i % 2 ? "#a78bfa" : "#22d3ee"} toneMapped={false} /></mesh>
            <mesh scale={2.6}><sphereGeometry args={[s, 12, 12]} />
              <meshBasicMaterial color={n.hot ? "#fb7185" : "#8b5cf6"} transparent opacity={0.12} blending={THREE.AdditiveBlending} depthWrite={false} /></mesh>
          </group>
        );
      })}
    </group>
  );
}
