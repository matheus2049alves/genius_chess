import { useMemo, useRef, useState } from "react";
import { Chess } from "chess.js";
import type { Key } from "chessground/types";
import { api } from "../api/client";
import type { ReplyComparison, ReviewDrillItem } from "../api/types";
import { getLegalDests, getTurnColor, isPromotionMove, splitUci } from "../utils/chessHelpers";
import { ChessBoard } from "./ChessBoard";
import { ChessMove } from "./ChessMove";
import { PromotionBar } from "./PromotionBar";

export function replyFen(item: ReviewDrillItem | null) {
  if (!item?.game_id || !item.ply || !item.played_uci || item.line_moves_uci?.length) return null;
  try {
    const board = new Chess(item.fen_before);
    const squares = splitUci(item.played_uci);
    if (!squares) return null;
    const [from, to] = squares;
    board.move({ from, to, promotion: item.played_uci[4] });
    return board.moves().length ? board.fen() : null;
  } catch {
    return null;
  }
}

interface Props {
  fen: string;
  item: ReviewDrillItem;
  presentationId: string;
  onDone: (result: ReplyComparison | null) => void;
}

export function GuidedReply({ fen, item, presentationId, onDone }: Props) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(false);
  const [promotion, setPromotion] = useState<{ from: Key; to: Key } | null>(null);
  const [boardKey, setBoardKey] = useState(0);
  const inFlight = useRef(false);
  const legal = useMemo(() => getLegalDests(fen), [fen]);
  const turn = getTurnColor(fen);
  const lastMove = splitUci(item.played_uci);

  async function submit(uci: string | null) {
    if (inFlight.current) return;
    inFlight.current = true;
    setPromotion(null);
    setSubmitting(true);
    setError(false);
    try {
      onDone(await api.predictReply(presentationId, uci));
    } catch {
      setBoardKey((key) => key + 1);
      setError(true);
    } finally {
      inFlight.current = false;
      setSubmitting(false);
    }
  }

  function play(from: Key, to: Key) {
    if (inFlight.current) return;
    if (isPromotionMove(fen, from, to)) setPromotion({ from, to });
    else void submit(`${from}${to}`);
  }

  return (
    <div className="drill-compact-grid">
      <div>
        <ChessBoard key={boardKey} fen={fen} orientation={item.user_color} turnColor={turn}
          dests={legal} interactive={!submitting && !promotion} lastMove={lastMove} onMove={play} />
        {promotion && <PromotionBar onSelect={(piece) => void submit(`${promotion.from}${promotion.to}${piece}`)}
          onCancel={() => { setPromotion(null); setBoardKey((key) => key + 1); }} />}
        <p className="board-cap">{turn === "white" ? "Brancas jogam" : "Pretas jogam"}</p>
      </div>
      <div className="drill-info">
        <h3 className="drill-prompt">O que o rival poderia ter jogado?</h3>
        <p className="drill-context">
          O tabuleiro agora mostra a posição após o lance original da partida{item.played_san && <> <ChessMove san={item.played_san} /></>}.
          Jogue uma resposta pelo adversário.
        </p>
        <button type="button" className="btn ghost" disabled={submitting} onClick={() => void submit(null)}>
          {submitting ? "Buscando a comparação…" : "Pular previsão"}
        </button>
        {error && <div role="alert" className="drill-context">
          <p>Não foi possível confirmar a previsão. Você pode jogar novamente ou seguir com o treino.</p>
          <button type="button" className="link-btn" onClick={() => onDone(null)}>Seguir para o exercício</button>
        </div>}
      </div>
    </div>
  );
}

export function ReplyResult({ result }: { result: ReplyComparison }) {
  const source = result.engine_source === "interactive" ? "Motor interativo"
    : result.engine_source === "cached" ? "Motor · linha em cache" : "Indicação da análise histórica";
  return (
    <div className="drill-context" aria-label="Comparação da réplica">
      {result.predicted_san && <p>Sua previsão · <ChessMove san={result.predicted_san} /></p>}
      <p>Resposta na partida · {result.played_san ? <ChessMove san={result.played_san} /> : "Indisponível"}</p>
      <p>{result.engine_san ? <>{source} · <ChessMove san={result.engine_san} /></> : "Indicação do motor indisponível."}</p>
      {result.engine_source === "historical" && <p>Confirmação interativa indisponível.</p>}
    </div>
  );
}
