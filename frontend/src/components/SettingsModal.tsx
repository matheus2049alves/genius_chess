import { useEffect } from "react";
import { ChessLine } from "./ChessMove";
import { useNotationMode } from "./NotationContext";
import { useTheme, type ThemePreference } from "./ThemeContext";

interface SettingsModalProps {
  open: boolean;
  onClose: () => void;
}

const THEME_OPTIONS: Array<{
  id: ThemePreference;
  label: string;
  desc: string;
}> = [
  { id: "sage", label: "Sálvia", desc: "Fundo claro esverdeado" },
  { id: "dark", label: "Escuro", desc: "Verde noturno suave" },
  { id: "system", label: "Automático", desc: "Segue o sistema" },
];

export function SettingsModal({ open, onClose }: SettingsModalProps) {
  const { preference, resolvedTheme, setPreference } = useTheme();
  const { mode: notationMode, setMode: setNotationMode } = useNotationMode();

  useEffect(() => {
    if (!open) return undefined;
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="settings-backdrop"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className="settings-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-title"
      >
        <div className="settings-head">
          <h2 id="settings-title">Configurações</h2>
          <button
            type="button"
            className="settings-close-btn"
            aria-label="Fechar configurações"
            onClick={onClose}
          >
            ×
          </button>
        </div>

        <section className="settings-section" aria-labelledby="settings-theme-label">
          <h3 id="settings-theme-label">Aparência</h3>
          <div className="settings-theme-options" role="group" aria-label="Tema visual">
            {THEME_OPTIONS.map((opt) => (
              <button
                key={opt.id}
                type="button"
                className="settings-theme-card"
                aria-pressed={preference === opt.id}
                onClick={() => setPreference(opt.id)}
              >
                <span className={`settings-swatch swatch-${opt.id}`} aria-hidden="true">
                  <i />
                </span>
                <strong>{opt.label}</strong>
                <small>{opt.desc}</small>
              </button>
            ))}
          </div>
          {preference === "system" && (
            <p className="settings-note">
              Seguindo o sistema ({resolvedTheme === "dark" ? "Escuro" : "Sálvia"}).
            </p>
          )}
        </section>

        <section className="settings-section" aria-labelledby="settings-notation-label">
          <h3 id="settings-notation-label">Notação das jogadas</h3>
          <div className="settings-notation-seg" role="group" aria-label="Estilo de notação">
            <button
              type="button"
              aria-pressed={notationMode === "figurine"}
              onClick={() => setNotationMode("figurine")}
            >
              Ícones
            </button>
            <button
              type="button"
              aria-pressed={notationMode === "pt"}
              onClick={() => setNotationMode("pt")}
            >
              PT
            </button>
            <button
              type="button"
              aria-pressed={notationMode === "en"}
              onClick={() => setNotationMode("en")}
            >
              EN
            </button>
          </div>
          <p className="settings-preview">
            Prévia: <ChessLine line="1.Nf3 d5 2.Bb5+" iconSize={13} />
          </p>
        </section>
      </div>
    </div>
  );
}
