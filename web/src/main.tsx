/**
 * نقطة بداية واجهة الويب (docs/ARCHITECTURE.md §10). يأتي الخط من حزمة @fontsource، فلا تحمّل الصفحة شيئاً من
 * الإنترنت (القرار B).
 */
import "@fontsource/ibm-plex-sans-arabic/400.css";
import "@fontsource/ibm-plex-sans-arabic/600.css";
import "@fontsource/ibm-plex-sans-arabic/700.css";
import "./index.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";

import App from "./App";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
