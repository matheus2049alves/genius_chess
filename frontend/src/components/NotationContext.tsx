import { createContext, useContext, useState, type ReactNode } from "react";
import { NOTATION_MODE_STORAGE_KEY, type NotationMode } from "../utils/chessNotation";

interface NotationContextValue {
  mode: NotationMode;
  setMode: (mode: NotationMode) => void;
}

const NotationContext = createContext<NotationContextValue>({
  mode: "figurine",
  setMode: () => {},
});

export function NotationProvider({ children }: { children: ReactNode }) {
  const [mode, setModeState] = useState<NotationMode>(() => {
    try {
      const saved = localStorage.getItem(NOTATION_MODE_STORAGE_KEY);
      if (saved === "figurine" || saved === "pt" || saved === "en") return saved;
    } catch {
      // ignore storage errors
    }
    return "figurine";
  });

  const setMode = (next: NotationMode) => {
    setModeState(next);
    try {
      localStorage.setItem(NOTATION_MODE_STORAGE_KEY, next);
    } catch {
      // ignore storage errors
    }
  };

  return (
    <NotationContext.Provider value={{ mode, setMode }}>
      {children}
    </NotationContext.Provider>
  );
}

export function useNotationMode(): NotationContextValue {
  return useContext(NotationContext);
}
