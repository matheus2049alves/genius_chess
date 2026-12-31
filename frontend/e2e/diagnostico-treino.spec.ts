import { expect, test, type Page } from "@playwright/test";
import { Chess } from "chess.js";
import type { DrillPresentation, DrillPresentationState, GameSummary, ReviewDrillItem } from "../src/api/types";

const board = new Chess();
const initialFen = board.fen();
board.move("e4");
const item: ReviewDrillItem = {
  id: 25, kind: "game_blunder", ref_id: "move:25",
  fen_before: board.fen(), prev_fen: initialFen, user_color: "black",
  opponent_last_move_uci: "e2e4", line_prefix_uci: ["e2e4"],
  played_uci: "f7f6", played_san: "f6", best_uci: "e7e5", best_san: "e5", cp_loss: 350,
  eco: "C20", opening_name: "Abertura do Teste", opponent: "Oponente oculto",
  played_at: "2026-12-28", context_text: "Vitória · jogou f6 e permitiu Dh5+.",
  ease: 2.5, interval_days: 1, streak: 0, due_at: "2026-12-28",
  game_id: 2, ply: 2, move_number: 1, win_pct_loss: 30, refutation_san: "Dh5+",
  line_moves_uci: null, line_moves_san: null,
};
const game: GameSummary = {
  id: 2, source: "chesscom", external_id: "test", white: "Oponente oculto", black: "Aluno",
  user_color: "black", time_class: "rapid", result: "0-1", eco: "C20", opening_name: "Abertura do Teste",
  played_at: "2026-12-28", analyzed_at: null, analysis_status: "done",
  user_outcome: "win", opponent: "Oponente oculto", user_elo: null, opponent_elo: null,
  accuracy_pct: null, blunders_count: 1, blind_review_ply: 2, termination: null,
};
const theme = {
  theme: "balanced", opportunities: 42, drops: 2, rate_pct: 4.76, exposed_games: 12,
  affected_games: 2, trainable_drops: 1, insufficient_sample: false, drops_by_block: [1, 1],
  still_advantage: 0, lost_advantage: 0, turned_inferior: 2,
  examples: [{ game_id: 2, ply: 2, trainable: true }, { game_id: 3, ply: 5, trainable: false }],
};

async function mockFlow(page: Page) {
  let presentation: DrillPresentation | null = null;
  let seriesRequests = 0;
  let attemptRequests = 0;
  const state: DrillPresentationState = {
    next_sequence: 1, line_step: 0, hint_shown: false, used_hint: false, had_error: false,
    revealed: false, solved: false, alternative: false, first_outcome: null, last_outcome: null, feedback: "",
  };
  await page.route((url) => url.pathname.startsWith("/api/"), async (route) => {
    const url = new URL(route.request().url());
    switch (url.pathname) {
      case "/api/analytics/weaknesses": {
        const hasData = url.searchParams.get("side") !== "white";
        return route.fulfill({ json: {
          games_analyzed: hasData ? 42 : 0, overall_accuracy_pct: 80, ratings: { rapid: 1600 },
          opening: { by_eco: [], avg_exit_eval_cp: 0, avg_cp_loss: 20, early_mistake_rate_pct: 0 },
          middlegame: { acpl: 90, blunders_per_game: 1, missed_chances_per_game: 0 },
          endgame: { acpl: 20, conversion_rate: null, defense_rate: null },
          profile: { label: "Equilibrado", confidence: "low", reasons: [] }, top_blunders: [],
          middlegame_focus: hasData ? [{
            rhythm: "rapid", game_ids: Array.from({ length: 42 }, (_, index) => index + 1),
            block_sizes: [30, 12], decisions: 100, drops: 6, recommended_theme: "balanced", themes: [theme],
          }] : [],
        } });
      }
      case "/api/analytics/progress-cycles":
        return route.fulfill({ json: [] });
      case "/api/games":
        expect(url.searchParams.getAll("ids")).toEqual(["2", "3"]);
        expect(url.searchParams.has("eco")).toBe(false);
        return route.fulfill({ json: { total: 2, items: [game, { ...game, id: 3, opponent: "Outro oponente" }] } });
      case "/api/games/2":
        return route.fulfill({ json: {
          ...game, pgn_raw: "1. e4 f6", key_moments: [2],
          moves: [
            { id: 1, ply: 1, fen_before: initialFen, played_uci: "e2e4", san: "e4", phase: "opening",
              move_number: 1, is_user_move: false, clock_left_sec: null, time_spent_sec: null },
            { id: 2, ply: 2, fen_before: item.fen_before, played_uci: "f7f6", san: "f6", phase: "middlegame",
              move_number: 1, is_user_move: true, eval_before_cp: 0, eval_after_cp: 350, win_pct_loss: 30,
              clock_left_sec: null, time_spent_sec: null },
          ],
        } });
      case "/api/reviews/focus":
        expect(route.request().postDataJSON()).toEqual({ game_id: 2, ply: 2 });
        return route.fulfill({ json: item });
      case "/api/reviews/focus-series":
        seriesRequests++;
        expect(route.request().postDataJSON()).toMatchObject({ rhythm: "rapid", theme: "balanced" });
        return route.fulfill({ json: { items: [{ item, reason: "due", matches_theme: false }] } });
      case "/api/reviews/daily-session":
        return route.fulfill({ json: {
          completed_today: 15, active_due_count: 0, backlog_new_count: 0, items: [], presentation,
        } });
      case "/api/reviews/presentations":
        presentation = { id: route.request().postDataJSON().id, item, state };
        return route.fulfill({ json: presentation });
      default:
        if (url.pathname.endsWith("/reply")) {
          state.reply_prediction = { predicted_uci: null, predicted_san: null, played_san: "Dh5+", engine_san: null, engine_source: null };
          return route.fulfill({ json: state.reply_prediction });
        }
        if (url.pathname.endsWith("/attempts")) {
          attemptRequests++;
          expect(route.request().postDataJSON()).toMatchObject({ action: "move", played_uci: "e7e5" });
          Object.assign(state, {
            solved: true, first_outcome: "correct", last_outcome: "correct", next_sequence: 2, feedback: "Exato.",
          });
          return route.fulfill({ json: state });
        }
        return route.fulfill({ json: { completed_today: 15 } });
    }
  });
  await page.goto("/");
  return { seriesRequests: () => seriesRequests, attemptRequests: () => attemptRequests };
}

