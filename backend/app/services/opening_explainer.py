from __future__ import annotations

from typing import Literal

import chess

_CENTRAL_CORE: frozenset[chess.Square] = frozenset({chess.D4, chess.E4, chess.D5, chess.E5})
_EXTENDED_CENTER: frozenset[chess.Square] = frozenset(
    {chess.C4, chess.C5, chess.D4, chess.E4, chess.D5, chess.E5, chess.F4, chess.F5}
)
_PAWN_BREAK_LABELS: dict[str, tuple[str, str]] = {
    "c4": ("ruptura lateral c4", "Desafia o centro adversário por d5 com peão lateral e abre a coluna c."),
    "c5": ("ruptura lateral c5", "Ataca d4 com peão de ala sem espelhar o centro, disputando a coluna c."),
    "d4": ("ruptura central d4", "Abre ou conquista espaço vital no centro e libera o bispo de c1."),
    "d5": ("ruptura central d5", "Contesta o controle central branco e cria tensão direta sobre e4/c4."),
    "e4": ("avanço central e4", "Ocupa o centro, controla d5/f5 e abre linhas para bispo e dama."),
    "e5": ("avanço central e5", "Ganha espaço no centro, questiona peças em f6/d4 e restringe o rival."),
    "f4": ("expansão agressiva f4", "Apoia e5/e4 ou prepara abertura da coluna f visando ataque na ala do rei."),
    "f5": ("contra-ataque f5", "Golpe temático na ala do rei pressionando e4 ou abrindo a coluna f."),
    "b4": ("expansão na ala da dama", "Ganha espaço contra c5/c3 e prepara o ataque de minoria ou fianchetto."),
    "b5": ("expansão na ala da dama", "Ganha espaço e tempos contra c4/c3, iniciando contra-jogo lateral."),
}
_PROPHYLAXIS_MAP: dict[tuple[chess.Color, str], tuple[str, str]] = {
    (chess.WHITE, "a3"): ("profilaxia a3", "Tira b4 de cavalos e bispos adversários e prepara expansão com b4."),
    (chess.WHITE, "h3"): ("profilaxia h3", "Impede ...Bg4/...Ng4 e cria um respiro útil para o rei rocar seguro."),
    (chess.WHITE, "c3"): ("suporte central c3", "Prepara ou sustenta d4 e abre casa de recuo segura em c2/b3 para o bispo."),
    (chess.WHITE, "d3"): ("estrutura sólida d3", "Sustenta e4 com firmeza e abre a diagonal do bispo de c1."),
    (chess.WHITE, "e3"): ("estrutura sólida e3", "Reforça d4 e prepara o desenvolvimento do bispo de casas claras."),
    (chess.BLACK, "a6"): ("profilaxia …a6", "Evita Bb5/Nb5 incomodando c6/d6 e prepara contra-jogo com …b5."),
    (chess.BLACK, "h6"): ("profilaxia …h6", "Tira g5 do bispo/cavalo rival e cria casa de fuga para o rei."),
    (chess.BLACK, "c6"): ("suporte central …c6", "Sustenta d5 com solidez e mantém a diagonal da dama flexível."),
    (chess.BLACK, "d6"): ("estrutura sólida …d6", "Controla e5 e abre o bispo de c8 sem comprometer a estrutura."),
    (chess.BLACK, "e6"): ("estrutura sólida …e6", "Fecha diagonais contra f7, reforça d5 e prepara o desenvolvimento de Bf8."),
}
_PIECE_NAME_PT: dict[chess.PieceType, str] = {
    chess.PAWN: "peão",
    chess.KNIGHT: "cavalo",
    chess.BISHOP: "bispo",
    chess.ROOK: "torre",
    chess.QUEEN: "dama",
    chess.KING: "rei",
}
_STARTING_MINOR_SQS: frozenset[tuple[chess.Color, chess.Square]] = frozenset(
    {
        (chess.WHITE, chess.B1),
        (chess.WHITE, chess.G1),
        (chess.WHITE, chess.C1),
        (chess.WHITE, chess.F1),
        (chess.BLACK, chess.B8),
        (chess.BLACK, chess.G8),
        (chess.BLACK, chess.C8),
        (chess.BLACK, chess.F8),
    }
)


