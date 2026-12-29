from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import chess

from app.db.database import get_db
from app.services.pgn_parser import extract_pgn_clocks_and_meta, extract_user_outcome

Side = Literal["white", "black"]


@dataclass(frozen=True)
class PlayerOpeningSystem:
    slug: str
    name: str
    side: Side
    canonical_eco: str
    style: str
    complexity: int
    default_line_uci: str


@dataclass(frozen=True)
class PlayerSystemStat:
    system: PlayerOpeningSystem
    games_count: int
    wins: int
    draws: int
    losses: int
    score_pct: float
    shrunk_score_pct: float
    expected_score_pct: float | None
    elo_score_delta: float | None
    score_ci_low: float
    score_ci_high: float
    early_mistakes: int
    early_mistakes_per_game: float
    avg_exit_eval_cp: float | None
    focus_priority_score: float
    sample_moves_san: str | None
    representative_fen: str


# Catálogo canônico de sistemas agrupados pelo que O JOGADOR escolhe jogar.
SYSTEM_REGISTRY: dict[tuple[Side, str], PlayerOpeningSystem] = {
    # ── Brancas ──
    ("white", "italiana"): PlayerOpeningSystem(
        slug="italiana",
        name="Italiana",
        side="white",
        canonical_eco="C50",
        style="Sólido",
        complexity=2,
        default_line_uci="e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 c2c3 g8f6 d2d3",
    ),
    ("white", "ruy-lopez"): PlayerOpeningSystem(
        slug="ruy-lopez",
        name="Ruy Lopez",
        side="white",
        canonical_eco="C78",
        style="Posicional",
        complexity=4,
        default_line_uci="e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1 f8e7 f1e1 b7b5 a4b3 d7d6",
    ),
    ("white", "escocesa"): PlayerOpeningSystem(
        slug="escocesa",
        name="Escocesa",
        side="white",
        canonical_eco="C45",
        style="Agressivo",
        complexity=3,
        default_line_uci="e2e4 e7e5 g1f3 b8c6 d2d4 e5d4 f3d4",
    ),
    ("white", "viena"): PlayerOpeningSystem(
        slug="viena",
        name="Vienna",
        side="white",
        canonical_eco="C29",
        style="Agressivo",
        complexity=3,
        default_line_uci="e2e4 e7e5 b1c3 g8f6 f2f4 d7d5 f4e5 f6e4 g1f3 f8e7",
    ),
    ("white", "gambito-do-rei"): PlayerOpeningSystem(
        slug="gambito-do-rei",
        name="Gambito do Rei",
        side="white",
        canonical_eco="C33",
        style="Gambito",
        complexity=4,
        default_line_uci="e2e4 e7e5 f2f4 e5f4 g1f3 g7g5 h2h4 g5g4 f3e5 g8f6",
    ),
    ("white", "contra-siciliana-alapin"): PlayerOpeningSystem(
        slug="contra-siciliana-alapin",
        name="Anti-Siciliana · Alapin",
        side="white",
        canonical_eco="B22",
        style="Sólido",
        complexity=2,
        default_line_uci="e2e4 c7c5 c2c3 g8f6 e4e5 f6d5 d2d4 c5d4 c3d4",
    ),
    ("white", "contra-siciliana"): PlayerOpeningSystem(
        slug="contra-siciliana",
        name="Contra Siciliana",
        side="white",
        canonical_eco="B20",
        style="Agressivo",
        complexity=3,
        default_line_uci="e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3",
    ),
    ("white", "contra-caro-kann"): PlayerOpeningSystem(
        slug="contra-caro-kann",
        name="Contra Caro-Kann",
        side="white",
        canonical_eco="B12",
        style="Posicional",
        complexity=3,
        default_line_uci="e2e4 c7c6 d2d4 d7d5 e4e5 c8f5",
    ),
    ("white", "contra-francesa"): PlayerOpeningSystem(
        slug="contra-francesa",
        name="Contra Francesa",
        side="white",
        canonical_eco="C02",
        style="Posicional",
        complexity=3,
        default_line_uci="e2e4 e7e6 d2d4 d7d5 e4e5 c7c5 c2c3 b8c6 g1f3",
    ),
    ("white", "contra-escandinava"): PlayerOpeningSystem(
        slug="contra-escandinava",
        name="Contra Escandinava",
        side="white",
        canonical_eco="B01",
        style="Posicional",
        complexity=2,
        default_line_uci="e2e4 d7d5 e4d5 d8d5 b1c3 d5a5 d2d4 g8f6",
    ),
    ("white", "contra-irregulares-e4"): PlayerOpeningSystem(
        slug="contra-irregulares-e4",
        name="1.e4 vs Irregulares",
        side="white",
        canonical_eco="B00",
        style="Posicional",
        complexity=2,
        default_line_uci="e2e4 g7g6 d2d4 f8g7 b1c3 d7d6",
    ),
    ("white", "sistema-londres"): PlayerOpeningSystem(
        slug="sistema-londres",
        name="Sistema Londres",
        side="white",
        canonical_eco="D02",
        style="Sólido",
        complexity=1,
        default_line_uci="d2d4 d7d5 c1f4 g8f6 e2e3 c7c5 c2c3",
    ),
    ("white", "gambito-da-dama"): PlayerOpeningSystem(
        slug="gambito-da-dama",
        name="Gambito da Dama",
        side="white",
        canonical_eco="D37",
        style="Posicional",
        complexity=3,
        default_line_uci="d2d4 d7d5 c2c4 e7e6 b1c3 g8f6 c1g5 f8e7 e2e3 e8g8 g1f3",
    ),
    ("white", "peao-dama"): PlayerOpeningSystem(
        slug="peao-dama",
        name="Peão da Dama",
        side="white",
        canonical_eco="D00",
        style="Posicional",
        complexity=2,
        default_line_uci="d2d4 d7d5 g1f3 g8f6 e2e3",
    ),
    ("white", "inglesa"): PlayerOpeningSystem(
        slug="inglesa",
        name="Inglesa",
        side="white",
        canonical_eco="A20",
        style="Posicional",
        complexity=3,
        default_line_uci="c2c4 e7e5 b1c3 g8f6 g2g3 d7d5 c4d5 f6d5 f1g2",
    ),
    ("white", "reti"): PlayerOpeningSystem(
        slug="reti",
        name="Réti",
        side="white",
        canonical_eco="A04",
        style="Posicional",
        complexity=3,
        default_line_uci="g1f3 d7d5 g2g3 g8f6 f1g2",
    ),
    ("white", "outras-brancas"): PlayerOpeningSystem(
        slug="outras-brancas",
        name="Outras de Brancas",
        side="white",
        canonical_eco="A00",
        style="Posicional",
        complexity=2,
        default_line_uci="e2e4",
    ),
    # ── Pretas ──
    ("black", "siciliana"): PlayerOpeningSystem(
        slug="siciliana",
        name="Siciliana",
        side="black",
        canonical_eco="B90",
        style="Agressivo",
        complexity=4,
        default_line_uci="e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 a7a6",
    ),
    ("black", "caro-kann"): PlayerOpeningSystem(
        slug="caro-kann",
        name="Caro-Kann",
        side="black",
        canonical_eco="B12",
        style="Sólido",
        complexity=2,
        default_line_uci="e2e4 c7c6 d2d4 d7d5 b1c3 d5e4 c3e4 c8f5",
    ),
    ("black", "francesa"): PlayerOpeningSystem(
        slug="francesa",
        name="Francesa",
        side="black",
        canonical_eco="C02",
        style="Sólido",
        complexity=3,
        default_line_uci="e2e4 e7e6 d2d4 d7d5 e4e5 c7c5 c2c3 b8c6 g1f3 d8b6",
    ),
    ("black", "escandinava"): PlayerOpeningSystem(
        slug="escandinava",
        name="Escandinava",
        side="black",
        canonical_eco="B01",
        style="Agressivo",
        complexity=2,
        default_line_uci="e2e4 d7d5 e4d5 d8d5 b1c3 d5a5 d2d4 g8f6 g1f3 c7c6",
    ),
    ("black", "pirc"): PlayerOpeningSystem(
        slug="pirc",
        name="Pirc / Moderna",
        side="black",
        canonical_eco="B07",
        style="Agressivo",
        complexity=4,
        default_line_uci="e2e4 d7d6 d2d4 g8f6 b1c3 g7g6 f2f4 f8g7 g1f3 e8g8",
    ),
    ("black", "petroff"): PlayerOpeningSystem(
        slug="petroff",
        name="Petroff",
        side="black",
        canonical_eco="C42",
        style="Sólido",
        complexity=2,
        default_line_uci="e2e4 e7e5 g1f3 g8f6 f3e5 d7d6 e5f3 f6e4 d2d4 d6d5",
    ),
    ("black", "philidor"): PlayerOpeningSystem(
        slug="philidor",
        name="Philidor",
        side="black",
        canonical_eco="C41",
        style="Sólido",
        complexity=2,
        default_line_uci="e2e4 e7e5 g1f3 d7d6 d2d4 b8d7",
    ),
    ("black", "aberta-e5"): PlayerOpeningSystem(
        slug="aberta-e5",
        name="1...e5 (Abertas)",
        side="black",
        canonical_eco="C50",
        style="Sólido",
        complexity=3,
        default_line_uci="e2e4 e7e5 g1f3 b8c6 f1c4 f8c5",
    ),
    ("black", "contra-londres"): PlayerOpeningSystem(
        slug="contra-londres",
        name="Contra Sistema Londres",
        side="black",
        canonical_eco="D02",
        style="Sólido",
        complexity=2,
        default_line_uci="d2d4 d7d5 c1f4 g8f6 e2e3 c7c5 c2c3 b8c6",
    ),
    ("black", "india-do-rei"): PlayerOpeningSystem(
        slug="india-do-rei",
        name="Índia do Rei",
        side="black",
        canonical_eco="E97",
        style="Agressivo",
        complexity=5,
        default_line_uci="d2d4 g8f6 c2c4 g7g6 b1c3 f8g7 e2e4 d7d6 g1f3 e8g8 f1e2 e7e5",
    ),
    ("black", "eslava"): PlayerOpeningSystem(
        slug="eslava",
        name="Eslava",
        side="black",
        canonical_eco="D12",
        style="Sólido",
        complexity=3,
        default_line_uci="d2d4 d7d5 c2c4 c7c6 g1f3 g8f6",
    ),
    ("black", "gambito-da-dama-recusado"): PlayerOpeningSystem(
        slug="gambito-da-dama-recusado",
        name="Gambito da Dama Recusado",
        side="black",
        canonical_eco="D37",
        style="Sólido",
        complexity=3,
        default_line_uci="d2d4 d7d5 c2c4 e7e6 b1c3 g8f6",
    ),
    ("black", "benoni"): PlayerOpeningSystem(
        slug="benoni",
        name="Benoni",
        side="black",
        canonical_eco="A43",
        style="Agressivo",
        complexity=4,
        default_line_uci="d2d4 c7c5 d4d5 e7e5",
    ),
    ("black", "contra-peao-dama"): PlayerOpeningSystem(
        slug="contra-peao-dama",
        name="Contra Peão da Dama",
        side="black",
        canonical_eco="D00",
        style="Sólido",
        complexity=2,
        default_line_uci="d2d4 d7d5",
    ),
    ("black", "contra-flanco"): PlayerOpeningSystem(
        slug="contra-flanco",
        name="Contra Aberturas de Flanco",
        side="black",
        canonical_eco="A00",
        style="Posicional",
        complexity=2,
        default_line_uci="c2c4 e7e5",
    ),
    ("black", "outras-pretas"): PlayerOpeningSystem(
        slug="outras-pretas",
        name="Outras de Pretas",
        side="black",
        canonical_eco="A00",
        style="Posicional",
        complexity=2,
        default_line_uci="e2e4 c7c5",
    ),
}


