import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { NotationProvider } from "./components/NotationContext";
import "./styles/tokens.css";
import "./styles/chessground-theme.css";
import "./styles/app.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <NotationProvider>
      <App />
    </NotationProvider>
  </StrictMode>,
);