async function playE5(page: Page) {
  const board = page.locator("cg-board");
  await board.scrollIntoViewIfNeeded();
  const bounds = (await board.boundingBox())!;
  const x = bounds.x + 3.5 * bounds.width / 8;
  const from = bounds.y + 6.5 * bounds.height / 8;
  const to = bounds.y + 4.5 * bounds.height / 8;
  await page.mouse.move(x, from);
  await page.mouse.down();
  await page.mouse.move(x, to, { steps: 8 });
  await page.mouse.up();
}

test("a lista abre os IDs do tema e a volta preserva cor e período", async ({ page }) => {
  await mockFlow(page);
  await page.getByRole("button", { name: "Pretas", exact: true }).click();
  await page.getByRole("combobox", { name: "Período" }).selectOption("90d");
  await page.getByRole("button", { name: "Ver 2 partidas" }).click();
  await expect(page.getByText("2 partidas analisadas.")).toBeVisible();
  await page.getByRole("button", { name: "Lance 1…" }).click();
  await expect(page.getByRole("region", { name: "Análise da partida" })).toBeVisible();
  await page.getByRole("button", { name: "Partidas do tema" }).click();
  await expect(page.getByText("2 partidas analisadas.")).toBeVisible();
  await page.getByRole("button", { name: /Voltar para Diagnóstico/ }).click();
  await expect(page.getByRole("button", { name: "Pretas", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("combobox", { name: "Período" })).toHaveValue("90d");
  await page.getByRole("button", { name: "Brancas", exact: true }).click();
  await page.getByRole("button", { name: "Limpar recorte" }).click();
  await expect(page.getByRole("combobox", { name: "Período" })).toHaveValue("all");
});

test("a série curta conserva a posição na recarga e só mostra a solução após o lance", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const flow = await mockFlow(page);
  await page.getByRole("button", { name: "Treinar sem pistas · Perto do equilíbrio" }).click();
  const region = page.getByRole("region", { name: "Treino diário" });
  await expect(region.getByText(/menos de cinco posições/)).toBeVisible();
  await expect(region.getByText("Pretas jogam")).toBeVisible();
  await expect(region.getByRole("button", { name: /1\.\s*e4/ })).toBeVisible();
  await page.keyboard.press("d");
  expect(flow.attemptRequests()).toBe(0);
  for (const spoiler of ["Dh5", "Vitória", "f6", "e5", "Oponente oculto", "Capivarada", "Dica", "Mostrar resposta", "outro tema"]) {
    expect(await region.ariaSnapshot()).not.toContain(spoiler);
  }
  await page.reload();
  await expect(region.getByRole("heading", { name: "Resolver sem pistas" })).toBeVisible();
  expect(flow.seriesRequests()).toBe(1);
  await page.waitForFunction(() => document.querySelector("cg-board")?.querySelector("square.last-move"));
  await playE5(page);
  await region.getByRole("button", { name: "Pular previsão" }).click();
  await expect(region.getByText("Acerto independente na primeira tentativa")).toBeVisible();
  await expect(region.getByText("Revisão devida de outro tema")).toBeVisible();
  await region.getByRole("button", { name: "Abrir análise livre" }).click();
  await expect(page.getByRole("region", { name: "Análise da partida" })).toBeVisible();
  await page.getByRole("button", { name: /Voltar para Treino/ }).click();
  await expect(region.getByText("Acerto independente na primeira tentativa")).toBeVisible();
});

test("na lista de partidas é possível jogar antes de abrir a revisão", async ({ page }) => {
  await mockFlow(page);
  await page.getByRole("button", { name: "Ver 2 partidas" }).click();
  await page.getByRole("row").filter({ hasText: "Oponente oculto" }).getByRole("button", {
    name: "Resolver sem pistas",
  }).click();
  await expect(page.getByRole("heading", { name: "Resolver sem pistas" })).toBeVisible();
  await expect(page.getByText("Pretas jogam")).toBeVisible();
  await expect(page.getByRole("button", { name: "Abrir análise livre" })).toHaveCount(0);
});
