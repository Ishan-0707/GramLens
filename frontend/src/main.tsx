import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "@/app/App";
import "maplibre-gl/dist/maplibre-gl.css";
import "@/styles/globals.css";

const savedTheme = (() => {
  try {
    return localStorage.getItem("gramlens-theme");
  } catch {
    return null;
  }
})();

if (savedTheme === "dark" || (!savedTheme && window.matchMedia("(prefers-color-scheme: dark)").matches)) {
  document.documentElement.classList.add("dark");
} else {
  document.documentElement.classList.remove("dark");
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>
);