def get_system(side: str, slug: str) -> PlayerOpeningSystem:
    s: Side = "black" if side == "black" else "white"
    return SYSTEM_REGISTRY.get(
        (s, slug),
        SYSTEM_REGISTRY[(s, "outras-pretas" if s == "black" else "outras-brancas")],
    )


def _eco_code_num(eco: str | None) -> tuple[str, int]:
    if not eco:
        return "", -1
    clean = eco.strip().upper()
    if len(clean) >= 3 and clean[0] in "ABCDE" and clean[1:3].isdigit():
        return clean[0], int(clean[1:3])
    return clean[:1], -1


def _eco_in_range(eco: str | None, letter: str, lo: int, hi: int) -> bool:
    let, num = _eco_code_num(eco)
    return let == letter and lo <= num <= hi


def classify_player_opening_system(
    user_color: str,
    early_moves_uci: Sequence[str],
    eco: str | None = None,
    opening_name: str | None = None,
) -> PlayerOpeningSystem:
    """Agrupa a partida pelo sistema que O JOGADOR escolhe, ignorando desvios do oponente."""
    side: Side = "black" if user_color == "black" else "white"
    moves = [m.strip().lower() for m in early_moves_uci if m and m.strip()]
    m0 = moves[0] if len(moves) > 0 else ""
    m1 = moves[1] if len(moves) > 1 else ""
    m2 = moves[2] if len(moves) > 2 else ""
    m3 = moves[3] if len(moves) > 3 else ""
    m4 = moves[4] if len(moves) > 4 else ""
    m5 = moves[5] if len(moves) > 5 else ""
    first_six_white = {m0, m2, m4}
    low_name = (opening_name or "").lower()

    if side == "black":
        # 1) Respostas a 1.e4 (ou ECOs equivalentes)
        if (m0 == "e2e4" and m1 == "c7c5") or _eco_in_range(eco, "B", 20, 99) or "sicilian" in low_name:
            return get_system("black", "siciliana")
        if (m0 == "e2e4" and m1 == "c7c6") or _eco_in_range(eco, "B", 10, 19) or "caro-kann" in low_name or "caro kann" in low_name:
            return get_system("black", "caro-kann")
        if (m0 == "e2e4" and m1 == "e7e6") or _eco_in_range(eco, "C", 0, 19) or "french" in low_name:
            return get_system("black", "francesa")
        if (m0 == "e2e4" and m1 == "d7d5") or _eco_in_range(eco, "B", 1, 1) or "scandinavian" in low_name:
            return get_system("black", "escandinava")
        if (m0 == "e2e4" and m1 in {"d7d6", "g7g6"}) or _eco_in_range(eco, "B", 6, 9) or "pirc" in low_name or "modern defense" in low_name:
            return get_system("black", "pirc")
        if (m0 == "e2e4" and m1 == "e7e5") or _eco_in_range(eco, "C", 20, 99):
            if (m2 == "g1f3" and m3 == "g8f6") or _eco_in_range(eco, "C", 42, 43) or "petroff" in low_name or "petrov" in low_name:
                return get_system("black", "petroff")
            if (m2 == "g1f3" and m3 == "d7d6") or _eco_in_range(eco, "C", 41, 41) or "philidor" in low_name:
                return get_system("black", "philidor")
            return get_system("black", "aberta-e5")

        # 2) Respostas a 1.d4
        if (m0 == "d2d4" and "c1f4" in first_six_white) or _eco_in_range(eco, "D", 2, 2) or "london" in low_name:
            return get_system("black", "contra-londres")
        if (
            (m0 == "d2d4" and m1 == "g8f6" and m2 == "c2c4" and m3 == "g7g6")
            or _eco_in_range(eco, "E", 60, 99)
            or "king's indian" in low_name
            or "kings indian" in low_name
        ):
            return get_system("black", "india-do-rei")
        if (m0 == "d2d4" and m1 == "d7d5" and m2 == "c2c4" and m3 == "c7c6") or _eco_in_range(eco, "D", 10, 19) or "slav" in low_name:
            return get_system("black", "eslava")
        if (
            (m0 == "d2d4" and m1 == "d7d5" and m2 == "c2c4" and m3 == "e7e6")
            or _eco_in_range(eco, "D", 30, 69)
            or _eco_in_range(eco, "D", 6, 6)
            or "queen's gambit declined" in low_name
            or "queens gambit declined" in low_name
        ):
            return get_system("black", "gambito-da-dama-recusado")
        if (m0 == "d2d4" and m1 == "c7c5") or _eco_in_range(eco, "A", 43, 44) or _eco_in_range(eco, "A", 56, 79) or "benoni" in low_name:
            return get_system("black", "benoni")
        if m0 == "d2d4" or _eco_in_range(eco, "D", 0, 5) or _eco_in_range(eco, "A", 40, 99) or _eco_in_range(eco, "E", 0, 59):
            return get_system("black", "contra-peao-dama")

        # 3) Flanco / irregulares
        if m0 in {"c2c4", "g1f3", "e2e3", "f2f4", "b2b3", "g2g3", "b2b4", "d2d3"} or _eco_in_range(eco, "A", 0, 39):
            return get_system("black", "contra-flanco")

        return get_system("black", "outras-pretas")

    # ── Brancas ──
    if m0 == "e2e4":
        if m1 == "e7e5":
            if m2 == "g1f3" and ("f1c4" in first_six_white or m4 == "f1c4"):
                return get_system("white", "italiana")
            if m2 == "g1f3" and ("f1b5" in first_six_white or m4 == "f1b5"):
                return get_system("white", "ruy-lopez")
            if m2 == "g1f3" and m4 == "d2d4":
                return get_system("white", "escocesa")
            if m2 == "b1c3":
                return get_system("white", "viena")
            if m2 == "f2f4":
                return get_system("white", "gambito-do-rei")
            # Desvios pretos após 1.e4 e5 2.Nf3 (ex.: Philidor, Petroff, Damiano) pertencem à trilha da Italiana
            if _eco_in_range(eco, "C", 60, 99):
                return get_system("white", "ruy-lopez")
            if _eco_in_range(eco, "C", 44, 45) or _eco_in_range(eco, "C", 47, 47):
                return get_system("white", "escocesa")
            if _eco_in_range(eco, "C", 25, 29):
                return get_system("white", "viena")
            if _eco_in_range(eco, "C", 30, 39):
                return get_system("white", "gambito-do-rei")
            return get_system("white", "italiana")
        if m1 == "c7c5" or _eco_in_range(eco, "B", 20, 99):
            if m2 == "c2c3" or _eco_in_range(eco, "B", 22, 22):
                return get_system("white", "contra-siciliana-alapin")
            return get_system("white", "contra-siciliana")
        if m1 == "c7c6" or _eco_in_range(eco, "B", 10, 19):
            return get_system("white", "contra-caro-kann")
        if m1 == "e7e6" or _eco_in_range(eco, "C", 0, 19):
            return get_system("white", "contra-francesa")
        if m1 == "d7d5" or _eco_in_range(eco, "B", 1, 1):
            return get_system("white", "contra-escandinava")
        return get_system("white", "contra-irregulares-e4")

    if m0 == "d2d4":
        if "c1f4" in first_six_white or _eco_in_range(eco, "D", 2, 2):
            return get_system("white", "sistema-londres")
        if m2 == "c2c4" or m3 == "c2c4" or _eco_in_range(eco, "D", 6, 69):
            return get_system("white", "gambito-da-dama")
        return get_system("white", "peao-dama")

    if m0 == "c2c4" or _eco_in_range(eco, "A", 10, 39):
        return get_system("white", "inglesa")
    if m0 == "g1f3" or _eco_in_range(eco, "A", 4, 9):
        return get_system("white", "reti")

    # Fallback somente por ECO quando não há lances (ex.: testes unitários parciais)
    if _eco_in_range(eco, "C", 50, 59):
        return get_system("white", "italiana")
    if _eco_in_range(eco, "C", 60, 99):
        return get_system("white", "ruy-lopez")
    if _eco_in_range(eco, "C", 44, 45) or _eco_in_range(eco, "C", 47, 47):
        return get_system("white", "escocesa")
    if _eco_in_range(eco, "C", 25, 29):
        return get_system("white", "viena")
    if _eco_in_range(eco, "C", 30, 39):
        return get_system("white", "gambito-do-rei")
    if _eco_in_range(eco, "C", 20, 49) or _eco_in_range(eco, "C", 40, 43):
        return get_system("white", "italiana")
    if _eco_in_range(eco, "B", 22, 22):
        return get_system("white", "contra-siciliana-alapin")
    if _eco_in_range(eco, "B", 20, 99):
        return get_system("white", "contra-siciliana")
    if _eco_in_range(eco, "B", 10, 19):
        return get_system("white", "contra-caro-kann")
    if _eco_in_range(eco, "C", 0, 19):
        return get_system("white", "contra-francesa")
    if _eco_in_range(eco, "B", 1, 1):
        return get_system("white", "contra-escandinava")
    if _eco_in_range(eco, "B", 0, 9):
        return get_system("white", "contra-irregulares-e4")
    if _eco_in_range(eco, "D", 2, 2):
        return get_system("white", "sistema-londres")
    if _eco_in_range(eco, "D", 6, 69):
        return get_system("white", "gambito-da-dama")
    if _eco_in_range(eco, "D", 0, 5):
        return get_system("white", "peao-dama")
    if m5:
        pass
    return get_system("white", "outras-brancas")


