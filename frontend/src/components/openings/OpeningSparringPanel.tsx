import { useCallback, useEffect, useMemo, useState } from "react";
import { Chess } from "chess.js";
import type { Key } from "chessground/types";
import { api } from "../../api/client";
import type { SparringSummaryResponse } from "../../api/types";
import type { GlobalTimeClass } from "../../App";
import { ChessBoard, type BoardArrow } from "../ChessBoard";
import { ChessLine, ChessMove, RichChessText } from "../ChessMove";
import { PromotionBar } from "../PromotionBar";
import {
  formatEvalPawns,
  getLegalDests,
  getTurnColor,
  isPromotionMove,
} from "../../utils/chessHelpers";
import { pluralPt } from "../../utils/chessNotation";

interface OpeningSparringPanelProps {
  openingId: number;
  openingName: string;
  side: "white" | "black";
  timeClasses: GlobalTimeClass;
  chapterStartFen?: string | null;
  onExpandDeviation: (fenBefore: string, oppUci: string) => void;
}

const START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const MAX_USER_MOVES = 12;

export function OpeningSparringPanel({
  openingId,
  openingName,
  side,
  timeClasses,
  chapterStartFen = null,
  onExpandDeviation,
}: OpeningSparringPanelProps) {
  const [startMode, setStartMode] = useState<"initial" | "chapter">("initial");
  const [activeStartFen, setActiveStartFen] = useState(START_FEN);
  const [fen, setFen] = useState(START_FEN);
  const [movesUci, setMovesUci] = useState<string[]>([]);
  const [movesSan, setMovesSan] = useState<string[]>([]);
  const [lastMove, setLastMove] = useState<[Key, Key] | null>(null);
  const [arrows, setArrows] = useState<BoardArrow[]>([]);
  const [botThinking, setBotThinking] = useState(false);
  const [botStatus, setBotStatus] = useState<string>("Pronto para simular até 12 lances.");
  const [botSourceTag, setBotSourceTag] = useState<string | null>(null);
  const [summary, setSummary] = useState<SparringSummaryResponse | null>(null);
  const [evaluating, setEvaluating] = useState(false);
  const [pendingPromo, setPendingPromo] = useState<{ orig: Key; dest: Key } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const tcs = useMemo(
    () => (timeClasses === "rapid,blitz" ? ["rapid", "blitz"] : [timeClasses]),
    [timeClasses],
  );

  const userMovesPlayed = useMemo(() => {
    const startTurn = getTurnColor(activeStartFen);
    let count = 0;
    for (let i = 0; i < movesUci.length; i++) {
      const plyTurn = i % 2 === 0 ? startTurn : startTurn === "white" ? "black" : "white";
      if (plyTurn === side) count += 1;
    }
    return count;
  }, [activeStartFen, movesUci, side]);

  const finishAndEvaluate = useCallback(
    async (finalMovesUci: string[], baseFen: string) => {
      setEvaluating(true);
      setError(null);
      try {
        const res = await api.evaluateSparring(openingId, {
          moves_uci: finalMovesUci,
          start_fen: baseFen,
        });
        setSummary(res);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Erro ao avaliar sparring.");
      } finally {
        setEvaluating(false);
      }
    },
    [openingId],
  );

  const triggerOpponentMove = useCallback(
    async (currFen: string, currMovesUci: string[], currMovesSan: string[], baseFen: string) => {
      setBotThinking(true);
      setError(null);
      try {
        const opp = await api.sparringOpponentMove(openingId, {
          fen: currFen,
          ply: currMovesUci.length,
          use_explorer: true,
          time_classes: tcs,
        });
        if (opp.source === "game_over" || !opp.move_uci || !opp.move_san) {
          setBotStatus(opp.note);
          await finishAndEvaluate(currMovesUci, baseFen);
          return;
        }
        const nextUci = [...currMovesUci, opp.move_uci];
        const nextSan = [...currMovesSan, opp.move_san];
        setFen(opp.fen_after);
        setMovesUci(nextUci);
        setMovesSan(nextSan);
        if (opp.from_sq && opp.to_sq) {
          setLastMove([opp.from_sq as Key, opp.to_sq as Key]);
          setArrows([{ orig: opp.from_sq as Key, dest: opp.to_sq as Key, kind: "opp" }]);
        }
        setBotStatus(opp.note);
        setBotSourceTag(
          opp.source === "lichess_human"
            ? `Livro humano${opp.freq_pct !== null ? ` · ${Math.round(opp.freq_pct)}%` : ""}`
            : opp.source === "engine_practical"
              ? "Engine (fora do livro)"
              : "Desenvolvimento",
        );

        // Verifica se atingiu meta de lances do usuário
        const startTurn = getTurnColor(baseFen);
        const uPlayed = nextUci.filter((_, i) => {
          const t = i % 2 === 0 ? startTurn : startTurn === "white" ? "black" : "white";
          return t === side;
        }).length;
        if (uPlayed >= MAX_USER_MOVES) {
          await finishAndEvaluate(nextUci, baseFen);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Erro ao buscar lance do oponente.");
      } finally {
        setBotThinking(false);
      }
    },
    [finishAndEvaluate, openingId, side, tcs],
  );

  const startNewSparring = useCallback(
    (mode: "initial" | "chapter") => {
      const targetFen =
        mode === "chapter" && chapterStartFen ? chapterStartFen : START_FEN;
      setStartMode(mode);
      setActiveStartFen(targetFen);
      setFen(targetFen);
      setMovesUci([]);
      setMovesSan([]);
      setLastMove(null);
      setArrows([]);
      setBotSourceTag(null);
      setSummary(null);
      setError(null);
      setPendingPromo(null);
      if (getTurnColor(targetFen) !== side) {
        void triggerOpponentMove(targetFen, [], [], targetFen);
      } else {
        setBotStatus("Sua vez de iniciar o sparring.");
      }
    },
    [chapterStartFen, side, triggerOpponentMove],
  );

  useEffect(() => {
    startNewSparring("initial");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openingId]);

  const isUserTurn = !summary && !botThinking && !evaluating && getTurnColor(fen) === side;
  const legalDests = useMemo(
    () => (isUserTurn ? getLegalDests(fen) : new Map<Key, Key[]>()),
    [isUserTurn, fen],
  );

  const handleUserMove = (orig: Key, dest: Key, promotion?: string) => {
    if (!isUserTurn) return;
    if (!promotion && isPromotionMove(fen, orig, dest)) {
      setPendingPromo({ orig, dest });
      return;
    }
    const chess = new Chess(fen);
    const mv = chess.move({ from: orig, to: dest, promotion });
    if (!mv) return;
    setPendingPromo(null);
    const nextFen = chess.fen();
    const uci = `${orig}${dest}${promotion ?? ""}`.toLowerCase();
    const nextUci = [...movesUci, uci];
    const nextSan = [...movesSan, mv.san];
    setFen(nextFen);
    setMovesUci(nextUci);
    setMovesSan(nextSan);
    setLastMove([orig, dest]);
    setArrows([{ orig, dest, kind: "best" }]);

    const newUCount = userMovesPlayed + 1;
    if (chess.isGameOver() || newUCount >= MAX_USER_MOVES) {
      void finishAndEvaluate(nextUci, activeStartFen);
    } else {
      void triggerOpponentMove(nextFen, nextUci, nextSan, activeStartFen);
    }
  };

  return (
    <div>
      <p className="panel-intro">
        <strong>Sparring · {openingName}.</strong> Simule até 12 lances contra respostas comuns da
        sua faixa.
      </p>

      <div className="sparring-toolbar">
        <div className="seg" role="group" aria-label="Ponto de partida do sparring">
          <button
            type="button"
            aria-pressed={startMode === "initial"}
            onClick={() => startNewSparring("initial")}
          >
            Do lance 1
          </button>
          {chapterStartFen && chapterStartFen !== START_FEN && (
            <button
              type="button"
              aria-pressed={startMode === "chapter"}
              onClick={() => startNewSparring("chapter")}
            >
              Do capítulo atual
            </button>
          )}
        </div>

        <button
          type="button"
          className="btn ghost"
          onClick={() => startNewSparring(startMode)}
        >
          Reiniciar sparring
        </button>
      </div>

      {error && <div className="alert-inline">{error}</div>}

      <div className="test-grid">
        <div>
          <ChessBoard
            fen={fen}
            orientation={side}
            interactive={isUserTurn}
            turnColor={getTurnColor(fen)}
            dests={legalDests}
            arrows={arrows}
            lastMove={lastMove}
            onMove={(orig, dest) => handleUserMove(orig, dest)}
          />
          {pendingPromo && (
            <PromotionBar
              onSelect={(p) => handleUserMove(pendingPromo.orig, pendingPromo.dest, p)}
              onCancel={() => setPendingPromo(null)}
            />
          )}
        </div>

        <div>
          <div className="test-score">
            <span>
              <span>Seus lances</span>
              <strong>
                {userMovesPlayed}/{MAX_USER_MOVES}
              </strong>
            </span>
            <span>
              <span>Turno</span>
              <strong>{summary ? "Encerrado" : isUserTurn ? "Sua vez" : "Rival…"}</strong>
            </span>
          </div>

          <div className="sparring-status">
            {botSourceTag && <span className="srs-chip">{botSourceTag}</span>}
            <p>{botThinking ? "Oponente pensando…" : botStatus}</p>
          </div>

          {movesSan.length > 0 && (
            <p className="sd-line" style={{ marginTop: 14 }}>
              <ChessLine
                line={movesSan.map((s, i) => (i % 2 === 0 ? `${i / 2 + 1}.${s}` : s)).join(" ")}
                iconSize={12}
              />
            </p>
          )}

          {!summary && userMovesPlayed >= 4 && (
            <div className="drill-actions" style={{ marginTop: 18 }}>
              <button
                type="button"
                className="btn"
                disabled={evaluating || botThinking}
                onClick={() => void finishAndEvaluate(movesUci, activeStartFen)}
              >
                {evaluating ? "Avaliando posição…" : "Encerrar e avaliar agora"}
              </button>
            </div>
          )}

          {summary && (
            <div className={`sparring-verdict ${summary.verdict_tone}`}>
              <h4>{summary.verdict_title}</h4>
              <p>
                <RichChessText text={summary.verdict_body} iconSize={13} />
              </p>
              <div className="test-score" style={{ marginTop: 14 }}>
                <span>
                  <span>Avaliação final</span>
                  <strong>
                    {summary.final_eval_user_cp !== null
                      ? formatEvalPawns(summary.final_eval_user_cp)
                      : "—"}
                  </strong>
                </span>
                <span>
                  <span>Chance de vitória</span>
                  <strong>
                    {summary.final_win_pct !== null ? `${Math.round(summary.final_win_pct)}%` : "—"}
                  </strong>
                </span>
                <span>
                  <span>No repertório</span>
                  <strong>
                    {Math.ceil(summary.last_in_repertoire_ply / 2)}{" "}
                    {pluralPt(
                      Math.ceil(summary.last_in_repertoire_ply / 2),
                      "lance",
                      "lances",
                    )}
                  </strong>
                </span>
              </div>

              <div className="drill-actions" style={{ marginTop: 16 }}>
                {summary.can_expand_opponent_deviation &&
                  summary.first_deviation_fen_before &&
                  summary.first_deviation_uci && (
                    <button
                      type="button"
                      className="btn"
                      onClick={() =>
                        onExpandDeviation(
                          summary.first_deviation_fen_before!,
                          summary.first_deviation_uci!,
                        )
                      }
                    >
                      + Salvar variante contra{" "}
                      <ChessMove san={summary.first_deviation_san} iconSize={13} />
                    </button>
                  )}
                <button
                  type="button"
                  className="btn ghost"
                  onClick={() => startNewSparring(startMode)}
                >
                  Jogar outro sparring
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
