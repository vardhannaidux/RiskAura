import { lazy, Suspense } from "react";

// The 3D scenes live in their own chunk (three.js); nothing 3D is downloaded until a page shows one.
const StageImpl = lazy(() => import("./SceneImpl"));

export type SceneName = "aura" | "globe" | "constellation";

export function Scene(props: { name: SceneName; className?: string; energy?: number; alert?: number;
  nodes?: { id: string; weight: number; hot?: boolean }[]; edges?: { source: string; target: string }[] }) {
  return (
    <Suspense fallback={<div aria-hidden className={props.className} />}>
      <StageImpl {...props} />
    </Suspense>
  );
}
