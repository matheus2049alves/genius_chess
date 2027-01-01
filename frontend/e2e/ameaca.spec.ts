import { expect, test, type Page } from "@playwright/test";
import { Chess } from "chess.js";
import type { GameDetail, PositionThreatResponse, ReviewDrillItem } from "../src/api/types";

const threatFen = "6k1/2q2ppp/8/8/8/8/5PPP/2R3K1 b - - 0 26";
const nullFen = "6k1/2q2ppp/8/8/8/8/5PPP/2R3K1 w - - 0 27";

const threatPayload: PositionThreatResponse = {
  fen: threatFen,
  null_fen: nullFen,
  has_threat: true,
  threat_kind: "capture",
  threat_uci: "c1c7",
  threat_san: "Rxc7",
  pv_uci: ["c1c7", "g8f8"],
  pv_san: "27.Rxc7 Kf8",
  arrows: [{ orig: "c1", dest: "c7", kind: "err" }],
  target_square: "c7",
  summary: "Ameaça capturar a dama em c7 (Rxc7).",
  eval_cp: 950,
  mate_in: null,
  cached: false,
  source: "engine",
};

const gameDetail: GameDetail = {
  id: 77,
  source: "chesscom",
  external_id: "threat-game",
  white: "Rival Ameaça",
  black: "Aluno",
  user_color: "black",
  time_class: "rapid",
  result: "1-0",
  eco: null,
  opening_name: null,
  played_at: "2026-12-30",
  analyzed_at: null,
  analysis_status: "done",
  user_outcome: "loss",
  opponent: "Rival Ameaça",
  user_elo: null,
  opponent_elo: null,
  accuracy_pct: null,
  blunders_count: 1,
  termination: null,
  pgn_raw: "1.e4 e5",
  key_moments: [],
  moves: [
    {
      id: 1,
      ply: 1,
      fen_before: "6k1/2q2ppp/8/8/8/8/5PPP/R5K1 w - - 0 26",
      played_uci: "a1c1",
      san: "Rc1",
      best_uci: "a1c1",
      best_san: "Rc1",
      eval_before_cp: 0,
      eval_after_cp: 950,
      phase: "middlegame",
      cp_loss: 0,
      is_user_move: false,
      move_number: 26,
      judgment: "best",
      refutation_san: null,
      win_pct_user: 10,
      win_pct_loss: 0,
      clock_left_sec: null,
      time_spent_sec: null,
    },
  ],
};

const drillItem: ReviewDrillItem = {
  id: 88,
  kind: "game_blunder",
  ref_id: "move:88",
  fen_before: threatFen,
  user_color: "black",
  played_uci: "g7g6",
  played_san: "g6",
  best_uci: "c7b8",
  best_san: "Qb8",
  cp_loss: 900,
  eco: null,
  opening_name: null,
  opponent: "Rival Treino Ameaça",
  played_at: "2026-12-30",
  context_text: "Contra Rival Treino Ameaça · lance 26: você jogou g6.",
  ease: 2.5,
  interval_days: 0,
  streak: 0,
  due_at: "2026-12-30",
  game_id: 77,
  ply: 52,
  move_number: 26,
  prev_fen: null,
  opponent_last_move_uci: "a1c1",
  win_pct_loss: 45,
  refutation_san: "Rxc7",
  line_moves_uci: null,
  line_moves_san: null,
  best_pv_uci: ["c7b8"],
  refutation_pv_uci: ["c1c7"],
  explanation_why_failed: "Após g6, Rxc7 captura a dama.",
  explanation_why_best: "Qb8 salva a dama.",
  explanation_themes: ["defesa"],
};

