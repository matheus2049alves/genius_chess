from __future__ import annotations

import argparse
import asyncio
import sys

import httpx

from app.config import get_settings
from app.db.database import get_db, init_db
from app.services.analysis_worker import analyze_single_game
from app.services.chesscom_client import ChessComClient
from app.services.engine import StockfishEngine
from app.services.opening_catalog import seed_opening_catalog
from app.services.recommender import MIN_GAMES_LEVEL3, build_opening_recommendations
from app.services.srs_service import generate_review_items, get_due_reviews, get_review_stats
from app.services.sync_service import sync_chesscom_games
from app.services.weakness_report import (
    Period,
    SideFilter,
    build_weakness_report,
    save_weakness_snapshot,
)


def _parse_time_classes(raw: str) -> list[str]:
    return [item.strip().lower() for item in raw.split(",") if item.strip()]


async def _cmd_init_db() -> None:
    settings = get_settings()
    await init_db(settings.database_path)
    print(f"Banco SQLite inicializado em: {settings.database_path}")


async def _cmd_sync(username: str | None, months: int | None, time_classes: list[str]) -> None:
    settings = get_settings()
    await init_db(settings.database_path)
    target_username = (username or settings.chesscom_default_username).strip()
    months_limit = None if months == 0 else months

    async with httpx.AsyncClient(
        headers={"User-Agent": settings.chesscom_user_agent},
        timeout=httpx.Timeout(30.0, connect=10.0),
        follow_redirects=True,
    ) as http_client:
        client = ChessComClient(http_client)
        summary = await sync_chesscom_games(
            db_path=settings.database_path,
            client=client,
            username=target_username,
            time_classes=time_classes,
            months_limit=months_limit,
        )

    print(f"Sincronização concluída para {summary.username}")
    print(f"  Arquivos mensais: {summary.archives_checked}/{summary.archives_total}")
    print(f"  Partidas obtidas: {summary.fetched}")
    print(f"  Novas inseridas:  {summary.inserted}")
    print(f"  Já existentes:    {summary.skipped_existing}")
    print(f"  Filtradas:        {summary.skipped_filtered}")
    print(f"  Inválidas:        {summary.skipped_invalid}")


async def _cmd_stats() -> None:
    settings = get_settings()
    await init_db(settings.database_path)

    async with get_db(settings.database_path) as db:
        total = int((await (await db.execute("SELECT COUNT(*) FROM games")).fetchone())[0])
        by_time = await (
            await db.execute(
                "SELECT time_class, COUNT(*) AS cnt FROM games "
                "GROUP BY time_class ORDER BY cnt DESC"
            )
        ).fetchall()
        by_color = await (
            await db.execute(
                "SELECT user_color, COUNT(*) AS cnt FROM games "
                "GROUP BY user_color ORDER BY cnt DESC"
            )
        ).fetchall()
        by_status = await (
            await db.execute(
                "SELECT analysis_status, COUNT(*) AS cnt FROM games "
                "GROUP BY analysis_status ORDER BY cnt DESC"
            )
        ).fetchall()
        top_ecos = await (
            await db.execute(
                """
                SELECT COALESCE(eco, 'N/A') AS eco,
                       COALESCE(opening_name, '') AS opening_name,
                       COUNT(*) AS cnt
                FROM games
                GROUP BY eco, opening_name
                ORDER BY cnt DESC
                LIMIT 10
                """
            )
        ).fetchall()

    print(f"Total de partidas no banco ({settings.database_path}): {total}")
    if total == 0:
        return

    print("\nPor ritmo (time_class):")
    for row in by_time:
        print(f"  {row['time_class']}: {row['cnt']}")

    print("\nPor cor:")
    for row in by_color:
        print(f"  {row['user_color']}: {row['cnt']}")

    print("\nPor status de análise:")
    for row in by_status:
        print(f"  {row['analysis_status']}: {row['cnt']}")

    print("\nTop 10 aberturas (ECO):")
    for row in top_ecos:
        name = f" — {row['opening_name']}" if row["opening_name"] else ""
        print(f"  {row['eco']}: {row['cnt']}{name}")


