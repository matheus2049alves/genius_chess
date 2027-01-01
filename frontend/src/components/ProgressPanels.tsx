import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type {
  BlockRate, DecisionGameScope, DecisionRhythm, DecisionTheme, MiddlegameFocus,
  ProgressBlock, ProgressCycle, ProgressCycleRequest, RetentionWindow,
} from "../api/types";
import { formatDecimalPt, formatPctDecimal } from "../utils/chessHelpers";
import { DECISION_THEME_LABELS } from "./MiddlegameFocusPanel";

type OpenGames = (scope: DecisionGameScope) => void;
type OpenCase = (gameId: number, ply: number, rhythm: DecisionRhythm) => void;

const themes = Object.keys(DECISION_THEME_LABELS) as DecisionTheme[];
const rhythmLabel = (rhythm: DecisionRhythm) => rhythm === "rapid" ? "Rapid" : "Blitz";

function Rate({ rate, open }: { rate: BlockRate; open: () => void }) {
  if (!rate.opportunities) return <span>Sem oportunidades avaliadas</span>;
  return (
    <>
      <span>{rate.drops}/{rate.opportunities} ({formatPctDecimal(rate.rate_pct)})</span>
      <small>{rate.affected_games}/{rate.exposed_games} partidas afetadas</small>
      {rate.examples.length > 0 && <button type="button" className="link-btn" onClick={open}>Ver exemplos</button>}
    </>
  );
}

function Delta({ before, after, unit, digits }: {
  before: number | null; after: number | null; unit: string; digits: number;
}) {
  if (before === null || after === null) return <>—</>;
  const delta = Number((after - before).toFixed(digits));
  return <>{delta > 0 ? "▲ " : delta < 0 ? "▼ " : ""}{formatDecimalPt(Math.abs(delta), digits)} {unit}</>;
}

interface BlockTableProps {
  before: ProgressBlock;
  after: ProgressBlock;
  labels: [string, string];
  rhythm: DecisionRhythm;
  onOpenGames: OpenGames;
  theme?: DecisionTheme;
  ready?: boolean;
}

function BlockTable({ before, after, labels, rhythm, onOpenGames, theme, ready = true }: BlockTableProps) {
  const complete = ready && before.game_ids.length === 30 && after.game_ids.length === 30;
  const rows = theme ? [theme] : [null, ...themes];
  return (
    <div className="progress-table-wrap">
      <table className="progress-table">
        <thead><tr><th scope="col">Indicador</th>
          <th scope="col">{labels[0]} · {before.game_ids.length}</th>
          <th scope="col">{labels[1]} · {after.game_ids.length}</th>
          <th scope="col">Variação</th>
        </tr></thead>
        <tbody>
          {rows.map((key) => {
            const a = key ? before.themes[key] : before.overall;
            const b = key ? after.themes[key] : after.overall;
            const label = key ? DECISION_THEME_LABELS[key] : "Meio-jogo";
            const open = (rate: BlockRate, block: string) =>
              onOpenGames({ rhythm, theme: key ?? undefined, label: `${label} · ${block}`, examples: rate.examples });
            return <tr key={label}><th scope="row">{label}</th>
              <td><Rate rate={a} open={() => open(a, labels[0])} /></td>
              <td><Rate rate={b} open={() => open(b, labels[1])} /></td>
              <td>{complete && a.exposed_games >= 10 && b.exposed_games >= 10 && a.opportunities >= 30 && b.opportunities >= 30
                ? <Delta before={a.rate_pct} after={b.rate_pct} unit="pp" digits={2} /> : "Amostra insuficiente"}</td>
            </tr>;
          })}
          <tr><th scope="row">Seu rating mediano no PGN</th><td>{formatDecimalPt(before.own_rating)}</td>
            <td>{formatDecimalPt(after.own_rating)}</td>
            <td>{complete ? <Delta before={before.own_rating} after={after.own_rating} unit="pontos" digits={1} /> : "—"}</td></tr>
          <tr><th scope="row">Rating mediano dos adversários</th><td>{formatDecimalPt(before.opponent_rating)}</td>
            <td>{formatDecimalPt(after.opponent_rating)}</td>
            <td>{complete ? <Delta before={before.opponent_rating} after={after.opponent_rating} unit="pontos" digits={1} /> : "—"}</td></tr>
        </tbody>
      </table>
    </div>
  );
}