async function setupMocks(page: Page) {
  let threatCalls = 0;
  let state = {
    next_sequence: 1,
    line_step: 0,
    hint_shown: false,
    used_hint: false,
    had_error: false,
    revealed: false,
    solved: false,
    alternative: false,
    first_outcome: null as "correct" | "incorrect" | "unavailable" | null,
    last_outcome: null as "correct" | "incorrect" | "unavailable" | "hint" | "reveal" | null,
    feedback: "",
  };

  // Sanity check that FEN is valid for chess.js
  expect(new Chess(threatFen).fen()).toBe(threatFen);

  await page.route((url) => url.pathname.startsWith("/api/"), async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;

    if (path === "/api/analytics/progress-cycles" || path === "/api/reviews/retention") {
      return route.fulfill({ json: [] });
    }
    if (path.endsWith("/weaknesses")) {
      return route.fulfill({
        json: {
          games_analyzed: 1,
          overall_accuracy_pct: 80,
          ratings: { rapid: 1600 },
          opening: { by_eco: [], avg_exit_eval_cp: 0, avg_cp_loss: 20, early_mistake_rate_pct: 0 },
          middlegame: { acpl: 90, blunders_per_game: 1, missed_chances_per_game: 0 },
          endgame: { acpl: 20, conversion_rate: null, defense_rate: null },
          profile: { label: "Equilibrado", confidence: "low", reasons: [] },
          top_blunders: [],
        },
      });
    }
    if (path === "/api/analysis/threat") {
      threatCalls++;
      return route.fulfill({ json: threatPayload });
    }
    if (path === "/api/games/77") {
      return route.fulfill({ json: gameDetail });
    }
    if (path.startsWith("/api/games")) {
      return route.fulfill({ json: { items: [gameDetail] } });
    }
    if (path.startsWith("/api/reviews/daily-session")) {
      return route.fulfill({
        json: { items: [drillItem], completed_today: 0, active_due_count: 1, backlog_new_count: 0 },
      });
    }
    if (path === "/api/reviews/presentations" && req.method() === "PUT") {
      const body = req.postDataJSON() as { id: string };
      return route.fulfill({ json: { id: body.id, item: drillItem, state } });
    }
    if (path.endsWith("/attempts") && req.method() === "PUT") {
      state = {
        ...state,
        next_sequence: state.next_sequence + 1,
        revealed: true,
        first_outcome: "incorrect",
        last_outcome: "reveal",
        feedback: "Resposta revelada.",
      };
      return route.fulfill({ json: state });
    }
    return route.fulfill({ json: { completed_today: 0 } });
  });

  return { getThreatCalls: () => threatCalls };
}

test("Partidas ativa/desativa ⚡ Ameaça com atalho X e cache local", async ({ page }) => {
  const { getThreatCalls } = await setupMocks(page);
  await page.goto("/");
  await page.getByRole("navigation").getByRole("button", { name: /Partidas/ }).click();
  await page.getByRole("row").filter({ hasText: gameDetail.opponent! }).click();

  // Partida já abre no último/único lance (26.Rc1, dama em c7 ameaçada)
  const toggle = page.getByRole("button", { name: "⚡ Ameaça" });
  await expect(toggle).toBeVisible();
  await toggle.click();
  const strip = page.locator(".game-threat-strip");
  await expect(strip).toBeVisible();
  await expect(strip).toContainText("Ameaça capturar a dama em c7");
  await expect.poll(() => page.locator(".cg-shapes g > *").count()).toBeGreaterThanOrEqual(1);
  expect(getThreatCalls()).toBe(1);

  // Atalho X desliga e religa usando cache (sem nova chamada HTTP)
  await page.keyboard.press("x");
  await expect(strip).toHaveCount(0);
  await page.keyboard.press("x");
  await expect(strip).toBeVisible();
  expect(getThreatCalls()).toBe(1);
});

test("Treino exibe ⚡ Ver ameaça só após responder e permite inspecionar a linha", async ({ page }) => {
  await setupMocks(page);
  await page.goto("/");
  await page.getByRole("navigation").getByRole("button", { name: /Treino/ }).click();
  await expect(page.getByText("vs Rival Treino Ameaça")).toBeVisible();

  await expect(page.getByRole("button", { name: "⚡ Ver ameaça" })).toHaveCount(0);
  await page.getByRole("button", { name: "Mostrar resposta" }).click();

  await page.getByRole("button", { name: "⚡ Ver ameaça" }).click();
  const strip = page.locator(".drill-threat-strip");
  await expect(strip).toBeVisible();
  await expect(strip).toContainText("Ameaça capturar a dama em c7");
  await expect.poll(() => page.locator(".cg-shapes g > *").count()).toBeGreaterThanOrEqual(1);

  // Clica no lance da ameaça (Rxc7) e confirma que a torre branca foi para c7
  await strip.locator(".drill-replay-mv").nth(1).click();
  await expect.poll(() =>
    page.locator("cg-board piece.white.rook").evaluateAll((pieces) =>
      pieces.some((piece) => (piece as HTMLElement & { cgKey?: string }).cgKey === "c7"),
    ),
  ).toBe(true);

  // Esc fecha a ameaça e restaura a posição original
  await page.keyboard.press("Escape");
  await expect(strip).toHaveCount(0);
  await expect.poll(() =>
    page.locator("cg-board piece.white.rook").evaluateAll((pieces) =>
      pieces.some((piece) => (piece as HTMLElement & { cgKey?: string }).cgKey === "c1"),
    ),
  ).toBe(true);
});