def _format_move_prefix(board_before: chess.Board, san: str) -> str:
    return (
        f"{board_before.fullmove_number}.{san}"
        if board_before.turn == chess.WHITE
        else f"{board_before.fullmove_number}…{san}"
    )


def _detect_attack_or_pin(
    board_after: chess.Board,
    mover: chess.Color,
    to_sq: chess.Square,
) -> tuple[str | None, str | None]:
    opp = not mover
    attacked = board_after.attacks(to_sq)
    opp_queen_sqs = board_after.pieces(chess.QUEEN, opp)
    for q_sq in opp_queen_sqs:
        if q_sq in attacked:
            return "ganho de tempo", f"Ataca a dama adversária em {chess.square_name(q_sq)}, desenvolvendo com iniciativa."

    opp_king_sq = board_after.king(opp)
    if opp_king_sq is not None and board_after.is_check():
        return "xeque tático", "Dá xeque e força resposta imediata antes do oponente completar o plano."

    moved_piece = board_after.piece_at(to_sq)
    if moved_piece and moved_piece.piece_type in {chess.BISHOP, chess.ROOK, chess.QUEEN}:
        for sq in attacked:
            target = board_after.piece_at(sq)
            if (
                target
                and target.color == opp
                and target.piece_type in {chess.KNIGHT, chess.BISHOP}
                and board_after.is_pinned(opp, sq)
            ):
                p_name = _PIECE_NAME_PT[target.piece_type]
                return "cravada", f"Crava o {p_name} em {chess.square_name(sq)}, restringindo o contra-jogo central."
    return None, None


