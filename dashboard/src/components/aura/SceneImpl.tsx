import AuraSphere from "@/components/three/AuraSphere";
import Constellation from "@/components/three/Constellation";
import IndiaGlobe from "@/components/three/IndiaGlobe";
import { Stage } from "@/components/three/Stage";
import type { SceneName } from "./Scene";

export default function SceneImpl({ name, className, energy, alert, nodes = [], edges = [] }: {
  name: SceneName; className?: string; energy?: number; alert?: number;
  nodes?: { id: string; weight: number; hot?: boolean }[]; edges?: { source: string; target: string }[];
}) {
  if (name === "globe") return <Stage className={className} camera={[0, 0, 4.1]} fov={40}><IndiaGlobe /></Stage>;
  if (name === "constellation") return <Stage className={className} camera={[0, 0, 5.2]}><Constellation nodes={nodes} edges={edges} /></Stage>;
  return <Stage className={className} camera={[0, 0, 4.2]}><AuraSphere energy={energy} alert={alert} /></Stage>;
}
