import { expect, test, type Page } from "@playwright/test";
import { Chess } from "chess.js";
import type {
  DrillAttemptRequest, DrillPresentation, DrillPresentationState, ReviewDrillItem,
} from "../src/api/types";

const board = new Chess();
board.move("e4");
const item: ReviewDrillItem = {
  id: 1, kind: "tactic", ref_id: "move:1", fen_before: board.fen(), user_color: "black",
  played_uci: "d7d6", played_san: "d6", best_uci: "e7e5", best_san: "e5",
  cp_loss: 200, eco: null, opening_name: null, opponent: "Rival de teste",
  played_at: "2026-12-30", context_text: "Contra Rival de teste",
  ease: 2.5, interval_days: 1, streak: 0, due_at: "2026-12-30",
  game_id: 1, ply: 2, move_number: 1, prev_fen: null, opponent_last_move_uci: "e2e4",
  win_pct_loss: 30, refutation_san: null, line_moves_uci: null, line_moves_san: null,
};

async function openDrill(page: Page) {
  let presentation: DrillPresentation | undefined;
  let completed = false;
  let failAttempt = false;
  let failCompletion = false;
  let holdCompletion: Promise<void> | undefined;
  const saved: DrillAttemptRequest[] = [];
  let requestedCompletions = 0;
  const state: DrillPresentationState = {
    next_sequence: 1, line_step: 0, hint_shown: false, used_hint: false,
    had_error: false, revealed: false, solved: false, alternative: false,
    first_outcome: null, last_outcome: null, feedback: "",
  };

  await page.route((url) => url.pathname.startsWith("/api/"), async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/analytics/progress-cycles" || path === "/api/reviews/retention") {
      return route.fulfill({ json: [] });
    }
    if (path.endsWith("/daily-session")) {
      await route.fulfill({ json: {
        items: completed ? [] : [item], active_due_count: 0, backlog_new_count: 1,
        completed_today: Number(completed), presentation: completed ? null : presentation,
      } });
    } else if (path.endsWith("/presentations")) {
      const { id } = route.request().postDataJSON();
      presentation = { id, item, state };
      await route.fulfill({ json: presentation });
    } else if (path.endsWith("/attempts")) {
      const action = route.request().postDataJSON() as DrillAttemptRequest;
      if (failAttempt) {
        failAttempt = false;
        await route.fulfill({ status: 503, json: { detail: "Erro de comunicação" } });
        return;
      }
      expect(action.sequence).toBe(state.next_sequence);
      saved.push(action);
      state.next_sequence++;
      if (action.action === "hint") {
        state.hint_shown = state.used_hint = true;
        state.last_outcome = "hint";
      } else if (action.action === "reveal") {
        state.revealed = true;
        state.last_outcome = "reveal";
      } else {
        state.last_outcome = action.played_uci === "e7e5" ? "correct"
          : action.played_uci === "e7e6" ? "unavailable" : "incorrect";
        state.first_outcome ??= state.last_outcome;
        state.solved = state.last_outcome === "correct";
        state.had_error ||= state.last_outcome === "incorrect";
        state.feedback = state.solved ? "Exato!" : "Escolha outro lance.";
      }
      await route.fulfill({ json: state });
    } else if (path.endsWith("/completion")) {
      requestedCompletions++;
      if (holdCompletion) await holdCompletion;
      if (failCompletion) {
        failCompletion = false;
        await route.fulfill({ status: 503, json: { detail: "Erro de comunicação" } });
        return;
      }
      completed = true;
      const { quality } = route.request().postDataJSON();
      expect(quality).toBe(state.had_error || state.revealed ? 1 : 4);
      await route.fulfill({ json: {
        id: 1, classification: state.revealed ? "revealed" : state.had_error ? "corrected" : "assisted",
        quality, ease: 2.3, interval_days: 1, streak: 0, due_date: "2027-01-01",
        due_at: "2027-01-01T03:00:00Z", completed_today: 1,
      } });
    } else if (path.endsWith("/weaknesses")) {
      await route.fulfill({ status: 503, json: { detail: "Diagnóstico indisponível no teste" } });
    } else {
      await route.fulfill({ json: { completed_today: Number(completed) } });
    }
  });

  await page.goto("/");
  await page.getByRole("navigation").getByRole("button", { name: /Treino/ }).click();
  await expect(page.getByText("vs Rival de teste")).toBeVisible();
  await expect(page.getByRole("button", { name: "Dica (D)" })).toBeEnabled();
  return {
    saved,
    failNextAttempt: () => { failAttempt = true; },
    gateFailedCompletion: () => {
      failCompletion = true;
      let release = () => {};
      holdCompletion = new Promise<void>((resolve) => { release = resolve; });
      return release;
    },
    completionRequests: () => requestedCompletions,
  };
}

