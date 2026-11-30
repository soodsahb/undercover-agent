// The starting point of the dashboard. The browser loads index.html, which loads
// this file, which draws the <App /> component inside the page's #root element.

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import { App } from "./App";
import "./styles.css";

// Find the empty <div id="root"> that index.html provides.
const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root element");

// StrictMode makes React warn about common mistakes while developing.
// BrowserRouter lets the dashboard have several pages (/, /claims/..., /instructions)
// without reloading the browser tab each time.
createRoot(root).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
