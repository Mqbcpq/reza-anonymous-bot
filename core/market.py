from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import httpx

BASE_URL = "https://nerkhara.com/api/v1"
ASSETS = {"BTC": "btc", "ETH": "eth", "USDT": "usdt", "SOL": "sol"}


def _unwrap(payload: dict[str, Any]) -> dict[str, Any]:
    if isinstance(payload.get("item"), dict):
        return payload["item"]
    if isinstance(payload.get("data"), dict):
        return payload["data"]
    if isinstance(payload.get("items"), list) and payload["items"]:
        return payload["items"][0]
    return payload


def _timestamp(item: dict[str, Any]) -> datetime:
    raw = item.get("updated_utc")
    if not raw:
        raise ValueError("Missing source timestamp")
    value = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class MarketProvider:
    def __init__(self) -> None:
        self._client = httpx.AsyncClient(timeout=8.0, headers={"User-Agent": "RezaBot/1.0"})
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._lock = asyncio.Lock()

    async def close(self) -> None:
        await self._client.aclose()

    async def _fetch(self, asset_id: str) -> dict[str, Any]:
        async with self._lock:
            cached = self._cache.get(asset_id)
            if cached and asyncio.get_running_loop().time() - cached[0] < 60:
                return cached[1]
        response = await self._client.get(f"{BASE_URL}/latest/{asset_id}.json")
        response.raise_for_status()
        item = _unwrap(response.json())
        if item.get("stale") is True:
            raise ValueError(f"Source marks {asset_id} data stale")
        observed_at = _timestamp(item)
        age = (datetime.now(timezone.utc) - observed_at).total_seconds()
        if age < -300 or age > 20 * 60:
            raise ValueError(f"{asset_id} source timestamp is outside freshness window")
        item["_observed_at"] = observed_at.isoformat()
        async with self._lock:
            self._cache[asset_id] = (asyncio.get_running_loop().time(), item)
        return item

    async def summary(self) -> dict[str, Any]:
        usd_item = await self._fetch("usd")
        usd_price = float(usd_item["price"])
        if str(usd_item.get("unit", "")).upper() not in {"IRT", "TOMAN"} or usd_price <= 0:
            raise ValueError("USD source did not return a positive toman quote")

        assets: list[dict[str, Any]] = []
        for symbol, asset_id in ASSETS.items():
            item = await self._fetch(asset_id)
            unit = str(item.get("unit", "")).upper()
            if symbol == "USDT" and unit in {"IRT", "TOMAN"}:
                toman = float(item["price"])
                usd_value = toman / usd_price
                low_usd = high_usd = None
            else:
                if unit != "USD":
                    raise ValueError(f"{symbol} provider quote is not in USD")
                usd_value = float(item["price"])
                if usd_value <= 0:
                    raise ValueError(f"{symbol} provider returned a non-positive price")
                toman = usd_value * usd_price
                low_usd = item.get("low_24h")
                high_usd = item.get("high_24h")
            assets.append({
                "symbol": symbol,
                "price_usd": usd_value,
                "price_toman": toman,
                "change_24h_pct": item.get("change_pct"),
                "low_24h_usd": low_usd,
                "high_24h_usd": high_usd,
                "source": "NerkhAra",
                "observed_at": item["_observed_at"],
            })
        return {
            "usd_toman": usd_price,
            "usd_source": "NerkhAra Tehran free market",
            "usd_observed_at": usd_item["_observed_at"],
            "assets": assets,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
