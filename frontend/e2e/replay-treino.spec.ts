import { expect, test, type Page } from "@playwright/test";
import { Chess } from "chess.js";
import type { ReviewDrillItem } from "../src/api/types";

const pos = new Chess();
pos.move("e4");
pos.move("e5");
pos.move("Nf3");
pos.move("Nc6");
pos.move("Bc4");
pos.move("Bc5");

const baseDrill: ReviewDrillItem = {
  id: 42,
  kind: "game_blunder",
  ref_id: "move:42",
  fen_before: pos.fen(),
  user_color: "white",
  played_uci: "h2h3",
  played_san: "h3",
  best_uci: "c2c3",
  best_san: "c3",
  cp_loss: 180,
  eco: "C50",
  opening_name: "Italian Game",
  opponent: "Rival Replay",
  played_at: "2026-12-30",
  context_text: "Contra Rival Replay (2026-12-30) · abertura, lance 4: você jogou h3.",
  ease: 2.5,
  interval_days: 0,
  streak: 0,
  due_at: "2026-12-30",
  game_id: 99,
  ply: 7,
  move_number: 4,
  prev_fen: null,
  opponent_last_move_uci: null,
  win_pct_loss: 22,
  refutation_san: "d5 exd5 Nf6",
  line_moves_uci: null,
  line_moves_san: null,
  best_pv_uci: ["c2c3", "g8f6", "d2d4"],
  refutation_pv_uci: ["d7d5", "e4d5", "g8f6"],
  explanation_why_failed: "Após h3, a resposta d5 ganha centro e iniciativa.",
  explanation_why_best: "c3 prepara d4 com segurança.",
  explanation_themes: ["controle central"],
};

async function setupReplayMocks(page: Page, drill: ReviewDrillItem) {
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
    if (path.startsWith("/api/reviews/daily-session")) {
      return route.fulfill({
        json: { items: [drill], completed_today: 0, active_due_count: 1, backlog_new_count: 0 },
      });
    }
    if (path === "/api/reviews/presentations" && req.method() === "PUT") {
      const body = req.postDataJSON() as { id: string };
      return route.fulfill({ json: { id: body.id, item: drill, state } });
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
    return route.fallback();
  });
}

test("replay inline da punição, melhor linha e hover no card Por quê?", async ({ page }) => {
  await setupReplayMocks(page, baseDrill);
  await page.goto("/");
  await page.getByRole("navigation").getByRole("button", { name: /Treino/ }).click();
  await expect(page.getByText("vs Rival Replay")).toBeVisible();

  // Antes de responder não há botões de replay
  await expect(page.getByRole("button", { name: "▶ Ver punição" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "▶ Ver melhor" })).toHaveCount(0);

  // Revela a resposta
  await page.getByRole("button", { name: "Mostrar resposta" }).click();
  const punishBtn = page.getByRole("button", { name: "▶ Ver punição" });
  const bestBtn = page.getByRole("button", { name: "▶ Ver melhor" });
  await expect(punishBtn).toBeVisible();
  await expect(bestBtn).toBeVisible();

  // Hover no lance da explicação desenha forma em .cg-shapes e limpa ao sair
  const shapeCount = () => page.locator(".cg-shapes g > *").count();
  const hoverChip = page.locator(".drill-why-card .chess-ref-chip").filter({ hasText: "d5" }).first();
  await hoverChip.hover();
  await expect.poll(shapeCount).toBeGreaterThanOrEqual(1);
  await page.locator(".drill-why-head").hover();

  // Abre replay da punição e navega passo a passo
  await punishBtn.click();
  const strip = page.locator(".drill-replay-strip");
  await expect(strip).toBeVisible();
  await expect(strip.locator(".drill-replay-mv")).toHaveCount(4);

  // Clica no 2º passo (resposta d5 das pretas) e confirma mudança de peça no tabuleiro
  await strip.locator(".drill-replay-mv").nth(1).click();
  await expect.poll(() =>
    page.locator("cg-board piece.black.pawn").evaluateAll((pieces) =>
      pieces.some((piece) => (piece as HTMLElement & { cgKey?: string }).cgKey === "d5"),
    ),
  ).toBe(true);

  // Navega com botão próximo e volta com Escape
  await page.getByRole("button", { name: "Próximo lance da linha" }).click();
  await expect(strip.locator(".drill-replay-mv").nth(2)).toHaveClass(/active/);
  await page.keyboard.press("Escape");
  await expect(strip).toHaveCount(0);
  await expect.poll(() =>
    page.locator("cg-board piece.black.pawn").evaluateAll((pieces) =>
      pieces.some((piece) => (piece as HTMLElement & { cgKey?: string }).cgKey === "d7"),
    ),
  ).toBe(true);

  // Alterna para Melhor linha
  await bestBtn.click();
  await expect(strip).toBeVisible();
  await expect(strip.locator(".drill-replay-badge")).toHaveText("Melhor");
});

