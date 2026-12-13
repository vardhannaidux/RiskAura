// Runtime configuration. A hosted build reads /config.json at startup ({"backend": "https://..."}), so a
// new backend address needs only that small file republished, not a rebuild. Locally the file is absent
// and the VITE_* variables / localhost defaults apply.

export interface RuntimeConfig {
  backend?: string;   // one origin that proxies /api/<service>/ and /ws
}

declare global {
  interface Window {
    __RISKAURA_CONFIG__?: RuntimeConfig;
  }
}

export function runtimeConfig(): RuntimeConfig {
  return (typeof window !== "undefined" && window.__RISKAURA_CONFIG__) || {};
}

/** URL of a service behind the configured backend proxy, or undefined when none is configured. */
export function backendUrl(path: string, cfg: RuntimeConfig = runtimeConfig()): string | undefined {
  const base = cfg.backend?.replace(/\/+$/, "");
  return base ? `${base}${path}` : undefined;
}

/** Live-feed URL behind the configured backend (http(s) -> ws(s)), or undefined. */
export function backendWsUrl(cfg: RuntimeConfig = runtimeConfig()): string | undefined {
  const url = backendUrl("/ws", cfg);
  return url?.replace(/^http/, "ws");
}

/** Fetch /config.json once before the app renders. Missing or invalid file = no runtime config. */
export async function loadRuntimeConfig(fetcher: typeof fetch = fetch): Promise<RuntimeConfig> {
  try {
    const r = await fetcher("/config.json", { cache: "no-store" });
    if (!r.ok) return {};
    const cfg = (await r.json()) as RuntimeConfig;
    if (cfg.backend && !/^https?:\/\/[\w.-]+(:\d+)?$/.test(cfg.backend)) return {};   // origin only
    window.__RISKAURA_CONFIG__ = cfg;
    return cfg;
  } catch {
    return {};
  }
}