export function HistoricalProgress({
  focus,
  onOpenGames,
  expanded,
}: {
  focus: MiddlegameFocus;
  onOpenGames: OpenGames;
  expanded?: boolean;
}) {
  const [before, after] = focus.progress_blocks ?? [];
  if (!before || !after || !after.game_ids.length) return null;
  if (expanded) {
    return (
      <section className="progress-section dash-expanded-panel" aria-label={`Comparar blocos de meio-jogo · ${rhythmLabel(focus.rhythm)}`}>
        <h4 className="dash-subpanel-title">Comparação de blocos de 30 partidas · {rhythmLabel(focus.rhythm)}</h4>
        <BlockTable before={before} after={after} rhythm={focus.rhythm} labels={["Anteriores", "Recentes"]} onOpenGames={onOpenGames} />
        {before.game_ids.length < 30 && <p className="section-note">A comparação precisa de dois blocos completos de 30 partidas.</p>}
      </section>
    );
  }
  return (
    <details className="progress-section">
      <summary>Comparar blocos de meio-jogo · {rhythmLabel(focus.rhythm)}</summary>
      <BlockTable before={before} after={after} rhythm={focus.rhythm} labels={["Anteriores", "Recentes"]} onOpenGames={onOpenGames} />
      {before.game_ids.length < 30 && <p className="section-note">A comparação precisa de dois blocos completos de 30 partidas.</p>}
    </details>
  );
}

const GUIDANCE: Record<ProgressCycle["guidance"], string> = {
  insufficient: "Mantenha a meta. Acompanhe as partidas, as oportunidades do tema e as reapresentações sem ajuda.",
  keep: "Mantenha o treino e acompanhe mais um bloco comparável para verificar se a queda se repete.",
  reduce: "A taxa caiu em dois blocos comparáveis. Você pode espaçar as revisões deste tema.",
  new_examples: "O tema ainda aparece nas partidas apesar dos acertos nas revisões. Treine posições inéditas desse tema.",
  guided: "O tema ainda aparece nas partidas e nas revisões. Reabra dois casos com previsão da réplica.",
  version_unavailable: "A versão da métrica deste ciclo está indisponível.",
};

function cycleGuidance(cycle: ProgressCycle) {
  if (cycle.guidance !== "insufficient" || !cycle.followup) return GUIDANCE[cycle.guidance];
  const { baseline, followup, theme } = cycle;
  if (followup.game_ids.length < 30) return "Mantenha a meta enquanto completa as 30 partidas do ciclo.";
  if (followup.analyzed_games < 30) return "Mantenha a meta. Ainda faltam partidas analisadas neste ciclo.";
  if (baseline.game_ids.length < 30) return "Mantenha a meta. A referência tem menos de 30 partidas neste ritmo e controle.";
  if ([baseline, followup].some((block) => block.themes[theme].opportunities < 30 || block.themes[theme].exposed_games < 10)) {
    return "Mantenha a meta. A comparação pede 30 decisões avaliadas em pelo menos 10 partidas de cada bloco.";
  }
  return "Mantenha a meta até reunir três posições do tema reavaliadas na mesma janela de retenção.";
}

