import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { loadRuntimeConfig } from "@/lib/config";
import "./index.css";

// Load /config.json first: the API modules read the backend address when they are first imported.
async function boot() {
  await loadRuntimeConfig();
  const [{ default: App }, { AppProviders }] = await Promise.all([import("./App"), import("./app/providers")]);
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <AppProviders>
          <App />
        </AppProviders>
      </BrowserRouter>
    </React.StrictMode>,
  );
}

void boot();