async function moveBlack(page: Page, from: string, to: string) {
  const board = page.locator("cg-board");
  await board.scrollIntoViewIfNeeded();
  const bounds = (await board.boundingBox())!;
  const center = (square: string) => ({
    x: bounds.x + (7 - (square.charCodeAt(0) - 97) + 0.5) * bounds.width / 8,
    y: bounds.y + (Number(square[1]) - 0.5) * bounds.height / 8,
  });
  const origin = center(from);
  const dest = center(to);
  await page.mouse.move(origin.x, origin.y);
  await page.mouse.down();
  await page.mouse.move(dest.x, dest.y, { steps: 8 });
  await page.mouse.up();
}

test("erro, recarga, correção e reenvio da conclusão", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const flow = await openDrill(page);
  await moveBlack(page, "d7", "d6");
  await expect(page.getByText("Não é esse.", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText("Não é esse.", { exact: true })).toBeVisible();
  await moveBlack(page, "e7", "e5");
  await expect(page.getByText("Resposta corrigida")).toBeVisible();
  await expect(page.getByRole("button", { name: /Fácil/ })).toHaveCount(0);
  const release = flow.gateFailedCompletion();
  await page.getByRole("button", { name: "Continuar", exact: true }).click();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Gravando revisão…" })).toBeDisabled();
  await expect(page.getByText(/Revisão salva/)).toHaveCount(0);
  release();
  await expect(page.getByRole("alert")).toContainText("confirmar o agendamento");
  await page.getByRole("button", { name: "Tentar gravar novamente" }).click();
  await expect(page.getByRole("status")).toContainText("01/01/2027");
  expect(flow.completionRequests()).toBe(2);
  expect(flow.saved.map((event) => event.played_uci)).toEqual(["d7d6", "e7e5"]);
});

test("a dica é gravada antes do acerto e volta com a recarga", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const { saved } = await openDrill(page);
  await page.getByRole("button", { name: "Dica (D)" }).click();
  await expect(page.getByText("Dica de peça", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText("Dica de peça", { exact: true })).toBeVisible();
  await moveBlack(page, "e7", "e5");
  await expect(page.getByText("Acerto com dica")).toBeVisible();
  expect(saved.map((event) => event.action)).toEqual(["hint", "move"]);
});

test("revelação persistida sem agendar e tentativa de gravar após falha HTTP", async ({ page }) => {
  const flow = await openDrill(page);
  flow.failNextAttempt();
  await page.getByRole("button", { name: "Mostrar resposta" }).click();
  await expect(page.getByRole("alert")).toContainText("confirmar esta ação");
  await expect(page.getByText("Resposta revelada")).toHaveCount(0);
  await page.getByRole("button", { name: "Tentar gravar novamente" }).click();
  await expect(page.getByText("Resposta revelada")).toBeVisible();
  await page.reload();
  await expect(page.getByText("Resposta revelada")).toBeVisible();
  await expect(page.getByText(/Revisão salva/)).toHaveCount(0);
  expect(flow.saved.map((event) => event.action)).toEqual(["reveal"]);
});

test("validação indisponível não aparece como erro de xadrez", async ({ page }) => {
  const flow = await openDrill(page);
  await moveBlack(page, "e7", "e6");
  await expect(page.getByText("Validação indisponível", { exact: true })).toBeVisible();
  await expect(page.getByText("Não é esse.", { exact: true })).toHaveCount(0);
  await moveBlack(page, "e7", "e5");
  await expect(page.getByText("Acerto após validação indisponível")).toBeVisible();
  expect(flow.saved.map((event) => event.played_uci)).toEqual(["e7e6", "e7e5"]);
});
