import type { ReactNode } from "react";
import { LiveFeedContext, useLiveConnection } from "@/lib/live";

/** Opens the realtime WebSocket once for the whole app (reconnects on sign-in/out and on drops). */
export function LiveProvider({ children, max = 500 }: { children: ReactNode; max?: number }) {
  const feed = useLiveConnection(max);
  return <LiveFeedContext.Provider value={feed}>{children}</LiveFeedContext.Provider>;
}
