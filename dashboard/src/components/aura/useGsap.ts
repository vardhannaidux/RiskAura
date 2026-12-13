import gsap from "gsap";
import { MotionPathPlugin } from "gsap/MotionPathPlugin";
import { type RefObject, useLayoutEffect } from "react";
import { prefersReducedMotion } from "@/lib/motion";

gsap.registerPlugin(MotionPathPlugin);

/** Run a GSAP setup scoped to `ref` (selectors resolve inside it) and revert everything on unmount.
 *  Under reduced motion the setup is skipped, so illustrations stay in their static, fully drawn state. */
export function useGsap(ref: RefObject<Element>, setup: (q: (sel: string) => Element[]) => void, deps: unknown[] = []) {
  useLayoutEffect(() => {
    if (!ref.current || prefersReducedMotion() || document.documentElement.dataset.motion === "reduced") return;
    const ctx = gsap.context(() => setup(gsap.utils.selector(ref.current!)), ref.current);
    return () => ctx.revert();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
}

export { gsap };
