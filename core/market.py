from __future__ import annotations

import asyncio
import math
from datetime import datetime, timezone
from typing import Any

import httpx

BASE_URL = "https://nerkhara.com/api/v1"
ASSETS = {"BTC": "btc", "ETH": "eth", "SOL": "sol"}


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


def convert_usdt_quote(price_usdt: float, usdt_toman: float, usd_toman: float) -> tuple[float, float]:
    if not all(math.isfinite(value) and value > 0 for value in (price_usdt, usdt_toman, usd_toman)):
        raise ValueError("Market prices must be finite and positive")
    # NerkhAra publishes crypto in USDT, not USD. Use the independently
    # observed USDT/IRT and USD/IRT quotes for the conversion.
    return price_usdt * usdt_toman, price_usdt * usdt_toman / usd_toman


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
        usd_item, usdt_item = await asyncio.gather(self._fetch("usd"), self._fetch("usdt"))
        usd_toman = float(usd_item["price"])
        usdt_toman = float(usdt_item["price"])
        if str(usd_item.get("unit", "")).upper() not in {"IRT", "TOMAN"} or not math.isfinite(usd_toman) or usd_toman <= 0:
            raise ValueError("USD source did not return a finite positive toman quote")
        if str(usdt_item.get("unit", "")).upper() not in {"IRT", "TOMAN"} or not math.isfinite(usdt_toman) or usdt_toman <= 0:
            raise ValueError("USDT source did not return a finite positive toman quote")

        assets: list[dict[str, Any]] = [{
            "symbol": "USDT",
            "price_usdt": 1.0,
            "price_usd": usdt_toman / usd_toman,
            "price_toman": usdt_toman,
            "change_24h_pct": usdt_item.get("change_pct"),
            "low_24h_usd": None,
            "high_24h_usd": None,
            "source": "NerkhAra",
            "observed_at": usdt_item["_observed_at"],
        }]

        for symbol, asset_id in ASSETS.items():
            item = await self._fetch(asset_id)
            if str(item.get("unit", "")).upper() != "USDT":
                raise ValueError(f"{symbol} provider quote is not in USDT")
            price_usdt = float(item["price"])
            price_toman, price_usd = convert_usdt_quote(price_usdt, usdt_toman, usd_toman)
            low = float(item["low_24h"]) if item.get("low_24h") is not None else None
            high = float(item["high_24h"]) if item.get("high_24h") is not None else None
            if (low is not None and (not math.isfinite(low) or low <= 0)) or (high is not None and (not math.isfinite(high) or high <= 0)):
                raise ValueError(f"{symbol} provider returned an invalid 24-hour range")
            assets.append({
                "symbol": symbol,
                "price_usdt": price_usdt,
                "price_usd": price_usd,
                "price_toman": price_toman,
                "change_24h_pct": item.get("change_pct"),
                "low_24h_usd": (low * usdt_toman / usd_toman) if low is not None else None,
                "high_24h_usd": (high * usdt_toman / usd_toman) if high is not None else None,
                "source": "NerkhAra",
                "observed_at": item["_observed_at"],
            })
        return {
            "usd_toman": usd_toman,
            "usdt_toman": usdt_toman,
            "usd_source": "NerkhAra Tehran free market",
            "usd_observed_at": usd_item["_observed_at"],
            "usdt_observed_at": usdt_item["_observed_at"],
            "assets": assets,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
