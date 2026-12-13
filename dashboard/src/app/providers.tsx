import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode, useEffect, useState } from "react";
import { Toaster } from "sonner";
import { TooltipProvider } from "@/components/ui/menu";
import { LiveProvider } from "@/lib/LiveProvider";
import { shouldRetry } from "@/services/http";
import { applyUiPreferences, useUiStore } from "@/store/ui";

export function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { staleTime: 15_000, retry: shouldRetry, refetchOnWindowFocus: true },
      mutations: { retry: false },
    },
  });
}

function UiPreferences() {
  const theme = useUiStore((s) => s.theme);
  const density = useUiStore((s) => s.density);
  const motion = useUiStore((s) => s.motion);
  useEffect(() => applyUiPreferences({ theme, density, motion }), [theme, density, motion]);
  return null;
}

export function AppProviders({ children }: { children: ReactNode }) {
  const [client] = useState(makeQueryClient);
  const theme = useUiStore((s) => s.theme);
  return (
    <QueryClientProvider client={client}>
      <TooltipProvider>
        <UiPreferences />
        <LiveProvider>{children}</LiveProvider>
        <Toaster theme={theme} position="bottom-right" richColors closeButton toastOptions={{ duration: 5000 }} />
      </TooltipProvider>
    </QueryClientProvider>
  );
}