async def _cmd_analyze(
    limit: int,
    time_class: str | None,
    game_id: int | None,
    depth: int | None,
    time_limit: float | None,
    force: bool,
) -> None:
    settings = get_settings()
    await init_db(settings.database_path)

    async with get_db(settings.database_path) as db:
        if game_id is not None:
            cursor = await db.execute(
                "SELECT id, COALESCE(eco, 'N/A') AS eco FROM games WHERE id = ?",
                (game_id,),
            )
        else:
            conditions = ["1=1"] if force else ["analysis_status IN ('pending', 'error')"]
            params: list[object] = []
            if time_class:
                conditions.append("time_class = ?")
                params.append(time_class.strip().lower())
            params.append(limit)
            cursor = await db.execute(
                f"""
                SELECT id, COALESCE(eco, 'N/A') AS eco
                FROM games
                WHERE {' AND '.join(conditions)}
                ORDER BY played_at DESC, id DESC
                LIMIT ?
                """,
                params,
            )
        selected = await cursor.fetchall()

    if not selected:
        print("Nenhuma partida elegível para análise.")
        return

    engine = StockfishEngine(
        path=settings.stockfish_path,
        depth=depth if depth is not None else settings.stockfish_depth,
        time_limit_sec=time_limit if time_limit is not None else settings.stockfish_time_limit_sec,
        threads=settings.stockfish_threads,
        hash_mb=settings.stockfish_hash_mb,
    )
    await engine.start()
    total_elapsed = 0.0
    total_calls = 0
    total_hits = 0
    try:
        for row in selected:
            gid = int(row["id"])
            eco = str(row["eco"])
            res = await analyze_single_game(settings.database_path, engine, gid)
            total_elapsed += res.elapsed_sec
            total_calls += res.engine_calls
            total_hits += res.cache_hits
            phases = res.phase_counts
            print(
                f"[game #{gid} | ECO {eco}] "
                f"plies={res.plies} user_moves={res.user_moves} ACPL={res.user_acpl:.1f} "
                f"(O:{phases['opening']} M:{phases['middlegame']} E:{phases['endgame']}) "
                f"engine={res.engine_calls} cache={res.cache_hits} time={res.elapsed_sec:.2f}s"
            )
    finally:
        await engine.stop()

    print(
        f"\nResumo: {len(selected)} partida(s) analisada(s) em {total_elapsed:.2f}s "
        f"(engine_calls={total_calls}, cache_hits={total_hits})"
    )


def _fmt_opt(val: float | None, suffix: str = "") -> str:
    if val is None:
        return "n/d"
    return f"{val:.1f}{suffix}"


def _fmt_pct_ratio(val: float | None) -> str:
    if val is None:
        return "n/d"
    return f"{val * 100:.1f}%"


async def _cmd_report(
    period: Period,
    side: SideFilter,
    time_classes: list[str],
    save_snapshot: bool,
) -> None:
    settings = get_settings()
    await init_db(settings.database_path)
    report = await build_weakness_report(
        db_path=settings.database_path,
        period=period,
        side=side,
        time_classes=time_classes,
        top_blunders_limit=5,
    )

    print("=== RELATÓRIO DE FRAQUEZAS — LOTUS LOCAL TRAINER ===")
    print(
        f"Filtros: período={report.period} | lado={report.side} | "
        f"ritmos={','.join(report.time_classes)}"
    )
    print(
        f"Partidas analisadas: {report.games_analyzed} | "
        f"Lances do usuário: {report.total_user_moves} | "
        f"ACPL global: {_fmt_opt(report.overall_acpl, ' cp')}"
    )

    if report.games_analyzed == 0:
        print("\nNenhuma partida analisada disponível para gerar o diagnóstico.")
        return

    print(
        f"\n[Perfil Inferido] {report.profile.label} "
        f"(style={report.profile.style}, confiança={report.profile.confidence})"
    )
    for reason in report.profile.reasons:
        print(f"  - {reason}")
    print(f"  Tags recomendadas: {', '.join(report.profile.recommended_tags)}")

    op = report.opening
    print("\n[Abertura]")
    print(
        f"  Partidas: {op.games_count} | Lances: {op.user_moves} | "
        f"ACPL: {_fmt_opt(op.avg_cp_loss, ' cp')} | "
        f"Eval médio na saída: {_fmt_opt(op.avg_exit_eval_cp, ' cp')}"
    )
    print(
        f"  Erros precoces (>=120 cp): {op.early_mistakes} "
        f"({op.early_mistakes_per_game:.2f}/jogo | {op.early_mistake_rate_pct:.1f}%)"
    )
    if op.by_eco:
        print("  Desempenho por ECO/cor (top 10):")
        for row in op.by_eco[:10]:
            name = f" {row.opening_name}" if row.opening_name else ""
            print(
                f"    {row.eco} ({row.user_color:5s}) n={row.games_count:2d} "
                f"W/D/L={row.wins}/{row.draws}/{row.losses} score={row.score_pct:5.1f}% "
                f"ACPL={_fmt_opt(row.avg_cp_loss)} exit={_fmt_opt(row.avg_exit_eval_cp)} "
                f"erros={row.early_mistakes}{name}"
            )

    mg = report.middlegame
    print("\n[Meio-jogo]")
    print(
        f"  Partidas: {mg.games_count} | Lances: {mg.user_moves} | "
        f"ACPL: {_fmt_opt(mg.acpl, ' cp')} | "
        f"ACPL c/ damas: {_fmt_opt(mg.queen_middlegame_acpl, ' cp')} "
        f"({mg.queen_middlegame_moves} lances)"
    )
    print(
        f"  Quedas (>=15 pp): {mg.blunders}/{mg.eligible_decisions} decisões "
        f"({mg.blunder_rate_pct:.1f}%) | Partidas afetadas: {mg.affected_games} | "
        f"Perdas técnicas (>=200 cp): {mg.technical_losses_200cp}"
    )

    eg = report.endgame
    print("\n[Final]")
    print(
        f"  Partidas: {eg.games_count} | Lances: {eg.user_moves} | "
        f"ACPL: {_fmt_opt(eg.acpl, ' cp')} | Blunders (>=200 cp): {eg.blunders}"
    )
    print(
        f"  Conversão (>= +150 cp): {_fmt_pct_ratio(eg.conversion_rate)} "
        f"({eg.converted_wins}/{eg.winning_endgames}, desperdiçadas={eg.blown_advantages})"
    )
    print(
        f"  Defesa (<= -150 cp): {_fmt_pct_ratio(eg.defense_rate)} "
        f"({eg.saved_endgames}/{eg.inferior_endgames})"
    )

    if report.top_blunders:
        print("\n[Top 5 Pontos Críticos]")
        for b in report.top_blunders[:5]:
            eco_label = b.eco or "N/A"
            best_label = b.best_uci or "n/d"
            print(
                f"  game #{b.game_id} vs {b.opponent} ({eco_label}, {b.phase}, ply {b.ply}): "
                f"jogou {b.played_uci} (melhor {best_label}) — perda {b.cp_loss} cp"
            )

    if save_snapshot:
        saved = await save_weakness_snapshot(settings.database_path, report)
        print(f"\nSnapshot salvo em weakness_snapshots ({len(saved)} linha(s)).")


