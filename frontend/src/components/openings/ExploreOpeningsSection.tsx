import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/client";
import type { ExploreOpeningCard, OpeningDetailResponse, SideFilter } from "../../api/types";
import { ChessLine } from "../ChessMove";
import { pluralPt } from "../../utils/chessNotation";

interface ExploreOpeningsSectionProps {
  timeClasses: string;
  refreshTick: number;
  onOpenOpening: (openingId: number) => void;
  onAddedOpening: (detail: OpeningDetailResponse) => void;
}

const COMPLEXITY_LABELS: Record<number, string> = {
  1: "Baixa",
  2: "Baixa-média",
  3: "Média",
  4: "Alta",
  5: "Muito alta",
};

export function ExploreOpeningsSection({
  timeClasses,
  refreshTick,
  onOpenOpening,
  onAddedOpening,
}: ExploreOpeningsSectionProps) {
  const [query, setQuery] = useState("");
  const [color, setColor] = useState<SideFilter>("both");
  const [style, setStyle] = useState("all");
  const [items, setItems] = useState<ExploreOpeningCard[]>([]);
  const [ratingBand, setRatingBand] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshingPop, setRefreshingPop] = useState(false);
  const [addingKey, setAddingKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadExplore = useCallback(
    async (useExplorer = false) => {
      if (useExplorer) setRefreshingPop(true);
      else setLoading(true);
      setError(null);
      try {
        const res = await api.exploreOpenings({
          q: query,
          side: color,
          style,
          useExplorer,
          timeClasses,
        });
        setItems(res.items);
        setRatingBand(res.rating_band);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Erro ao carregar catálogo.");
      } finally {
        setLoading(false);
        setRefreshingPop(false);
      }
    },
    [query, color, style, timeClasses],
  );

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadExplore(false);
    }, 180);
    return () => window.clearTimeout(timer);
  }, [loadExplore, refreshTick]);

  const handleAdd = async (card: ExploreOpeningCard) => {
    const key = `${card.side}-${card.slug}`;
    setAddingKey(key);
    setError(null);
    try {
      const detail = await api.addRepertoireOpening({ slug: card.slug, side: card.side });
      setItems((prev) =>
        prev.map((it) =>
          it.side === card.side && it.slug === card.slug
            ? { ...it, in_repertoire: true, repertoire_opening_id: detail.id }
            : it,
        ),
      );
      onAddedOpening(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao adicionar abertura.");
    } finally {
      setAddingKey(null);
    }
  };

  const hasFilters = Boolean(query.trim()) || color !== "both" || style !== "all";

  return (
    <section aria-label="Explorar outras aberturas">
      <div className="explore-head">
        <div>
          <h3 className="section">Explorar outras aberturas</h3>
          <p className="section-note">
            Popularidade na sua faixa de rating
            {ratingBand ? ` (${ratingBand.replaceAll(",", "–")})` : ""}.
          </p>
        </div>
        <button
          type="button"
          className="btn ghost"
          disabled={refreshingPop}
          onClick={() => void loadExplore(true)}
        >
          {refreshingPop ? "Consultando Lichess…" : "Atualizar popularidade (Lichess)"}
        </button>
      </div>

      <div className="explore-controls">
        <label className="search-box">
          <span>Buscar</span>
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Nome, ECO ou lance — ex.: Caro, B12, c6"
            aria-label="Buscar abertura por nome, código ECO ou lance"
          />
        </label>

        <div className="filter-group">
          <span>Cor</span>
          <div className="seg" role="group" aria-label="Filtrar por cor">
            <button type="button" aria-pressed={color === "both"} onClick={() => setColor("both")}>
              Todas
            </button>
            <button
              type="button"
              aria-pressed={color === "white"}
              onClick={() => setColor("white")}
            >
              Brancas
            </button>
            <button
              type="button"
              aria-pressed={color === "black"}
              onClick={() => setColor("black")}
            >
              Pretas
            </button>
          </div>
        </div>

        <div className="filter-group">
          <span>Estilo</span>
          <select
            aria-label="Filtrar por estilo"
            value={style}
            onChange={(e) => setStyle(e.target.value)}
          >
            <option value="all">Todos os estilos</option>
            <option value="Sólido">Sólido</option>
            <option value="Posicional">Posicional</option>
            <option value="Agressivo">Agressivo</option>
            <option value="Gambito">Gambito</option>
          </select>
        </div>
      </div>

      {error && <div className="alert-inline">{error}</div>}

      <p className="explore-count" aria-live="polite">
        {loading
          ? "Buscando aberturas…"
          : `${items.length} ${items.length === 1 ? "abertura" : "aberturas"}${
              hasFilters ? " com esses filtros" : " no catálogo"
            }`}
      </p>

      {!loading && items.length === 0 ? (
        <div className="explore-empty">
          <p>Nenhuma abertura bate com essa busca.</p>
          <button
            type="button"
            className="btn ghost"
            onClick={() => {
              setQuery("");
              setColor("both");
              setStyle("all");
            }}
          >
            Limpar busca e filtros
          </button>
        </div>
      ) : (
        <div className="explore-grid">
          {items.map((card) => {
            const key = `${card.side}-${card.slug}`;
            return (
              <article key={key} className="explore-card">
                <div className="ec-top">
                  <h4 className="ec-name">
                    <span className={`side-dot${card.side === "black" ? " black" : ""}`} />
                    {card.name}
                  </h4>
                  <span className="ec-eco">
                    {card.eco} · {card.side === "white" ? "brancas" : "pretas"}
                  </span>
                </div>
                <p className="ec-line">
                  <ChessLine line={card.line_san} iconSize={12} />
                </p>
                <p className="ec-fit">{card.fit_description}</p>

                <div className="ec-metrics">
                  <span>
                    <span>Estilo</span>
                    <strong>{card.style}</strong>
                  </span>
                  <span>
                    <span>Complexidade</span>
                    <strong>
                      <span className="complexity" aria-hidden="true">
                        {[1, 2, 3, 4, 5].map((d) => (
                          <i key={d} className={d <= card.complexity ? "on" : undefined} />
                        ))}
                      </span>
                      {COMPLEXITY_LABELS[card.complexity] ?? "Média"}
                    </strong>
                  </span>
                  <span>
                    <span>
                      Popularidade{" "}
                      {card.popularity_source === "lichess" ? "(Lichess)" : "(estimada)"}
                    </span>
                    <strong>
                      {card.popularity_pct !== null
                        ? `${Math.round(card.popularity_pct)}% das partidas`
                        : "—"}
                    </strong>
                  </span>
                </div>

                <div className="ec-actions">
                  {card.in_repertoire && card.repertoire_opening_id ? (
                    <button
                      type="button"
                      className="btn saved"
                      onClick={() => onOpenOpening(card.repertoire_opening_id!)}
                    >
                      No repertório · abrir trilha
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn"
                      disabled={addingKey === key}
                      onClick={() => void handleAdd(card)}
                    >
                      {addingKey === key ? "Adicionando…" : "Adicionar ao repertório"}
                    </button>
                  )}
                  <span className="freq-note" style={{ margin: 0 }}>
                    {card.starter_sections_count}{" "}
                    {pluralPt(card.starter_sections_count, "capítulo", "capítulos")}
                  </span>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
