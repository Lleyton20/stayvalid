import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { registerServiceWorker } from "./lib/pwa";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

// PWA (Phase D step 3): register the service worker in production
// builds only — in dev it would cache Vite's live modules. Failure
// is silent by design; the app works the same without it.
if (import.meta.env.PROD) {
  void registerServiceWorker(navigator);
}
