from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

import chess

PAWN_STRUCTURES_CATALOG_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "pawn_structures_catalog.json"
)

ArrowKind = Literal["best", "plan", "opp", "err"]
SquareKind = Literal["strong", "weak", "target"]


@dataclass(frozen=True)
class SemanticArrow:
    orig: str
    dest: str
    kind: ArrowKind
    label: str


@dataclass(frozen=True)
class KeySquare:
    square: str
    kind: SquareKind
    label: str


@dataclass(frozen=True)
class ModelGameStep:
    step_index: int
    move_number: int
    san: str
    uci: str
    from_sq: str
    to_sq: str
    fen_before: str
    fen_after: str
    checkpoint_note: str | None = None


@dataclass(frozen=True)
class MiniModelGame:
    title: str
    start_fen: str
    steps: list[ModelGameStep]


@dataclass(frozen=True)
class OpeningStrategicDossier:
    structure_slug: str
    structure_name: str
    opening_focus_note: str
    tabiya_fen: str
    pawn_skeleton_summary: str
    semantic_arrows: list[SemanticArrow]
    piece_arrows: list[SemanticArrow]
    key_squares: list[KeySquare]
    piece_placement_map: list[str]
    good_trades: list[str]
    bad_trades: list[str]
    middlegame_plans: list[str]
    endgame_outlook: str
    typical_traps: list[str]
    mini_model_game: MiniModelGame


# Mapeamento completo de (side, slug) → arquétipo estrutural canônico
OPENING_TO_STRUCTURE: dict[tuple[str, str], str] = {
    # ── Pretas ──
    ("black", "siciliana"): "sicilian_open_d6_e5",
    ("black", "caro-kann"): "caro_kann_structure",
    ("black", "francesa"): "french_chain_d4_e5",
    ("black", "escandinava"): "scandinavian_structure",
    ("black", "pirc"): "kings_indian_flank_fianchetto",
    ("black", "india-do-rei"): "kings_indian_flank_fianchetto",
    ("black", "benoni"): "kings_indian_flank_fianchetto",
    ("black", "contra-flanco"): "kings_indian_flank_fianchetto",
    ("black", "eslava"): "slav_london_triangle",
    ("black", "contra-londres"): "slav_london_triangle",
    ("black", "contra-peao-dama"): "slav_london_triangle",
    ("black", "gambito-da-dama-recusado"): "queens_gambit_carlsbad",
    ("black", "petroff"): "open_game_e4_e5_central",
    ("black", "philidor"): "open_game_e4_e5_central",
    ("black", "aberta-e5"): "italian_pianissimo_c3_d3",
    ("black", "outras-pretas"): "open_game_e4_e5_central",
    # ── Brancas ──
    ("white", "italiana"): "italian_pianissimo_c3_d3",
    ("white", "ruy-lopez"): "italian_pianissimo_c3_d3",
    ("white", "escocesa"): "open_game_e4_e5_central",
    ("white", "viena"): "open_game_e4_e5_central",
    ("white", "gambito-do-rei"): "open_game_e4_e5_central",
    ("white", "contra-siciliana"): "sicilian_open_d6_e5",
    ("white", "contra-siciliana-alapin"): "isolated_queen_pawn_alapin",
    ("white", "contra-caro-kann"): "caro_kann_structure",
    ("white", "contra-francesa"): "french_chain_d4_e5",
    ("white", "contra-escandinava"): "scandinavian_structure",
    ("white", "contra-irregulares-e4"): "kings_indian_flank_fianchetto",
    ("white", "sistema-londres"): "slav_london_triangle",
    ("white", "gambito-da-dama"): "queens_gambit_carlsbad",
    ("white", "peao-dama"): "slav_london_triangle",
    ("white", "inglesa"): "kings_indian_flank_fianchetto",
    ("white", "reti"): "kings_indian_flank_fianchetto",
    ("white", "outras-brancas"): "open_game_e4_e5_central",
}