async def _cmd_recommend(
    period: Period,
    side: SideFilter,
    time_classes: list[str],
    min_games_level3: int,
) -> None:
    settings = get_settings()
    await init_db(settings.database_path)
    seeded = await seed_opening_catalog(settings.database_path)
    rec = await build_opening_recommendations(
        db_path=settings.database_path,
        period=period,
        side=side,
        time_classes=time_classes,
        min_games_level3=min_games_level3,
    )

    print("=== RECOMENDAÇÕES DE ABERTURAS (3 NÍVEIS) ===")
    print(
        f"Catálogo ECO carregado: {seeded} linhas | Partidas analisadas: {rec.games_analyzed} | "
        f"Perfil: {rec.profile.label} ({rec.profile.style})"
    )

    print("\n[Nível 1 — Ajuste de Lance (menor atrito)]")
    if not rec.level1_move_adjustments:
        print("  Nenhum ajuste imediato de lance encontrado.")
    for item in rec.level1_move_adjustments:
        print(f"  - [{item.user_color:5s} | {item.eco or 'N/A'}] {item.rationale}")

    print("\n[Nível 2 — Transposição / Variante Irmã (atrito médio)]")
    if not rec.level2_sibling_variants:
        print("  Nenhuma variante irmã necessária para os filtros atuais.")
    for item in rec.level2_sibling_variants:
        print(
            f"  - [{item.side:5s}] {item.current_eco} -> "
            f"{item.suggested.eco} {item.suggested.name}: {item.rationale}"
        )

    print("\n[Nível 3 — Nova Abertura Compatível (maior atrito)]")
    print(f"  Aviso: {rec.level3_gate_notice}")
    for item in rec.level3_new_openings:
        print(
            f"  - [{item.side:5s}] Trocar {item.replaced_eco} -> "
            f"{item.suggested.eco} {item.suggested.name}: {item.rationale}"
        )


