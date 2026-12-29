from __future__ import annotations

import asyncio
from typing import Any

import httpx

CHESSCOM_API_BASE = "https://api.chess.com/pub"


class ChessComError(RuntimeError):
    """Erro genérico ao consultar a API pública do Chess.com."""


class ChessComNotFoundError(ChessComError):
    """Usuário ou recurso não encontrado na API pública do Chess.com."""


class ChessComClient:
    """Cliente assíncrono para a API pública do Chess.com."""

    def __init__(
        self,
        http_client: httpx.AsyncClient,
        max_retries: int = 3,
        base_backoff_sec: float = 0.5,
        max_retry_after_sec: float = 10.0,
    ) -> None:
        self._client = http_client
        self._max_retries = max_retries
        self._base_backoff_sec = base_backoff_sec
        self._max_retry_after_sec = max_retry_after_sec

    async def get_archives(self, username: str) -> list[str]:
        normalized = username.strip().lower()
        if not normalized:
            raise ValueError("Username do Chess.com não pode ser vazio.")
        url = f"{CHESSCOM_API_BASE}/player/{normalized}/games/archives"
        data = await self._get_json(url)
        archives = data.get("archives", [])
        if not isinstance(archives, list):
            raise ChessComError(f"Resposta inesperada em archives para {normalized}.")
        return [str(item) for item in archives]

    async def get_monthly_games(self, archive_url: str) -> list[dict[str, Any]]:
        data = await self._get_json(archive_url)
        games = data.get("games", [])
        if not isinstance(games, list):
            raise ChessComError(f"Resposta inesperada em {archive_url}.")
        return [game for game in games if isinstance(game, dict)]

    async def _get_json(self, url: str) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = await self._client.get(url)
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < self._max_retries:
                    await asyncio.sleep(self._base_backoff_sec * (2**attempt))
                    continue
                raise ChessComError(f"Falha de rede ao acessar {url}: {exc}") from exc

            if response.status_code == 404:
                raise ChessComNotFoundError(f"Recurso não encontrado no Chess.com: {url}")

            if response.status_code == 429 or 500 <= response.status_code < 600:
                if attempt < self._max_retries:
                    delay = self._retry_delay(response, attempt)
                    await asyncio.sleep(delay)
                    continue
                raise ChessComError(
                    f"Chess.com retornou HTTP {response.status_code} após retries em {url}."
                )

            if response.status_code >= 400:
                raise ChessComError(
                    f"Chess.com retornou HTTP {response.status_code} em {url}."
                )

            try:
                payload = response.json()
            except ValueError as exc:
                raise ChessComError(f"JSON inválido retornado por {url}.") from exc

            if not isinstance(payload, dict):
                raise ChessComError(f"Payload inesperado (não é objeto) em {url}.")
            return payload

        raise ChessComError(f"Não foi possível obter {url}: {last_error}")

    def _retry_delay(self, response: httpx.Response, attempt: int) -> float:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                return min(float(retry_after), self._max_retry_after_sec)
            except ValueError:
                pass
        return min(self._base_backoff_sec * (2**attempt), self._max_retry_after_sec)
