import { expect, test, type Page } from "@playwright/test";
import { Chess } from "chess.js";
import type { GameDetail, ReviewDrillItem } from "../src/api/types";

const SQ_LIGHT = "rgb(236, 224, 198)"; // #ece0c6
const SQ_DARK = "rgb(86, 117, 95)"; // #56755f

const board = new Chess();
board.move("e4");

const blackDrillItem: ReviewDrillItem = {
  id: 1,
  kind: "tactic",
  ref_id: "move:1",
  fen_before: board.fen(),
  user_color: "black",
  played_uci: "f7f6",
  played_san: "f6",
  best_uci: "e7e5",
  best_san: "e5",
  cp_loss: 200,
  eco: null,
  opening_name: null,
  opponent: "Rival Treino",
  played_at: "2026-12-01",
  context_text: "Contra Rival Treino",
  ease: 2.5,
  interval_days: 0,
  streak: 0,
  due_at: "2026-12-01",
  game_id: 1,
  ply: 2,
  move_number: 1,
  prev_fen: null,
  opponent_last_move_uci: null,
  win_pct_loss: 30,
  refutation_san: null,
  line_moves_uci: null,
  line_moves_san: null,
};

const whiteGame: GameDetail = {
  id: 10,
  source: "chesscom",
  external_id: "white-coords-test",
  white: "Aluno",
  black: "Rival Análise",
  user_color: "white",
  time_class: "rapid",
  result: "1-0",
  eco: null,
  opening_name: null,
  played_at: "2026-12-01",
  analyzed_at: null,
  analysis_status: "done",
  user_outcome: "win",
  opponent: "Rival Análise",
  user_elo: null,
  opponent_elo: null,
  accuracy_pct: null,
  blunders_count: 0,
  termination: null,
  pgn_raw: "1.e4 e5",
  key_moments: [],
  moves: [
    {
      id: 1,
      ply: 1,
      fen_before: new Chess().fen(),
      played_uci: "e2e4",
      san: "e4",
      best_uci: "e2e4",
      best_san: "e4",
      eval_before_cp: 20,
      eval_after_cp: 20,
      phase: "opening",
      cp_loss: 0,
      is_user_move: true,
      move_number: 1,
      judgment: "best",
      refutation_san: null,
      win_pct_user: 52,
      win_pct_loss: 0,
      clock_left_sec: null,
      time_spent_sec: null,
    },
  ],
};

async function mockCommonApi(page: Page) {
  await page.route((url) => url.pathname.startsWith("/api/"), async (route) => {
    const path = new URL(route.request().url()).pathname;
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
    if (path === "/api/games/10") {
      return route.fulfill({ json: whiteGame });
    }
    if (path.startsWith("/api/games")) {
      return route.fulfill({ json: { items: [whiteGame] } });
    }
    if (path.startsWith("/api/reviews/daily-session")) {
      return route.fulfill({
        json: { items: [blackDrillItem], completed_today: 0, active_due_count: 1, backlog_new_count: 0 },
      });
    }
    return route.fulfill({ json: { completed_today: 0 } });
  });
}

async function assertBoardCoordinates(page: Page, orientation: "white" | "black") {
  const wrap = page.locator(".cg-board-shell .cg-wrap");
  await expect(wrap).toHaveClass(new RegExp(`orientation-${orientation}`));

  const result = await wrap.evaluate((wrapEl) => {
    const boardEl = wrapEl.querySelector("cg-board");
    if (!boardEl) throw new Error("cg-board não encontrado");
    const boardRect = boardEl.getBoundingClientRect();

    const readCoords = (selector: string) =>
      Array.from(wrapEl.querySelectorAll<HTMLElement>(selector)).map((el) => {
        const rect = el.getBoundingClientRect();
        return {
          text: (el.textContent ?? "").trim(),
          color: getComputedStyle(el).color,
          inside:
            rect.left >= boardRect.left - 1 &&
            rect.right <= boardRect.right + 1 &&
            rect.top >= boardRect.top - 1 &&
            rect.bottom <= boardRect.bottom + 1,
        };
      });

    return {
      ranks: readCoords("coords.ranks coord"),
      files: readCoords("coords.files coord"),
    };
  });

  expect(result.ranks.map((c) => c.text)).toEqual(["1", "2", "3", "4", "5", "6", "7", "8"]);
  expect(result.files.map((c) => c.text)).toEqual(["a", "b", "c", "d", "e", "f", "g", "h"]);

  const oddColor = orientation === "white" ? SQ_LIGHT : SQ_DARK;
  const evenColor = orientation === "white" ? SQ_DARK : SQ_LIGHT;

  for (const group of [result.ranks, result.files]) {
    group.forEach((coord, idx) => {
      const expectedColor = idx % 2 === 0 ? oddColor : evenColor;
      expect(coord.inside, `Coordenada "${coord.text}" fora do cg-board (${orientation})`).toBe(true);
      expect(coord.color, `Cor incorreta para "${coord.text}" (${orientation})`).toBe(expectedColor);
    });
  }
}

test("Treino de pretas exibe números e letras com contraste correto dentro do tabuleiro", async ({ page }) => {
  await mockCommonApi(page);
  await page.goto("/");
  await page.getByRole("navigation").getByRole("button", { name: /Treino/ }).click();
  await expect(page.getByText("Pretas jogam")).toBeVisible();
  await assertBoardCoordinates(page, "black");
});

test("Análise de brancas exibe números e letras corretos e mantém contraste ao inverter o tabuleiro", async ({ page }) => {
  await mockCommonApi(page);
  await page.goto("/");
  await page.getByRole("navigation").getByRole("button", { name: /Partidas/ }).click();
  await page.getByRole("row").filter({ hasText: whiteGame.opponent! }).click();
  await expect(page.getByRole("button", { name: "Inverter tabuleiro" })).toBeVisible();
  await assertBoardCoordinates(page, "white");

  await page.getByRole("button", { name: "Inverter tabuleiro" }).click();
  await assertBoardCoordinates(page, "black");
});