def uci_to_formatted_san(moves_uci: Sequence[str], start_fen: str | None = None) -> str:
    board = chess.Board(start_fen) if start_fen else chess.Board()
    parts: list[str] = []
    for idx, uci in enumerate(moves_uci):
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in board.legal_moves:
            break
        san = board.san(move)
        move_no = board.fullmove_number
        if board.turn == chess.WHITE:
            parts.append(f"{move_no}.{san}")
        elif idx == 0:
            parts.append(f"{move_no}...{san}")
        else:
            parts.append(san)
        board.push(move)
    return " ".join(parts)


def line_final_fen(moves_uci: Sequence[str], start_fen: str | None = None) -> str:
    board = chess.Board(start_fen) if start_fen else chess.Board()
    for uci in moves_uci:
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in board.legal_moves:
            break
        board.push(move)
    return board.fen()


def _wilson(score_points: float, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return 0.0, 100.0
    p = max(0.0, min(1.0, score_points / n))
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    return round(max(0.0, (center - half) * 100.0), 1), round(min(100.0, (center + half) * 100.0), 1)


def _shrunk(score_points: float, n: int, prior_n: float = 4.0, prior_mean: float = 0.5) -> float:
    return round(((score_points + prior_n * prior_mean) / (n + prior_n)) * 100.0, 1)


def _elo_exp(user_elo: int, opp_elo: int) -> float:
    return 1.0 / (1.0 + 10.0 ** ((opp_elo - user_elo) / 400.0))


def _to_user_pov(eval_white_cp: int | None, user_color: str) -> int | None:
    if eval_white_cp is None:
        return None
    return eval_white_cp if user_color == "white" else -eval_white_cp


async def aggregate_player_systems(
    db_path: Path,
    period: str = "all",
    side: str = "both",
    time_classes: Sequence[str] = ("rapid", "blitz"),
) -> list[PlayerSystemStat]:
    """Agrega estatísticas de partidas agrupadas pelo sistema do jogador."""
    allowed_tc = [tc.strip().lower() for tc in time_classes if tc.strip()] or ["rapid", "blitz"]
    tc_ph = ",".join("?" for _ in allowed_tc)
    conds = ["analysis_status = 'done'", f"time_class IN ({tc_ph})"]
    params: list[Any] = list(allowed_tc)
    if side in {"white", "black"}:
        conds.append("user_color = ?")
        params.append(side)
    if period in {"30d", "90d"}:
        from datetime import timedelta

        days = 30 if period == "30d" else 90
        cutoff = (datetime.now(tz=UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        conds.append("played_at >= ?")
        params.append(cutoff)

    async with get_db(db_path) as db:
        games_rows = await (
            await db.execute(
                f"""
                SELECT id, user_color, result, eco, opening_name, pgn_raw
                FROM games
                WHERE {' AND '.join(conds)}
                ORDER BY played_at DESC, id DESC
                """,
                params,
            )
        ).fetchall()
        if not games_rows:
            return []

        game_ids = [int(r["id"]) for r in games_rows]
        moves_by_game: dict[int, list[Any]] = {}
        chunk_size = 450
        for idx in range(0, len(game_ids), chunk_size):
            chunk = game_ids[idx : idx + chunk_size]
            ph = ",".join("?" for _ in chunk)
            m_rows = await (
                await db.execute(
                    f"""
                    SELECT game_id, ply, phase, played_uci, eval_after_cp, cp_loss, is_user_move
                    FROM game_moves
                    WHERE game_id IN ({ph}) AND (ply <= 8 OR phase = 'opening')
                    ORDER BY game_id ASC, ply ASC
                    """,
                    chunk,
                )
            ).fetchall()
            for mr in m_rows:
                moves_by_game.setdefault(int(mr["game_id"]), []).append(mr)

    buckets: dict[tuple[Side, str], dict[str, Any]] = {}
    for row in games_rows:
        gid = int(row["id"])
        uc = str(row["user_color"])
        outcome = extract_user_outcome(str(row["result"]), uc)
        raw_eco = str(row["eco"]) if row["eco"] else None
        raw_name = str(row["opening_name"]) if row["opening_name"] else None
        g_moves = moves_by_game.get(gid, [])
        early_uci = [str(m["played_uci"]) for m in g_moves if int(m["ply"]) <= 6]

        system = classify_player_opening_system(uc, early_uci, eco=raw_eco, opening_name=raw_name)
        key = (system.side, system.slug)
        b = buckets.setdefault(
            key,
            {
                "system": system,
                "games_count": 0,
                "wins": 0,
                "draws": 0,
                "losses": 0,
                "early_mistakes": 0,
                "exit_evals": [],
                "expected_scores": [],
                "line_counter": Counter(),
            },
        )
        b["games_count"] += 1
        if outcome == "win":
            b["wins"] += 1
        elif outcome == "draw":
            b["draws"] += 1
        elif outcome == "loss":
            b["losses"] += 1

        meta = extract_pgn_clocks_and_meta(str(row["pgn_raw"] or ""))
        user_elo = meta.white_elo if uc == "white" else meta.black_elo
        opp_elo = meta.black_elo if uc == "white" else meta.white_elo
        if user_elo is not None and opp_elo is not None:
            b["expected_scores"].append(_elo_exp(user_elo, opp_elo))

        op_moves = [m for m in g_moves if str(m["phase"]) == "opening"]
        if op_moves:
            last_ev = _to_user_pov(op_moves[-1]["eval_after_cp"], uc)
            if last_ev is not None:
                b["exit_evals"].append(max(-1000, min(1000, last_ev)))
            for m in op_moves:
                if int(m["is_user_move"]) == 1 and m["cp_loss"] is not None and int(m["cp_loss"]) >= 120:
                    b["early_mistakes"] += 1

        if early_uci:
            b["line_counter"][tuple(early_uci[:6])] += 1

    results: list[PlayerSystemStat] = []
    for b in buckets.values():
        sys_obj: PlayerOpeningSystem = b["system"]
        gc = int(b["games_count"])
        pts = float(b["wins"]) + 0.5 * float(b["draws"])
        score_pct = round((pts / gc) * 100.0, 1)
        shrunk_pct = _shrunk(pts, gc)
        ci_low, ci_high = _wilson(pts, gc)
        exp_list: list[float] = b["expected_scores"]
        exp_pct = round((sum(exp_list) / len(exp_list)) * 100.0, 1) if exp_list else None
        elo_delta = round(score_pct - exp_pct, 1) if exp_pct is not None else None
        early_mpg = round(float(b["early_mistakes"]) / gc, 2)
        exit_evals: list[int] = b["exit_evals"]
        avg_exit = round(sum(exit_evals) / len(exit_evals), 1) if exit_evals else None

        # Foco por frequência × prejuízo (com desconto de confiança para amostra pequena)
        loss_weight = max(0.0, 52.0 - shrunk_pct)
        if elo_delta is not None and elo_delta < 0:
            loss_weight = max(loss_weight, abs(elo_delta))
        conf_factor = gc / (gc + 4.0)
        priority = round(
            (loss_weight * 0.8 + early_mpg * 12.0) * math.log1p(gc) * conf_factor,
            2,
        )

        default_tokens = sys_obj.default_line_uci.split()
        sample_san = uci_to_formatted_san(default_tokens)
        rep_fen = line_final_fen(default_tokens[:8])

        results.append(
            PlayerSystemStat(
                system=sys_obj,
                games_count=gc,
                wins=int(b["wins"]),
                draws=int(b["draws"]),
                losses=int(b["losses"]),
                score_pct=score_pct,
                shrunk_score_pct=shrunk_pct,
                expected_score_pct=exp_pct,
                elo_score_delta=elo_delta,
                score_ci_low=ci_low,
                score_ci_high=ci_high,
                early_mistakes=int(b["early_mistakes"]),
                early_mistakes_per_game=early_mpg,
                avg_exit_eval_cp=avg_exit,
                focus_priority_score=priority,
                sample_moves_san=sample_san,
                representative_fen=rep_fen,
            )
        )

    results.sort(key=lambda s: (-s.games_count, -s.focus_priority_score, s.system.slug))
    return results
