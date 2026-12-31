import { expect, test, type Page } from "@playwright/test";
import { Chess } from "chess.js";
import type { GameDetail, ReviewDrillItem } from "../src/api/types";

const board = new Chess();
board.move("e4");
const item: ReviewDrillItem = {
  id: 1, kind: "tactic", ref_id: "move:1", fen_before: board.fen(),
  user_color: "black", played_uci: "f7f6", played_san: "f6",
  best_uci: "e7e5", best_san: "e5", cp_loss: 200, eco: null,
  opening_name: null, opponent: "Origem do foco", played_at: "2026-12-01",
  context_text: "Contra Origem do foco", ease: 2.5, interval_days: 0, streak: 0,
  due_at: "2026-12-01", game_id: 1, ply: 2, move_number: 1, prev_fen: null,
  opponent_last_move_uci: null, win_pct_loss: 30, refutation_san: null,
  line_moves_uci: null, line_moves_san: null,
};

async function mockDashboard(page: Page) {
  await page.route((url) => url.pathname.startsWith("/api/"), async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/analytics/progress-cycles" || path === "/api/reviews/retention") {
      return route.fulfill({ json: [] });
    }
    if (path.endsWith("/weaknesses")) {
      await route.fulfill({ json: {
        games_analyzed: 1,
        overall_accuracy_pct: 80,
        ratings: { rapid: 1600 },
        opening: { by_eco: [], avg_exit_eval_cp: 0, avg_cp_loss: 20, early_mistake_rate_pct: 0 },
        middlegame: { acpl: 90, blunders_per_game: 1, missed_chances_per_game: 0 },
        endgame: { acpl: 20, conversion_rate: null, defense_rate: null },
        profile: { label: "Equilibrado", confidence: "low", reasons: [] },
        top_blunders: [{ ...item, phase: "middlegame" }],
      } });
    } else {
      await route.fulfill({ json: { completed_today: 0 } });
    }
  });
}

async function openDashboard(page: Page) {
  await mockDashboard(page);
  await page.goto("/");
  await expect(page.getByText(/capivaradas por partida no meio-jogo/)).toBeVisible();
}

function workout(items: ReviewDrillItem[] = [], completed = 0) {
  return { items, completed_today: completed, active_due_count: 0, backlog_new_count: 0 };
}

