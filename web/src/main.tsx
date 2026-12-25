import "@fontsource-variable/manrope";
import "@fontsource/chakra-petch/latin-500.css";
import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/inter/700.css";
import "../../agent/pfa/assets/ui/controls.css";
import "../../agent/pfa/assets/ui/slider.css";
import "../../agent/pfa/assets/ui/dialog.css";
import "./styles.css";
import "./ui/surfaces.css";
import "./ui/controls.css";
import "./workspace.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { Tooltip } from "./ui/Tooltip";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
      <Tooltip />
    </BrowserRouter>
  </StrictMode>,
);
