from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from app.db.database import get_db

LICHESS_RATING_BUCKETS: tuple[int, ...] = (0, 1000, 1200, 1400, 1600, 1800, 2000, 2200, 2500)


@dataclass(frozen=True)
class ExplorerMoveStat:
    uci: str
    san: str
    white: int
    draws: int
    black: int
    total: int
    freq_pct: float
    white_win_pct: float
    black_win_pct: float
    avg_rating: int | None = None


@dataclass(frozen=True)
class ExplorerPositionData:
    fen_key: str
    source: str
    rating_band: str
    speeds: str
    total_games: int
    opening_eco: str | None
    opening_name: str | None
    moves: list[ExplorerMoveStat]
    from_cache: bool = False


def rating_band_for_elo(elo: int | None) -> str:
    """Seleciona até 3 buckets do Lichess Explorer centrados no Elo do jogador."""
    if elo is None:
        return "1200,1400,1600"
    closest_idx = min(
        range(len(LICHESS_RATING_BUCKETS)),
        key=lambda i: abs(LICHESS_RATING_BUCKETS[i] - elo),
    )
    start = max(0, closest_idx - 1)
    end = min(len(LICHESS_RATING_BUCKETS), start + 3)
    start = max(0, end - 3)
    return ",".join(str(b) for b in LICHESS_RATING_BUCKETS[start:end])


def speeds_for_time_class(time_class: str) -> str:
    tc = time_class.strip().lower()
    if tc == "rapid":
        return "rapid,classical"
    return "blitz,rapid"


def _parse_explorer_payload(
    fen_key: str,
    source: str,
    rating_band: str,
    speeds: str,
    payload: dict[str, Any],
    from_cache: bool,
) -> ExplorerPositionData:
    raw_moves = payload.get("moves") or []
    white_tot = int(payload.get("white") or 0)
    draws_tot = int(payload.get("draws") or 0)
    black_tot = int(payload.get("black") or 0)
    total_games = white_tot + draws_tot + black_tot
    if total_games <= 0 and raw_moves:
        total_games = sum(
            int(m.get("white") or 0) + int(m.get("draws") or 0) + int(m.get("black") or 0)
            for m in raw_moves
        )

    moves: list[ExplorerMoveStat] = []
    for m in raw_moves:
        w = int(m.get("white") or 0)
        d = int(m.get("draws") or 0)
        b = int(m.get("black") or 0)
        mtot = w + d + b
        if mtot <= 0:
            continue
        uci = str(m.get("uci") or "").strip().lower()
        san = str(m.get("san") or uci).strip()
        if not uci:
            continue
        freq = round((mtot / total_games) * 100.0, 2) if total_games > 0 else 0.0
        w_pct = round(((w + 0.5 * d) / mtot) * 100.0, 1)
        b_pct = round(((b + 0.5 * d) / mtot) * 100.0, 1)
        avg_r = int(m["averageRating"]) if m.get("averageRating") is not None else None
        moves.append(
            ExplorerMoveStat(
                uci=uci,
                san=san,
                white=w,
                draws=d,
                black=b,
                total=mtot,
                freq_pct=freq,
                white_win_pct=w_pct,
                black_win_pct=b_pct,
                avg_rating=avg_r,
            )
        )

    opening = payload.get("opening") or {}
    eco = str(opening["eco"]).strip().upper() if opening.get("eco") else None
    name = str(opening["name"]).strip() if opening.get("name") else None
    return ExplorerPositionData(
        fen_key=fen_key,
        source=source,
        rating_band=rating_band,
        speeds=speeds,
        total_games=total_games,
        opening_eco=eco,
        opening_name=name,
        moves=moves,
        from_cache=from_cache,
    )