def explain_opening_step(
    board_before: chess.Board,
    move: chess.Move,
    *,
    who: Literal["you", "opp"],
    opening_name: str,
    side: Literal["white", "black"],
    structure_name: str | None = None,
    section_objective: str | None = None,
) -> tuple[str, str]:
    """Gera (título, explicação) específicos para um lance de abertura via python-chess."""
    san = board_before.san(move)
    prefix = _format_move_prefix(board_before, san)
    mover = board_before.turn
    piece = board_before.piece_at(move.from_square)
    dest_name = chess.square_name(move.to_square)
    actor = "você" if who == "you" else "o oponente"

    if board_before.is_castling(move):
        castle_kind = "roque curto" if chess.square_file(move.to_square) == 6 else "roque grande"
        title = f"{prefix} — roque seguro"
        why = (
            f"O {castle_kind} tira o rei do centro e conecta as torres para disputar "
            f"as colunas centrais em {opening_name}."
        )
        return title, why

    board_after = board_before.copy(stack=False)
    board_after.push(move)

    if board_before.is_capture(move):
        captured = board_before.piece_at(move.to_square)
        cap_name = _PIECE_NAME_PT.get(captured.piece_type, "peça") if captured else "peão"
        file_char = chess.square_name(move.from_square)[0]
        if piece and piece.piece_type == chess.PAWN and move.to_square in _CENTRAL_CORE:
            title = f"{prefix} — troca central"
            why = (
                f"Captura o {cap_name} em {dest_name} e altera a estrutura de peões, "
                f"abrindo a coluna {file_char} para o jogo de peças."
            )
        else:
            title = f"{prefix} — captura em {dest_name}"
            why = (
                f"Elimina o {cap_name} em {dest_name} simplificando a tensão e "
                f"disputando o controle da casa {dest_name}."
            )
        if structure_name and who == "you":
            why = f"{why} Mantém a coerência com {structure_name}."
        return title, why

    tag, tactical_why = _detect_attack_or_pin(board_after, mover, move.to_square)
    if tag and tactical_why:
        return f"{prefix} — {tag}", tactical_why

    if piece and piece.piece_type == chess.PAWN:
        # Fianchetto
        if (mover == chess.WHITE and dest_name in {"g3", "b3"}) or (
            mover == chess.BLACK and dest_name in {"g6", "b6"}
        ):
            diag = "h1–a8" if dest_name in {"g3", "g6"} else "a1–h8"
            return (
                f"{prefix} — prepara fianchetto",
                f"Abre caminho para o bispo na grande diagonal {diag}, pressionando o centro à distância.",
            )

        proph = _PROPHYLAXIS_MAP.get((mover, dest_name))
        if proph:
            return f"{prefix} — {proph[0]}", proph[1]

        brk = _PAWN_BREAK_LABELS.get(dest_name)
        if brk:
            why = brk[1]
            if structure_name and who == "you":
                why = f"{why} Plano alinhado à estrutura {structure_name}."
            return f"{prefix} — {brk[0]}", why

        return (
            f"{prefix} — avanço de peão",
            f"Ajusta a estrutura de peões controlando casas vizinhas de {dest_name} para preparar as peças de {actor}.",
        )

    if piece and piece.piece_type == chess.BISHOP:
        if (mover == chess.WHITE and dest_name in {"g2", "b2"}) or (
            mover == chess.BLACK and dest_name in {"g7", "b7"}
        ):
            return (
                f"{prefix} — fianchetto ativo",
                f"Coloca o bispo na grande diagonal controlando o centro e apoiando futuras rupturas em {opening_name}.",
            )
        if (mover == chess.WHITE and dest_name == "c4") or (
            mover == chess.BLACK and dest_name == "c5"
        ):
            target_f = "f7" if mover == chess.WHITE else "f2"
            return (
                f"{prefix} — pressão em {target_f}",
                f"Desenvolve o bispo mirando o ponto sensível {target_f} e controlando a diagonal central.",
            )
        if (mover, move.from_square) in _STARTING_MINOR_SQS:
            return (
                f"{prefix} — desenvolvimento do bispo",
                f"Tira o bispo da casa inicial para {dest_name}, abrindo caminho para o roque e coordenando o centro.",
            )
        return (
            f"{prefix} — reposicionamento do bispo",
            f"Reacomoda o bispo em {dest_name} para fugir de ataques ou reforçar o controle da diagonal.",
        )

    if piece and piece.piece_type == chess.KNIGHT:
        if (mover, move.from_square) in _STARTING_MINOR_SQS:
            ctrl = "o centro e casas críticas"
            if dest_name in {"f3", "c3", "f6", "c6"}:
                ctrl = "d4/e5" if mover == chess.WHITE else "d5/e4"
            return (
                f"{prefix} — desenvolvimento ativo",
                f"Leva o cavalo à casa natural {dest_name}, disputando {ctrl} e acelerando o roque.",
            )
        if move.to_square in _EXTENDED_CENTER:
            return (
                f"{prefix} — centralização do cavalo",
                f"Instala o cavalo em {dest_name}, melhorando sua mobilidade e pressionando o território adversário.",
            )
        return (
            f"{prefix} — manobra de cavalo",
            f"Redireciona o cavalo para {dest_name}, buscando casa mais ativa ou reforçando a defesa da estrutura.",
        )

    if piece and piece.piece_type == chess.ROOK:
        col = dest_name[0]
        return (
            f"{prefix} — torre na coluna {col}",
            f"Ativa a torre na coluna {col} apoiando o avanço central ou pressionando peões adversários.",
        )

    if piece and piece.piece_type == chess.QUEEN:
        return (
            f"{prefix} — coordenação da dama",
            f"Posiciona a dama em {dest_name} conectando as torres e vigiando o ponto crítico da linha.",
        )

    fallback_suffix = f" ({section_objective})" if section_objective and who == "you" else ""
    return (
        f"{prefix} — ajuste posicional",
        f"Consolida a coordenação em {dest_name} preparando o próximo lance da variante{fallback_suffix}.",
    )