OPENING_FOCUS_NOTES: dict[tuple[str, str], str] = {
    ("black", "siciliana"): (
        "Na Siciliana de pretas, seu plano principal nasce da troca c5×d4: mais espaço central "
        "e coluna c semiaberta em troca de vigiar d5. Contra desvios como Bowdler (2.Bc4) ou "
        "Grand Prix (2.f4), o segredo é romper cedo no centro com ...e6/...d5."
    ),
    ("white", "italiana"): (
        "Na Italiana Pianissimo, a vantagem não vem de golpes rápidos: ela nasce da harmonia "
        "(4.c3 antes de d3, Bb3, O-O, Re1) preparando ou o passeio Nbd2–f1–g3 mirando f5 ou "
        "a ruptura central d3–d4."
    ),
    ("white", "contra-francesa"): (
        "Contra a Francesa do Avanço, sua força é o espaço de d4–e5 e o bispo preso de c8. "
        "Sua tarefa nº 1 antes de atacar na ala do rei é neutralizar ...c5 e ...Qb6 protegendo d4 e b2 "
        "(ex.: 6.a3 ou 6.Be2)."
    ),
    ("black", "caro-kann"): (
        "O superpoder da Caro-Kann é tirar o bispo de c8 para f5 antes de jogar ...e6, evitando o "
        "bispo mau da Francesa. Depois consolide com ...c5 e ...Nc6 mirando d4 e finais saudáveis."
    ),
    ("white", "contra-caro-kann"): (
        "Contra a Caro-Kann do Avanço, mantenha a vantagem de espaço com desenvolvimento sólido "
        "(Be2, O-O, Be3/c3) e explore o tempo extra antes da ruptura preta ...c5."
    ),
    ("white", "contra-escandinava"): (
        "Contra a Escandinava, seu maior trunfo é o tempo: desenvolva atacando a dama (Nc3, Bd2, "
        "Bc4) e mantenha peças ativas no tabuleiro antes que as pretas completem ...c6/...e6/...O-O."
    ),
    ("black", "contra-londres"): (
        "Contra o Sistema Londres, não fique passivo: o bispo saiu de c1 cedo e deixou b2 sem "
        "defesa. Pressione rapidamente com ...c5, ...Nc6 e ...Qb6 (ou conteste f4 com ...Bd6)."
    ),
    ("white", "sistema-londres"): (
        "O Sistema Londres troca memorização por estrutura rochosa: pirâmide d4–e3–c3, bispo em "
        "f4–g3 e salto temático Ne5. Fique atento apenas à pressão rival com ...c5 e ...Qb6 em b2."
    ),
    ("white", "escocesa"): (
        "A Escocesa abre o centro já no lance 3 buscando espaço rápido com e5 e peças ativas. "
        "Evite mover a mesma peça sem motivo e garanta segurança do rei antes de entrar em tática."
    ),
    ("white", "inglesa"): (
        "A Inglesa é uma Siciliana com um tempo a mais: use o bispo em g2 e o controle de d5 para "
        "ditar a hora de romper com d4 ou expandir na ala da dama com b4."
    ),
    ("white", "ruy-lopez"): (
        "Na Ruy Lopez, a pressão duradoura sobre e5 pede paciência estratégica: manobras clássicas "
        "(c3, Re1, Nbd2–f1–g3) e atenção constante à ruptura central d4."
    ),
    ("white", "gambito-da-dama"): (
        "No Gambito da Dama, desafiar d5 com c4 busca domínio central imediato e planos limpos de "
        "longo prazo — seja pelo ataque de minoria b4–b5 na Carlsbad ou pela pressão na coluna c."
    ),
}


@lru_cache(maxsize=1)
def _load_raw_structures() -> dict[str, dict]:
    raw_list = json.loads(PAWN_STRUCTURES_CATALOG_PATH.read_text(encoding="utf-8"))
    return {str(entry["slug"]): entry for entry in raw_list}


def _fallback_structure_slug(side: str, eco: str | None) -> str:
    clean_eco = (eco or "").strip().upper()
    if clean_eco.startswith("B1"):
        return "caro_kann_structure"
    if clean_eco.startswith("B01"):
        return "scandinavian_structure"
    if clean_eco.startswith("B22"):
        return "isolated_queen_pawn_alapin"
    if clean_eco.startswith("B"):
        return "sicilian_open_d6_e5"
    if clean_eco.startswith(("C0", "C1")):
        return "french_chain_d4_e5"
    if clean_eco.startswith(("C5", "C6", "C7")):
        return "italian_pianissimo_c3_d3"
    if clean_eco.startswith("D0"):
        return "slav_london_triangle"
    if clean_eco.startswith(("D1", "D2", "D3")):
        return "queens_gambit_carlsbad"
    if clean_eco.startswith(("E", "A")):
        return "kings_indian_flank_fianchetto"
    return "open_game_e4_e5_central"