class LichessExplorerClient:
    """Cliente assíncrono para o Lichess Opening Explorer com cache SQLite e fallback offline."""

    def __init__(
        self,
        http_client: httpx.AsyncClient,
        *,
        token: str | None = None,
        base_url: str = "https://explorer.lichess.ovh",
        enabled: bool = True,
        cache_ttl_days: int = 30,
        min_interval_sec: float = 0.35,
    ) -> None:
        self._http = http_client
        self._token = token.strip() if token and token.strip() else None
        self._base_url = base_url.rstrip("/")
        self._enabled = enabled
        self._cache_ttl_days = max(1, cache_ttl_days)
        self._min_interval_sec = max(0.0, min_interval_sec)
        self._rate_lock = asyncio.Lock()
        self._last_request_ts = 0.0
        self.last_error: str | None = None

    @property
    def configured(self) -> bool:
        return self._enabled and self._token is not None

    @property
    def enabled(self) -> bool:
        return self._enabled

    async def _throttle(self) -> None:
        if self._min_interval_sec <= 0:
            return
        async with self._rate_lock:
            now = time.monotonic()
            elapsed = now - self._last_request_ts
            if elapsed < self._min_interval_sec:
                await asyncio.sleep(self._min_interval_sec - elapsed)
            self._last_request_ts = time.monotonic()

    async def _read_cache(
        self,
        db_path: Path,
        fen_key: str,
        source: str,
        rating_band: str,
        speeds: str,
    ) -> dict[str, Any] | None:
        cutoff = (datetime.now(tz=UTC) - timedelta(days=self._cache_ttl_days)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        async with get_db(db_path) as db:
            row = await (
                await db.execute(
                    """
                    SELECT payload_json, fetched_at
                    FROM explorer_cache
                    WHERE fen_key = ? AND source = ? AND rating_band = ? AND speeds = ?
                      AND fetched_at >= ?
                    """,
                    (fen_key, source, rating_band, speeds, cutoff),
                )
            ).fetchone()
        if row is None:
            return None
        try:
            data = json.loads(str(row["payload_json"]))
            return data if isinstance(data, dict) else None
        except (ValueError, TypeError):
            return None

    async def _write_cache(
        self,
        db_path: Path,
        fen_key: str,
        source: str,
        rating_band: str,
        speeds: str,
        payload: dict[str, Any],
    ) -> None:
        now_iso = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        async with get_db(db_path) as db:
            await db.execute(
                """
                INSERT INTO explorer_cache (fen_key, source, rating_band, speeds, payload_json, fetched_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(fen_key, source, rating_band, speeds) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    fetched_at = excluded.fetched_at
                """,
                (fen_key, source, rating_band, speeds, json.dumps(payload), now_iso),
            )
            await db.commit()

    async def get_position(
        self,
        db_path: Path,
        fen_key: str,
        rating_band: str = "1200,1400,1600",
        speeds: str = "rapid,classical",
        source: str = "lichess",
        allow_remote: bool = True,
        moves_limit: int = 8,
    ) -> ExplorerPositionData | None:
        cached = await self._read_cache(db_path, fen_key, source, rating_band, speeds)
        if cached is not None:
            return _parse_explorer_payload(
                fen_key=fen_key,
                source=source,
                rating_band=rating_band,
                speeds=speeds,
                payload=cached,
                from_cache=True,
            )

        if not allow_remote or not self._enabled:
            return None

        url = f"{self._base_url}/{source}"
        params: dict[str, Any] = {
            "fen": f"{fen_key} 0 1",
            "moves": moves_limit,
            "topGames": 0,
            "recentGames": 0,
        }
        if source == "lichess":
            params["ratings"] = rating_band
            params["speeds"] = speeds

        headers = {"Accept": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"

        for attempt in range(2):
            await self._throttle()
            try:
                resp = await self._http.get(url, params=params, headers=headers, timeout=10.0)
            except (httpx.HTTPError, OSError) as exc:
                self.last_error = f"rede: {exc}"
                return None

            if resp.status_code == 200:
                try:
                    payload = resp.json()
                except ValueError:
                    self.last_error = "Resposta JSON inválida do Lichess Explorer."
                    return None
                if not isinstance(payload, dict):
                    return None
                self.last_error = None
                await self._write_cache(db_path, fen_key, source, rating_band, speeds, payload)
                return _parse_explorer_payload(
                    fen_key=fen_key,
                    source=source,
                    rating_band=rating_band,
                    speeds=speeds,
                    payload=payload,
                    from_cache=False,
                )

            if resp.status_code == 429 and attempt == 0:
                retry_raw = resp.headers.get("Retry-After")
                try:
                    wait_sec = min(3.0, max(0.5, float(retry_raw))) if retry_raw else 1.5
                except ValueError:
                    wait_sec = 1.5
                await asyncio.sleep(wait_sec)
                continue

            self.last_error = f"HTTP {resp.status_code} no Lichess Explorer."
            return None

        return None
