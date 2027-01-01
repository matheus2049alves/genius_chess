import { expect, test, type Page } from "@playwright/test";
import { Chess } from "chess.js";
import type { DecisionTheme, ProgressCycleRequest } from "../src/api/types";

const board = new Chess();
board.move("e4");
const item = {
  id: 12, kind: "game_blunder", ref_id: "move:12", fen_before: board.fen(),
  prev_fen: new Chess().fen(), line_prefix_uci: ["e2e4"], opponent_last_move_uci: "e2e4",
  user_color: "black", game_id: 9, ply: 2, played_uci: "f7f6", played_san: "f6",
  best_uci: "e7e5", best_san: "e5", context_text: "Na partida, Dh5+. ",
};
const rate = { opportunities: 0, drops: 0, exposed_games: 0, affected_games: 0, rate_pct: null, examples: [] };
const theme: DecisionTheme = "balanced";
const block = { game_ids: [], analyzed_games: 0, overall: rate, themes: { balanced: rate },
  own_rating: null, opponent_rating: null };
const historicalRate = { ...rate, opportunities: 45, exposed_games: 30, rate_pct: 0 };
const historic = {
  ...block, analyzed_games: 30, overall: historicalRate,
  themes: { balanced: historicalRate, advantage: rate, defense: rate, slight_advantage: rate, after_opponent_error: rate },
  own_rating: 1600, opponent_rating: 1610,
};
const report = {
  games_analyzed: 10, ratings: { rapid: 1600 }, overall_accuracy_pct: null,
  opening: { by_eco: [], avg_exit_eval_cp: 0, avg_cp_loss: 20, early_mistake_rate_pct: 0 },
  middlegame: { acpl: 70, blunders_per_game: 1 }, endgame: { acpl: 20, conversion_rate: null, defense_rate: null },
  profile: { label: "Equilibrado", confidence: "low", reasons: [] }, top_blunders: [],
  middlegame_focus: [{
    rhythm: "rapid", game_ids: [9], block_sizes: [1, 0], decisions: 1, drops: 1,
    recommended_theme: theme,
    progress_blocks: [0, 30].map((start) => ({ ...historic, game_ids: Array.from({ length: 30 }, (_, i) => start + i + 1) })),
    themes: [{
      ...rate, theme, opportunities: 1, drops: 1, trainable_drops: 1, affected_games: 1,
      exposed_games: 1, turned_inferior: 1, drops_by_block: [1, 0], examples: [{ game_id: 9, ply: 2, trainable: true }],
    }],
  }],
};

function setup(page: Page) {
  let cycleRequest: ProgressCycleRequest | undefined;
  let pid: string | undefined;
  let grade = 0;
  const state = {
    next_sequence: 1, line_step: 0, hint_shown: false, used_hint: false, had_error: false,
    revealed: false, solved: false, alternative: false, first_outcome: null as string | null,
    last_outcome: null as string | null, feedback: "", reply_prediction: null as object | null,
  };
  const cycle = () => cycleRequest && {
    ...cycleRequest, baseline: block, followup: { ...block, game_ids: [44], analyzed_games: 1 },
    closed_at: null, last_game_started_at: null, metric_version: 1, guidance: "insufficient",
    unverified_starts: 1, exact_encounters: 0, exact_drops: 0,
  };
  const mock = page.route((url) => url.pathname.startsWith("/api/"), async (route) => {
    const path = new URL(route.request().url()).pathname;
    switch (path) {
      case "/api/analytics/weaknesses":
        return route.fulfill({ json: report });
      case "/api/analytics/progress-cycles":
        if (route.request().method() === "PUT") cycleRequest = route.request().postDataJSON();
        return route.fulfill({ json: route.request().method() === "PUT" ? cycle() : cycleRequest ? [cycle()] : [] });
      case "/api/reviews/retention":
        return route.fulfill({ json: [
          { min_days: 7, max_days: 20, independent: 1, reviewed: 3, pending: 1, too_early: 0 },
          { min_days: 21, max_days: null, independent: 0, reviewed: 0, pending: 0, too_early: 4 },
        ] });
      case "/api/reviews/focus-series":
        return route.fulfill({ json: { items: [{ item, reason: "recent", matches_theme: true }] } });
      case "/api/reviews/daily-session":
        return route.fulfill({ json: { items: [], completed_today: 0, presentation: pid ? { id: pid, item, state } : null } });
      case "/api/reviews/presentations":
        pid = route.request().postDataJSON().id;
        return route.fulfill({ json: { id: pid, item, state } });
      default:
        if (path.endsWith("/attempts")) {
          expect(route.request().postDataJSON().played_uci).toBe("e7e5");
          Object.assign(state, { solved: true, first_outcome: "correct", last_outcome: "correct", next_sequence: 2 });
          return route.fulfill({ json: state });
        }
        if (path.endsWith("/reply")) {
          expect(route.request().postDataJSON().played_uci).toBe("g1f3");
          state.reply_prediction = { predicted_uci: "g1f3", predicted_san: "Nf3", played_san: "Qh5+", engine_san: null, engine_source: null };
          return route.fulfill({ json: state.reply_prediction });
        }
        if (path.endsWith("/completion")) {
          grade = route.request().postDataJSON().quality;
          return route.fulfill({ json: { completed_today: 1, due_date: "2027-01-01", classification: "independent", interval_days: 1 } });
        }
        return route.fulfill({ json: {} });
    }
  });
  return { mock, request: () => cycleRequest, grade: () => grade };
}

