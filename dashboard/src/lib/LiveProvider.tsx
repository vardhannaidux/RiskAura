import { type ReactNode, useEffect, useMemo } from "react";
import { LiveFeedContext, type LiveFeed } from "@/lib/live";
import { RealtimeClient } from "@/services/realtime";
import { useAuthStore } from "@/store/auth";
import { useLiveStore } from "@/store/live";

/** One WebSocket for the whole app; events land (batched) in the live store. Reconnects on sign-in/out. */
export function LiveProvider({ children }: { children: ReactNode }) {
  const token = useAuthStore((s) => s.token);
  useEffect(() => {
    const live = useLiveStore.getState();
    if (!token) {
      live.setStatus("no-token");
      live.reset();
      return;
    }
    const client = new RealtimeClient({
      onStatus: (s) => useLiveStore.getState().setStatus(s),
      onBatch: (b, at) => useLiveStore.getState().ingest(b, at),
    });
    client.start(token);
    return () => client.stop();
  }, [token]);

  const status = useLiveStore((s) => s.status);
  const decisions = useLiveStore((s) => s.decisions);
  const alerts = useLiveStore((s) => s.alerts);
  const feed = useMemo<LiveFeed>(() => ({ status, decisions, alerts }), [status, decisions, alerts]);
  return <LiveFeedContext.Provider value={feed}>{children}</LiveFeedContext.Provider>;
}