def resolve_structure_slug(side: str, slug: str, eco: str | None = None) -> str:
    norm_side = "black" if side == "black" else "white"
    norm_slug = slug.strip().lower()
    mapped = OPENING_TO_STRUCTURE.get((norm_side, norm_slug))
    if mapped:
        return mapped
    return _fallback_structure_slug(norm_side, eco)


def _build_mini_model_game(raw_game: dict) -> MiniModelGame:
    title = str(raw_game["title"])
    start_fen = str(raw_game.get("start_fen") or chess.STARTING_FEN)
    moves_uci = [t.strip().lower() for t in str(raw_game["moves_uci"]).split() if t.strip()]
    checkpoints: dict[str, str] = {
        str(k): str(v) for k, v in (raw_game.get("checkpoints") or {}).items()
    }

    board = chess.Board(start_fen)
    steps: list[ModelGameStep] = []
    for idx, uci in enumerate(moves_uci):
        try:
            mv = chess.Move.from_uci(uci)
        except ValueError:
            break
        if mv not in board.legal_moves:
            break
        fen_before = board.fen()
        move_number = board.fullmove_number
        san = board.san(mv)
        from_sq = chess.square_name(mv.from_square)
        to_sq = chess.square_name(mv.to_square)
        board.push(mv)
        fen_after = board.fen()
        steps.append(
            ModelGameStep(
                step_index=idx,
                move_number=move_number,
                san=san,
                uci=uci,
                from_sq=from_sq,
                to_sq=to_sq,
                fen_before=fen_before,
                fen_after=fen_after,
                checkpoint_note=checkpoints.get(str(idx)),
            )
        )

    return MiniModelGame(title=title, start_fen=start_fen, steps=steps)


def get_opening_strategic_dossier(
    side: str,
    slug: str,
    *,
    opening_name: str | None = None,
    eco: str | None = None,
) -> OpeningStrategicDossier:
    """Retorna o dossiê estratégico (esqueleto, setas, trocas, planos e partida-modelo)."""
    norm_side: Literal["white", "black"] = "black" if side == "black" else "white"
    norm_slug = slug.strip().lower()
    structures = _load_raw_structures()
    structure_slug = resolve_structure_slug(norm_side, norm_slug, eco=eco)
    raw = structures[structure_slug]

    display_name = opening_name or norm_slug.replace("-", " ").title()
    focus_note = OPENING_FOCUS_NOTES.get(
        (norm_side, norm_slug),
        f"Em {display_name}, seu jogo deságua na estrutura \"{raw['name']}\". "
        "Entenda primeiro os planos e trocas abaixo — assim você sabe o que fazer mesmo quando "
        "o oponente sai da linha teórica cedo.",
    )

    good_key = "good_trades_white" if norm_side == "white" else "good_trades_black"
    bad_key = "bad_trades_white" if norm_side == "white" else "bad_trades_black"
    plan_key = "middlegame_plans_white" if norm_side == "white" else "middlegame_plans_black"

    return OpeningStrategicDossier(
        structure_slug=structure_slug,
        structure_name=str(raw["name"]),
        opening_focus_note=focus_note,
        tabiya_fen=str(raw["tabiya_fen"]),
        pawn_skeleton_summary=str(raw["pawn_skeleton_summary"]),
        semantic_arrows=[
            SemanticArrow(
                orig=str(a["orig"]),
                dest=str(a["dest"]),
                kind=a["kind"],
                label=str(a["label"]),
            )
            for a in raw["semantic_arrows"]
        ],
        piece_arrows=[
            SemanticArrow(
                orig=str(a["orig"]),
                dest=str(a["dest"]),
                kind=a["kind"],
                label=str(a["label"]),
            )
            for a in raw["piece_arrows"]
        ],
        key_squares=[
            KeySquare(
                square=str(ks["square"]),
                kind=ks["kind"],
                label=str(ks["label"]),
            )
            for ks in raw["key_squares"]
        ],
        piece_placement_map=[str(x) for x in raw["piece_placement_map"]],
        good_trades=[str(x) for x in raw[good_key]],
        bad_trades=[str(x) for x in raw[bad_key]],
        middlegame_plans=[str(x) for x in raw[plan_key]],
        endgame_outlook=str(raw["endgame_outlook"]),
        typical_traps=[str(x) for x in raw["typical_traps"]],
        mini_model_game=_build_mini_model_game(raw["mini_model_game"]),
    )