function CycleDetails({ cycle, onOpenGames, onOpenCase }: {
  cycle: ProgressCycle; onOpenGames: OpenGames; onOpenCase: OpenCase;
}) {
  const followup = cycle.followup;
  const examples = followup?.themes[cycle.theme].examples ?? [];
  const guidedCases = examples.filter((example, index) => example.trainable &&
    examples.findIndex((other) => other.trainable && other.game_id === example.game_id) === index).slice(0, 2);
  return (
    <>
      <p>{DECISION_THEME_LABELS[cycle.theme]} · {rhythmLabel(cycle.rhythm)} {controlLabel(cycle.time_control)} · Métrica v{cycle.metric_version}</p>
      <p>{cycle.question}</p>
      <p className="section-note">Início confirmado em {new Date(cycle.started_at).toLocaleString("pt-BR")}.</p>
      {followup && <>
        <p><strong>{followup.game_ids.length}/30 partidas</strong> · {cycle.closed_at ? "Ciclo concluído" : "Ciclo em curso"}
          {followup.analyzed_games < followup.game_ids.length && ` · ${followup.analyzed_games} analisadas`}
        </p>
        <progress max={30} value={followup.game_ids.length} aria-label="Partidas do ciclo" />
        <BlockTable before={cycle.baseline} after={followup} theme={cycle.theme} rhythm={cycle.rhythm}
          labels={["Referência", "Ciclo"]} onOpenGames={onOpenGames} ready={Boolean(cycle.closed_at)} />
        <details>
          <summary>IDs das partidas e corte do ciclo</summary>
          <p>Referência · {cycle.baseline.game_ids.join(", ") || "Sem partidas"}</p>
          <p>Ciclo · {followup.game_ids.join(", ") || "Sem partidas"}</p>
          {cycle.last_game_started_at && <p>Início da última partida incluída · {new Date(cycle.last_game_started_at).toLocaleString("pt-BR")}</p>}
          {cycle.closed_at && <p>Fechamento · {new Date(cycle.closed_at).toLocaleString("pt-BR")}</p>}
        </details>
        {cycle.unverified_starts > 0 && <p>{cycle.unverified_starts} partidas com horário de início indeterminado ficaram fora do ciclo.</p>}
        <p>Posições sem reencontro de treino registrado · {
          followup.themes[cycle.theme].opportunities > cycle.exact_encounters
            ? `${followup.themes[cycle.theme].drops - cycle.exact_drops}/${followup.themes[cycle.theme].opportunities - cycle.exact_encounters} decisões com queda`
            : "Sem oportunidades avaliadas"}</p>
        <p>Reencontro exato após treino · {cycle.exact_encounters
          ? `${cycle.exact_drops}/${cycle.exact_encounters} decisões com queda` : "Ainda sem oportunidade observada"}</p>
      </>}
      <p role="status">{cycleGuidance(cycle)}</p>
      {cycle.guidance === "guided" && guidedCases.map((example, index) => (
        <button key={example.game_id} type="button" className="btn ghost"
          onClick={() => onOpenCase(example.game_id, example.ply, cycle.rhythm)}>Resolver caso {index + 1} sem pistas</button>
      ))}
    </>
  );
}

function controlLabel(control: string) {
  const [seconds, increment] = control.split("+");
  return Number(seconds) % 60 === 0 ? `${Number(seconds) / 60}+${increment}` : `${seconds} s + ${increment} s`;
}

