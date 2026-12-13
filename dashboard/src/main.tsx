import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { loadRuntimeConfig } from "@/lib/config";
import "./index.css";

// Load /config.json first: the API modules read the backend address when they are first imported.
async function boot() {
  await loadRuntimeConfig();
  const { default: App } = await import("./App");
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </React.StrictMode>,
  );
}

void boot();