async def _cmd_drills(generate: bool, kind: str | None, limit: int) -> None:
    settings = get_settings()
    await init_db(settings.database_path)
    await seed_opening_catalog(settings.database_path)
    if generate:
        gen = await generate_review_items(settings.database_path)
        print(
            f"Geração de drills concluída: {gen.inserted} novos, "
            f"{gen.skipped_existing} já existentes | por tipo={gen.by_kind}"
        )

    stats = await get_review_stats(settings.database_path)
    print(
        f"Status SRS: total={stats.total_items} | pendentes agora={stats.due_now} "
        f"| por tipo={stats.by_kind_due}"
    )

    items = await get_due_reviews(settings.database_path, kind=kind, limit=limit)
    if not items:
        print("Nenhum drill pendente para os filtros atuais.")
        return

    print(f"\nPróximos {len(items)} drill(s):")
    for item in items:
        print(
            f"  [#{item.id} | {item.kind}] {item.context_text} "
            f"(melhor: {item.best_san}, perda: {item.cp_loss or 0} cp)"
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="CLI local do Lotus Local Trainer",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init-db", help="Inicializa o banco SQLite com o schema completo.")

    sync_parser = subparsers.add_parser(
        "sync", help="Sincroniza partidas públicas do Chess.com."
    )
    sync_parser.add_argument("--username", default=None, help="Username do Chess.com.")
    sync_parser.add_argument(
        "--months",
        type=int,
        default=12,
        help="Quantidade de arquivos mensais mais recentes (0 = todos).",
    )
    sync_parser.add_argument(
        "--time-classes",
        default="rapid,blitz",
        help="Ritmos separados por vírgula (ex.: rapid,blitz).",
    )

    subparsers.add_parser("stats", help="Exibe estatísticas básicas do banco local.")

    analyze_parser = subparsers.add_parser(
        "analyze", help="Analisa partidas com Stockfish local."
    )
    analyze_parser.add_argument("--limit", type=int, default=5, help="Máximo de partidas.")
    analyze_parser.add_argument(
        "--time-class", default=None, help="Filtrar ritmo (ex.: rapid, blitz)."
    )
    analyze_parser.add_argument("--game-id", type=int, default=None, help="Analisar 1 partida.")
    analyze_parser.add_argument("--depth", type=int, default=None, help="Override de depth.")
    analyze_parser.add_argument(
        "--time-limit", type=float, default=None, help="Override de tempo/lance (s)."
    )
    analyze_parser.add_argument(
        "--force", action="store_true", help="Reanalisar partidas já concluídas."
    )

    report_parser = subparsers.add_parser(
        "report", help="Gera relatório de fraquezas por fase e perfil inferido."
    )
    report_parser.add_argument(
        "--period", choices=["30d", "90d", "all"], default="all", help="Janela temporal."
    )
    report_parser.add_argument(
        "--side", choices=["white", "black", "both"], default="both", help="Cor do usuário."
    )
    report_parser.add_argument(
        "--time-classes",
        default="rapid,blitz",
        help="Ritmos separados por vírgula (ex.: rapid,blitz).",
    )
    report_parser.add_argument(
        "--save-snapshot",
        action="store_true",
        help="Persiste o diagnóstico em weakness_snapshots.",
    )

    recommend_parser = subparsers.add_parser(
        "recommend", help="Recomenda aberturas em 3 níveis com base nas suas partidas."
    )
    recommend_parser.add_argument(
        "--period", choices=["30d", "90d", "all"], default="all", help="Janela temporal."
    )
    recommend_parser.add_argument(
        "--side", choices=["white", "black", "both"], default="both", help="Cor do usuário."
    )
    recommend_parser.add_argument(
        "--time-classes",
        default="rapid,blitz",
        help="Ritmos separados por vírgula (ex.: rapid,blitz).",
    )
    recommend_parser.add_argument(
        "--min-games-level3",
        type=int,
        default=MIN_GAMES_LEVEL3,
        help="Amostra mínima de partidas para sugerir troca completa (Nível 3).",
    )

    drills_parser = subparsers.add_parser(
        "drills", help="Gera e lista drills de revisão espaçada (SRS)."
    )
    drills_parser.add_argument(
        "--generate", action="store_true", help="Gera novos drills de partidas analisadas."
    )
    drills_parser.add_argument(
        "--kind",
        choices=["opening_line", "tactic", "game_blunder", "endgame"],
        default=None,
        help="Filtrar tipo de drill.",
    )
    drills_parser.add_argument("--limit", type=int, default=10, help="Máximo exibido.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "init-db":
        asyncio.run(_cmd_init_db())
    elif args.command == "sync":
        asyncio.run(
            _cmd_sync(
                username=args.username,
                months=args.months,
                time_classes=_parse_time_classes(args.time_classes),
            )
        )
    elif args.command == "stats":
        asyncio.run(_cmd_stats())
    elif args.command == "analyze":
        asyncio.run(
            _cmd_analyze(
                limit=args.limit,
                time_class=args.time_class,
                game_id=args.game_id,
                depth=args.depth,
                time_limit=args.time_limit,
                force=args.force,
            )
        )
    elif args.command == "report":
        asyncio.run(
            _cmd_report(
                period=args.period,
                side=args.side,
                time_classes=_parse_time_classes(args.time_classes),
                save_snapshot=args.save_snapshot,
            )
        )
    elif args.command == "recommend":
        asyncio.run(
            _cmd_recommend(
                period=args.period,
                side=args.side,
                time_classes=_parse_time_classes(args.time_classes),
                min_games_level3=args.min_games_level3,
            )
        )
    elif args.command == "drills":
        asyncio.run(
            _cmd_drills(
                generate=args.generate,
                kind=args.kind,
                limit=args.limit,
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
