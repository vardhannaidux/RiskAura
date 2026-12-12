import { useAutoAnimate } from "@formkit/auto-animate/react";
import { motion } from "framer-motion";
import { useEffect } from "react";
import { MOTION_MS, prefersReducedMotion } from "@/lib/motion";
import type { AlertEvent } from "@/lib/types";

/**
 * Alert list: new alerts slide/fade in (Framer Motion), and the list reflows smoothly
 * when items are added or dropped (AutoAnimate). Both are disabled under prefers-reduced-motion.
 */
export function AlertList({ alerts }: { alerts: AlertEvent[] }) {
  const [parent, enable] = useAutoAnimate<HTMLUListElement>({ duration: MOTION_MS });
  const reduced = prefersReducedMotion();
  useEffect(() => enable(!reduced), [enable, reduced]);

  return (
    <ul ref={parent} className="space-y-1 text-sm" aria-label="Alerts">
      {alerts.map((a) => (
        <motion.li
          key={a.alert_id}
          initial={reduced ? false : { opacity: 0, y: -6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: MOTION_MS / 1000, ease: "easeOut" }}
        >
          <span className="font-medium">{a.severity}</span> · {a.summary}
        </motion.li>
      ))}
    </ul>
  );
}