export function TrainingCyclePanel({
  focus,
  onOpenGames,
  onOpenCase,
  refresh,
  expanded = true,
  onActiveCycleChange,
}: {
  focus: MiddlegameFocus[];
  onOpenGames: OpenGames;
  onOpenCase: OpenCase;
  refresh: number;
  expanded?: boolean;
  onActiveCycleChange?: (cycle: ProgressCycle | null) => void;
}) {
  const [cycles, setCycles] = useState<ProgressCycle[] | null>(null);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [posting, setPosting] = useState(false);
  const [draftRhythm, setRhythm] = useState<DecisionRhythm | null>(null);
  const [draftTheme, setTheme] = useState<DecisionTheme | null>(null);
  const [control, setControl] = useState<string | null>(null);
  const [question, setQuestion] = useState("Qual é a resposta mais forte depois do meu lance?");
  const [start, setStart] = useState("");
  const lastPayload = useRef<ProgressCycleRequest | null>(null);
  const rhythm = draftRhythm ?? focus[0]?.rhythm ?? "rapid";
  const theme = draftTheme ?? focus.find((f) => f.rhythm === rhythm)?.recommended_theme ?? "balanced";
  const timeControl = control ?? (rhythm === "rapid" ? "10+0" : "3+0");
  const latest = cycles?.find((cycle) => cycle.closed_at === null) ?? cycles?.[0];

  useEffect(() => {
    const active = cycles?.find((cycle) => cycle.closed_at === null) ?? null;
    onActiveCycleChange?.(active);
  }, [cycles, onActiveCycleChange]);

  useEffect(() => {
    const controller = new AbortController();
    const load = async () => {
      try {
        const next = await api.getProgressCycles(controller.signal);
        if (!Array.isArray(next)) throw new Error("Resposta de ciclos inválida.");
        if (!controller.signal.aborted) { setError(""); setCycles(next); }
      } catch {
        if (!controller.signal.aborted) setError("Ciclos indisponíveis.");
      }
    };
    void load();
    return () => controller.abort();
  }, [refresh, reload]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (posting) return;
    const [minutes, increment] = timeControl.split("+").map(Number);
    const selectedStart = start ? new Date(start) : null;
    if (minutes < 1 || !Number.isSafeInteger(increment)) return;
    const body = {
      theme, rhythm, time_control: `${minutes * 60}+${increment}`, question: question.trim(),
    };
    const previous = lastPayload.current;
    const started_at = selectedStart?.toISOString() ?? previous?.started_at ?? new Date().toISOString();
    const draft = { ...body, started_at };
    const same = previous && Object.entries(draft).every(([key, value]) =>
      previous[key as keyof ProgressCycleRequest] === value);
    const payload = same ? previous : { ...draft, id: crypto.randomUUID(),
      started_at: selectedStart?.toISOString() ?? new Date().toISOString() };
    lastPayload.current = payload;
    setError("");
    setPosting(true);
    try {
      const cycle = await api.startProgressCycle(payload);
      setCycles((current) => [cycle, ...(current ?? []).filter((item) => item.id !== cycle.id)]);
      setStart("");
      lastPayload.current = null;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Não foi possível confirmar o início.");
    } finally {
      setPosting(false);
    }
  }

  if (!expanded) return null;

  return (
    <section className="progress-section dash-expanded-panel" aria-label="Ciclo de 30 partidas">
      <h4 className="dash-subpanel-title">Ciclo de 30 partidas</h4>
      {error && <p role="alert">{error} <button type="button" className="link-btn" onClick={() => setReload(reload + 1)}>Atualizar ciclo</button></p>}
      {latest && <CycleDetails cycle={latest} onOpenGames={onOpenGames} onOpenCase={onOpenCase} />}
      {cycles && (!latest || latest.closed_at) && (
        <details open={latest ? undefined : true}>
          <summary>Iniciar um ciclo</summary>
          <form className="progress-form" onSubmit={(event) => void submit(event)}>
            <label>Tema<select value={theme} onChange={(event) => setTheme(event.target.value as DecisionTheme)}>
              {themes.map((key) => <option key={key} value={key}>{DECISION_THEME_LABELS[key]}</option>)}
            </select></label>
            <label>Ritmo<select value={rhythm} onChange={(event) => { setRhythm(event.target.value as DecisionRhythm); setControl(null); }}>
              <option value="rapid">Rapid</option><option value="blitz">Blitz</option>
            </select></label>
            <label>Controle (minutos + incremento em segundos)
              <input value={timeControl} required pattern="[1-9][0-9]{0,2}[+](0|[1-9][0-9]{0,3})" onChange={(event) => setControl(event.target.value)} />
            </label>
            <label>Pergunta para levar à partida<input value={question} required maxLength={240}
              onChange={(event) => setQuestion(event.target.value)} /></label>
            <label>Data e hora do marco (em branco para agora)
              <input type="datetime-local" value={start} onChange={(event) => setStart(event.target.value)} />
            </label>
            <button type="submit" className="btn" disabled={posting || !question.trim()}>Confirmar início do ciclo</button>
          </form>
        </details>
      )}
      {cycles?.filter((cycle) => cycle !== latest).map((cycle) => (
        <details key={cycle.id}><summary>{new Date(cycle.started_at).toLocaleDateString("pt-BR")} · {DECISION_THEME_LABELS[cycle.theme]}</summary>
          <CycleDetails cycle={cycle} onOpenGames={onOpenGames} onOpenCase={onOpenCase} />
        </details>
      ))}
    </section>
  );
}

export function RetentionPanel({ rhythm, completedToday }: { rhythm: string; completedToday: number }) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<{ rhythm: string; windows: RetentionWindow[] | null } | null>(null);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    void api.getRetention(rhythm, controller.signal).then(
      (windows) => { if (!controller.signal.aborted) setData({ rhythm, windows: Array.isArray(windows) ? windows : null }); },
      () => { if (!controller.signal.aborted) setData({ rhythm, windows: null }); },
    );
    return () => controller.abort();
  }, [rhythm, completedToday, open]);
  const result = data?.rhythm === rhythm ? data : null;
  return (
    <details className="progress-section" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>Retenção sem ajuda</summary>
      <p className="section-note">Primeira resposta na primeira reapresentação de cada posição em cada janela após o estudo inicial.</p>
      {result?.windows ? result.windows.map((window) => (
        <p key={window.min_days}>
          <strong>{window.max_days ? `${window.min_days}–${window.max_days} dias` : `${window.min_days} dias ou mais`}</strong>
          {window.reviewed ? ` · ${window.independent}/${window.reviewed} acertos independentes` : " · dados insuficientes"}
          { ` · ${window.pending} ainda sem reavaliação · ${window.too_early} ainda sem prazo` }
        </p>
      )) : <p>{result ? "Dados de retenção indisponíveis." : "Carregando retenção…"}</p>}
    </details>
  );
}