test("o salto do Diagnóstico mantém a categoria Tática", async ({ page }) => {
  const kinds: (string | null)[] = [];
  await openDashboard(page);
  await page.route("**/api/reviews/daily-session?**", async (route) => {
    const kind = new URL(route.request().url()).searchParams.get("kind");
    kinds.push(kind);
    if (!kind) await new Promise((resolve) => setTimeout(resolve, 250));
    await route.fulfill({ json: workout(kind ? [item] : []) });
  });
  await page.getByRole("button", { name: "Iniciar treino de hoje" }).click();
  await expect(page.getByRole("button", { name: "Tática", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText("vs Origem do foco")).toBeVisible();
  expect(kinds).toEqual(["tactic"]);
});

test("o lance explícito continua no tabuleiro depois de atingir a meta", async ({ page }) => {
  const game: GameDetail = {
    id: 1, source: "chesscom", external_id: "test", white: "Origem do foco", black: "Aluno",
    user_color: "black", time_class: "rapid", result: "1-0", eco: null, opening_name: null,
    played_at: "2026-12-01", analyzed_at: null, analysis_status: "done",
    user_outcome: "loss", opponent: "Origem do foco", user_elo: null, opponent_elo: null,
    accuracy_pct: null, blunders_count: 1, termination: null, pgn_raw: "1.e4 f6",
    key_moments: [2],
    moves: [{
      id: 1, ply: 2, fen_before: item.fen_before, played_uci: "f7f6", san: "f6",
      best_uci: "e7e5", best_san: "e5", eval_before_cp: 0, eval_after_cp: 200,
      phase: "opening", cp_loss: 200, is_user_move: true, move_number: 1,
      judgment: "blunder", refutation_san: null, win_pct_user: 20, win_pct_loss: 30,
      clock_left_sec: null, time_spent_sec: null,
    }],
  };
  await mockDashboard(page);
  await page.route("**/api/games?**", (route) => route.fulfill({ json: { items: [game] } }));
  await page.route("**/api/games/1", (route) => route.fulfill({ json: game }));
  await page.goto("/");
  await page.getByRole("navigation").getByRole("button", { name: /Partidas/ }).click();
  await page.getByRole("row").filter({ hasText: game.opponent! }).click();
  await page.route("**/api/reviews/focus", async (route) => {
    expect(route.request().postDataJSON()).toMatchObject({ game_id: 1, ply: 2 });
    await route.fulfill({ json: item });
  });
  let requests = 0;
  await page.route("**/api/reviews/daily-session?**", async (route) => {
    requests++;
    if (requests === 1) await new Promise((resolve) => setTimeout(resolve, 250));
    await route.fulfill({ json: workout([], 15) });
  });
  await page.getByRole("button", { name: "Treinar →", exact: true }).click();
  await expect(page.getByText("Pretas jogam")).toBeVisible();
  await expect(page.getByText("vs Origem do foco")).toBeVisible();
  await expect.poll(() => page.locator("cg-board piece.black.pawn").evaluateAll((pieces) =>
    pieces.some((piece) => (piece as HTMLElement & { cgKey?: string }).cgKey === "f7"),
  )).toBe(true);
  expect(requests).toBe(1);
});

test("a falha de foco permite repetir o pedido pelo mesmo lance", async ({ page }) => {
  await openDashboard(page);
  const targets: unknown[] = [];
  await page.route("**/api/reviews/focus", async (route) => {
    targets.push(route.request().postDataJSON());
    if (targets.length === 1) await route.fulfill({ status: 503, json: { detail: "Indisponível" } });
    else await route.fulfill({ json: item });
  });
  await page.route("**/api/reviews/daily-session?**", (route) => route.fulfill({ json: workout() }));
  await page.getByRole("button", { name: "Treinar", exact: true }).click();
  await page.getByRole("button", { name: "Tentar novamente" }).click();
  await expect(page.getByText("Pretas jogam")).toBeVisible();
  expect(targets).toEqual([{ game_id: 1, ply: 2 }, { game_id: 1, ply: 2 }]);
});

test("uma resposta tardia de Rapid não substitui o treino de Blitz", async ({ page }) => {
  await openDashboard(page);
  let releaseRapid!: () => void;
  const pendingRapid = new Promise<void>((resolve) => { releaseRapid = resolve; });
  let markRapidStarted!: () => void;
  const rapidStarted = new Promise<void>((resolve) => { markRapidStarted = resolve; });
  await page.route("**/api/reviews/daily-session?**", async (route) => {
    const rhythm = new URL(route.request().url()).searchParams.get("time_class");
    if (rhythm === "rapid") {
      markRapidStarted();
      await pendingRapid;
    }
    await route.fulfill({ json: workout([{ ...item, opponent: rhythm === "blitz" ? "Rival Blitz" : "Rival Rapid" }]) });
  });
  await page.getByRole("button", { name: "Iniciar treino de hoje" }).click();
  await rapidStarted;
  await page.getByRole("group", { name: "Ritmo de estudo" }).getByRole("button", { name: "Blitz", exact: true }).click();
  await expect(page.getByText("vs Rival Blitz")).toBeVisible();
  releaseRapid();
  await expect(page.getByText("vs Rival Rapid")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Tática", exact: true })).toHaveAttribute("aria-pressed", "true");
});

test("a falha nas sugestões preserva as métricas e a entrada no treino", async ({ page }) => {
  await mockDashboard(page);
  let failRecommendations!: () => void;
  const pendingRecommendations = new Promise<void>((resolve) => { failRecommendations = resolve; });
  await page.route("**/api/openings/recommendations?**", async (route) => {
    await pendingRecommendations;
    await route.fulfill({ status: 503, json: { detail: "Indisponível" } });
  });

  await page.goto("/");
  await expect(page.getByText(/capivaradas por partida no meio-jogo/)).toBeVisible();
  const start = page.getByRole("button", { name: "Iniciar treino de hoje" });
  await expect(start).toBeEnabled();
  failRecommendations();
  await expect(page.getByText("Sugestões de abertura indisponíveis.")).toBeVisible();
  await expect(start).toBeEnabled();
  await expect(page.getByText(/capivaradas por partida no meio-jogo/)).toBeVisible();
});

test("Aberturas atualiza o recorte e mantém o capítulo antes de abrir suas revisões", async ({ page }) => {
  await mockDashboard(page);
  const chapter = {
    id: 4, order_index: 0, title: "Linha principal", short_title: "Principal",
    line_san: "1.e4", status: "unlocked", total_user_moves: 1, pass_threshold: 1,
    attempts_count: 0,
  };
  const opening = {
    id: 9, name: "Curso de teste", side: "white", line_san: "1.e4",
    mini_board_fen: item.fen_before, score_pct: null, games_count: 1,
    progress_pct: 0, progress_label: "0/1", completed_sections: 0, total_sections: 1,
    trail: [chapter], my_errors: [], golpes: [],
  };
  await page.route("**/api/openings/hub?**", (route) => route.fulfill({ json: {
    repertoire_openings: [opening], focus_opening: null,
  } }));
  await page.route("**/api/openings/9/sections/4?**", (route) => route.fulfill({ json: {
    section_id: chapter.id, steps: [],
  } }));
  let releaseBlitz!: () => void;
  const pendingBlitz = new Promise<void>((resolve) => { releaseBlitz = resolve; });
  await page.route("**/api/openings/9?**", async (route) => {
    const blitz = new URL(route.request().url()).searchParams.get("time_classes") === "blitz";
    if (blitz) await pendingBlitz;
    await route.fulfill({ json: { ...opening, rating_band: blitz ? "1800,2000" : "1400,1600" } });
  });
  await page.route("**/api/reviews/daily-session?**", async (route) => {
    const query = new URL(route.request().url()).searchParams;
    expect(query.get("kind")).toBe("opening_line");
    expect(query.get("time_class")).toBe("rapid");
    await route.fulfill({ json: workout() });
  });
  await page.goto("/");
  await page.getByRole("navigation").getByRole("button", { name: /Aberturas/ }).click();
  await page.getByRole("button", { name: /Abrir o curso de Curso de teste/ }).click();
  await expect(page.getByText(/Faixa Lichess 1400–1600/)).toBeVisible();

  const rhythm = page.getByRole("group", { name: "Ritmo de estudo" });
  await rhythm.getByRole("button", { name: "Blitz", exact: true }).click();
  await expect(page.getByText(/Faixa Lichess 1400–1600/)).toHaveCount(0);
  await rhythm.getByRole("button", { name: "Rapid", exact: true }).click();
  await expect(page.getByText(/Faixa Lichess 1400–1600/)).toBeVisible();
  releaseBlitz();
  await expect(page.getByRole("button", { name: /Capítulo 1: Linha principal/ })).toHaveAttribute("aria-current", "true");
  await expect(page.getByText(/Faixa Lichess 1800–2000/)).toHaveCount(0);

  await page.getByRole("button", { name: /Ver revisões no Treino/ }).click();
  await expect(page.getByRole("button", { name: "Abertura", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText(/Nenhum exercício pendente neste filtro/)).toBeVisible();
});
