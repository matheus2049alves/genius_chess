from __future__ import annotations

import json
from pathlib import Path

import httpx

from app.config import Settings
from app.db.database import init_db
from app.main import create_app
from app.services.chesscom_client import ChessComClient
from app.services.sync_service import sync_chesscom_games

PGN_RAPID = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.10"]
[White "Drunk_Magnus77"]
[Black "Alice"]
[Result "1-0"]
[ECO "C50"]
[ECOUrl "https://www.chess.com/openings/Italian-Game"]

1. e4 e5 2. Nf3 Nc6 3. Bc4 1-0
"""

PGN_BLITZ = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.11"]
[White "Bob"]
[Black "Drunk_Magnus77"]
[Result "0-1"]
[ECO "B01"]
[ECOUrl "https://www.chess.com/openings/Scandinavian-Defense"]

1. e4 d5 2. exd5 Qxd5 0-1
"""


def _build_mock_transport(captured_user_agents: list[str]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        captured_user_agents.append(request.headers.get("user-agent", ""))
        url = str(request.url)
        if url.endswith("/player/drunk_magnus77/games/archives"):
            return httpx.Response(
                200,
                content=json.dumps(
                    {
                        "archives": [
                            "https://api.chess.com/pub/player/drunk_magnus77/games/2026/12"
                        ]
                    }
                ),
            )
        if url.endswith("/player/drunk_magnus77/games/2026/12"):
            return httpx.Response(
                200,
                content=json.dumps(
                    {
                        "games": [
                            {
                                "uuid": "rapid-1",
                                "rules": "chess",
                                "time_class": "rapid",
                                "pgn": PGN_RAPID,
                                "end_time": 1765368000,
                            },
                            {
                                "uuid": "blitz-1",
                                "rules": "chess",
                                "time_class": "blitz",
                                "pgn": PGN_BLITZ,
                                "end_time": 1765454400,
                            },
                            {
                                "uuid": "bullet-1",
                                "rules": "chess",
                                "time_class": "bullet",
                                "pgn": PGN_BLITZ,
                                "end_time": 1765455000,
                            },
                            {
                                "uuid": "chess960-1",
                                "rules": "chess960",
                                "time_class": "rapid",
                                "pgn": PGN_RAPID,
                                "end_time": 1765456000,
                            },
                            {
                                "uuid": "broken-1",
                                "rules": "chess",
                                "time_class": "rapid",
                                "pgn": "",
                                "end_time": 1765457000,
                            },
                        ]
                    }
                ),
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


async def test_sync_filters_user_agent_and_idempotency(tmp_path: Path) -> None:
    db_path = tmp_path / "sync.db"
    await init_db(db_path)
    user_agents: list[str] = []
    ua = "LotusLocalTrainer/0.1 (user: Drunk_Magnus77)"

    async with httpx.AsyncClient(
        transport=_build_mock_transport(user_agents),
        headers={"User-Agent": ua},
    ) as http_client:
        client = ChessComClient(http_client)
        first = await sync_chesscom_games(
            db_path=db_path,
            client=client,
            username="Drunk_Magnus77",
        )
        second = await sync_chesscom_games(
            db_path=db_path,
            client=client,
            username="Drunk_Magnus77",
        )

    assert all(header == ua for header in user_agents)
    assert first.fetched == 5
    assert first.inserted == 2
    assert first.skipped_existing == 0
    assert first.skipped_filtered == 2
    assert first.skipped_invalid == 1

    assert second.fetched == 5
    assert second.inserted == 0
    assert second.skipped_existing == 2
    assert second.skipped_filtered == 2
    assert second.skipped_invalid == 1


async def test_sync_and_games_api_endpoints(tmp_path: Path) -> None:
    db_path = tmp_path / "api.db"
    user_agents: list[str] = []
    ua = "LotusLocalTrainer/0.1 (user: Drunk_Magnus77)"
    settings = Settings(
        database_path=db_path,
        chesscom_user_agent=ua,
        auto_analyze_on_startup=False,
        auto_analyze_after_sync=False,
    )

    async with httpx.AsyncClient(
        transport=_build_mock_transport(user_agents),
        headers={"User-Agent": ua},
    ) as mock_http:
        app = create_app(settings=settings, http_client=mock_http)
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
                sync_resp = await api.post("/api/sync", json={"months_limit": 12})
                assert sync_resp.status_code == 200
                assert sync_resp.json()["inserted"] == 2

                list_resp = await api.get("/api/games")
                assert list_resp.status_code == 200
                listed = list_resp.json()
                assert listed["total"] == 2
                assert len(listed["items"]) == 2

                rapid_only = await api.get("/api/games", params={"time_class": "rapid"})
                assert rapid_only.status_code == 200
                assert rapid_only.json()["total"] == 1
                game_id = rapid_only.json()["items"][0]["id"]

                detail_resp = await api.get(f"/api/games/{game_id}")
                assert detail_resp.status_code == 200
                detail = detail_resp.json()
                assert detail["external_id"] == "rapid-1"
                assert detail["eco"] == "C50"
                assert detail["moves"] == []

                missing = await api.get("/api/games/99999")
                assert missing.status_code == 404