async function drag(page: Page, file: number, rank: number, toFile: number, toRank: number) {
  const board = page.locator("cg-board");
  await board.scrollIntoViewIfNeeded();
  const rect = (await board.boundingBox())!;
  const cell = rect.width / 8;
  await page.mouse.move(rect.x + (file + .5) * cell, rect.y + (rank + .5) * cell);
  await page.mouse.down();
  await page.mouse.move(rect.x + (toFile + .5) * cell, rect.y + (toRank + .5) * cell, { steps: 8 });
  await page.mouse.up();
}

test("confirma o ciclo, mantém o recorte na recarga e indica a amostra insuficiente", async ({ page }) => {
  const flow = setup(page);
  await flow.mock;
  await page.goto("/");
  await page.getByRole("button", { name: "Comparar blocos de 30 partidas" }).click();
  const overall = page.getByRole("row").filter({ has: page.getByRole("rowheader", { name: "Meio-jogo", exact: true }) });
  await expect(overall.getByRole("cell").last()).toHaveText("0,00 pp");
  await page.getByRole("button", { name: "Iniciar ciclo de 30 partidas" }).click();
  const cycle = page.getByRole("region", { name: "Ciclo de 30 partidas" });
  await cycle.getByLabel("Pergunta para levar à partida").fill("Qual é a réplica à captura?");
  await cycle.getByRole("button", { name: "Confirmar início do ciclo" }).click();
  await expect(cycle.getByText("Ciclo em curso", { exact: false })).toBeVisible();
  expect(flow.request()).toMatchObject({ time_control: "600+0", rhythm: "rapid", theme: "balanced",
    question: "Qual é a réplica à captura?" });
  await expect(cycle.getByText("1/30 partidas")).toBeVisible();
  await expect(cycle.getByText("Amostra insuficiente")).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "Ver ciclo" }).click();
  await cycle.getByText("IDs das partidas e corte do ciclo").click();
  await expect(cycle.getByText("Ciclo · 44")).toBeVisible();
  await expect(cycle.getByText(/horário de início indeterminado/)).toBeVisible();
  await page.getByRole("button", { name: "Iniciar treino de hoje" }).click();
  await page.getByText("Retenção sem ajuda", { exact: true }).click();
  await expect(page.getByText(/1\/3 acertos independentes · 1 ainda sem reavaliação/)).toBeVisible();
  await expect(page.getByText(/21 dias ou mais · dados insuficientes/)).toBeVisible();
});

test("joga pelo rival e conclui o exercício mesmo sem indicação do motor", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const flow = setup(page);
  await flow.mock;
  await page.goto("/");
  await page.getByRole("button", { name: "Iniciar treino de hoje" }).click();
  await expect(page.getByText("Pretas jogam")).toBeVisible();
  await page.waitForFunction(() => Boolean(document.querySelector("cg-board square.last-move")));
  await drag(page, 3, 6, 3, 4);
  await expect(page.getByRole("heading", { name: "O que o rival poderia ter jogado?" })).toBeVisible();
  await expect(page.getByText("Brancas jogam")).toBeVisible();
  await expect(page.getByText(/Dh5/)).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("heading", { name: "O que o rival poderia ter jogado?" })).toBeVisible();
  await drag(page, 1, 0, 2, 2);
  await expect(page.getByText("Indicação do motor indisponível.")).toBeVisible();
  await expect(page.getByText("Acerto independente na primeira tentativa")).toBeVisible();
  await page.getByRole("button", { name: /Continuar · Bom/ }).click();
  await expect(page.getByRole("heading", { name: "Sessão concluída!" })).toBeVisible();
  expect(flow.grade()).toBe(4);
});