test("replay busca PV sob demanda com require_pv quando cache está incompleto", async ({ page }) => {
  const drillNoPv: ReviewDrillItem = {
    ...baseDrill,
    refutation_pv_uci: [],
    best_pv_uci: ["c2c3"],
  };
  await setupReplayMocks(page, drillNoPv);

  const requestedPayloads: Array<Record<string, unknown>> = [];
  await page.route("**/api/analysis/position", async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>;
    requestedPayloads.push(body);
    await route.fulfill({
      json: {
        fen: body.fen,
        eval_cp: -140,
        mate_in: null,
        best_uci: "d7d5",
        best_san: "d5",
        pv_uci: ["d7d5", "e4d5", "g8f6"],
        pv_san: "4...d5 5.exd5 Nf6",
        cached: false,
      },
    });
  });

  await page.goto("/");
  await page.getByRole("navigation").getByRole("button", { name: /Treino/ }).click();
  await expect(page.getByText("vs Rival Replay")).toBeVisible();
  await page.getByRole("button", { name: "Mostrar resposta" }).click();

  await page.getByRole("button", { name: "▶ Ver punição" }).click();
  const strip = page.locator(".drill-replay-strip");
  await expect(strip).toBeVisible();
  await expect(strip.locator(".drill-replay-mv")).toHaveCount(4);
  expect(requestedPayloads).toHaveLength(1);
  expect(requestedPayloads[0].require_pv).toBe(true);
});

test("lentes estruturadas de Erro e Melhor projetam setas e casas no tabuleiro", async ({ page }) => {
  const drillWithLens: ReviewDrillItem = {
    ...baseDrill,
    explanation_best_arrows: [
      { orig: "c2", dest: "c3", kind: "best" },
      { orig: "c3", dest: "d4", kind: "plan" },
    ],
    explanation_best_squares: [{ square: "d4", kind: "strong" }],
    explanation_error_arrows: [
      { orig: "h2", dest: "h3", kind: "err" },
      { orig: "d7", dest: "d5", kind: "opp" },
    ],
    explanation_error_squares: [{ square: "d5", kind: "weak" }],
  };
  await setupReplayMocks(page, drillWithLens);
  await page.goto("/");
  await page.getByRole("navigation").getByRole("button", { name: /Treino/ }).click();
  await expect(page.getByText("vs Rival Replay")).toBeVisible();

  // Antes de responder não há formas geométricas no tabuleiro
  await expect(page.locator(".cg-shapes g > *")).toHaveCount(0);

  await page.getByRole("button", { name: "Mostrar resposta" }).click();
  // Após responder, renderiza imediatamente as 2 setas + 1 destaque da lente "Melhor"
  await expect.poll(() => page.locator(".cg-shapes g > *").count()).toBeGreaterThanOrEqual(3);

  // Passar o mouse na linha "Erro:" (fora do chip de lance) projeta a lente de erro
  const errorRow = page.locator(".drill-why-row").first();
  await errorRow.hover({ position: { x: 8, y: 8 } });
  await expect(errorRow).toHaveClass(/is-interactive/);
  await expect.poll(() => page.locator(".cg-shapes g > *").count()).toBeGreaterThanOrEqual(3);
});
