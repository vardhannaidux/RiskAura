import { Canvas } from "@react-three/fiber";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { prefersReducedMotion } from "@/lib/motion";
import { useUiStore } from "@/store/ui";

/**
 * WebGL canvas for decorative 3D scenes: capped pixel ratio, renders only while on screen and the tab is
 * visible, single still frame under reduced motion. Hidden from assistive tech (decoration only).
 */
export function Stage({ children, className, camera = [0, 0, 5] as [number, number, number], fov = 45 }: {
  children: ReactNode; className?: string; camera?: [number, number, number]; fov?: number;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(true);
  const motionPref = useUiStore((s) => s.motion);
  const still = prefersReducedMotion() || motionPref === "reduced";
  useEffect(() => {
    const el = box.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver(([e]) => setVisible(e.isIntersecting && !document.hidden), { threshold: 0.01 });
    io.observe(el);
    const onVis = () => setVisible(!document.hidden);
    document.addEventListener("visibilitychange", onVis);
    return () => { io.disconnect(); document.removeEventListener("visibilitychange", onVis); };
  }, []);
  return (
    <div ref={box} aria-hidden className={className}>
      <Canvas dpr={[1, 1.5]} camera={{ position: camera, fov }} gl={{ antialias: true, alpha: true, powerPreference: "low-power" }}
        frameloop={still ? "demand" : visible ? "always" : "never"}>
        {children}
      </Canvas>
    </div>
  );
}
