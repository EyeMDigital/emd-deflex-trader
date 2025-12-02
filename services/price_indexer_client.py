"""Helpers for interacting with the external price indexer service.

The price indexer owns any upstream credentials (such as Deflex API keys and
referrer configuration). This application never stores or allows editing of
those sensitive values; it simply proxies requests to the indexer.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any, Dict, Optional

import requests

logger = logging.getLogger(__name__)

_PRICE_INDEXER_URL = os.getenv("PRICE_INDEXER_URL", "http://178.156.195.26:8080")
_ASSET_CACHE: Dict[str, Dict[str, Any]] = {}
_ASSET_CACHE_EXPIRES_AT = 0.0
_ASSET_CACHE_LOCK = threading.Lock()
_ASSET_CACHE_TTL = float(os.getenv("PRICE_INDEXER_ASSET_CACHE_SECONDS", "300"))


def _build_url(path: str) -> str:
    base = _PRICE_INDEXER_URL.rstrip("/")
    return f"{base}/{path.lstrip('/')}"


def _normalize_assets(raw: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    normalized: Dict[str, Dict[str, Any]] = {}
    for symbol, payload in raw.items():
        if not isinstance(payload, dict):
            continue
        try:
            asset_id = int(payload["id"])
        except (KeyError, TypeError, ValueError):
            logger.warning("Skipping asset %s because of invalid id payload: %r", symbol, payload)
            continue
        decimals_raw = payload.get("decimals", 6)
        try:
            decimals = int(decimals_raw)
        except (TypeError, ValueError):
            decimals = 6
        chart_id = payload.get("chart_id")
        if chart_id is not None:
            chart_id = str(chart_id)
        normalized[symbol.upper()] = {
            "id": asset_id,
            "decimals": decimals,
            "chart_id": chart_id,
        }
    return normalized


def get_supported_assets(*, force: bool = False, timeout: float = 5.0) -> Dict[str, Dict[str, Any]]:
    """Return the supported assets registry from the price indexer."""
    global _ASSET_CACHE, _ASSET_CACHE_EXPIRES_AT
    now = time.time()
    with _ASSET_CACHE_LOCK:
        if not force and _ASSET_CACHE and now < _ASSET_CACHE_EXPIRES_AT:
            return _ASSET_CACHE
    try:
        url = _build_url("assets")
        resp = requests.get(url, timeout=timeout)
        resp.raise_for_status()
        assets = _normalize_assets(resp.json())
    except Exception as exc:  # pragma: no cover - network failure path
        logger.warning("Failed to fetch supported assets from price indexer: %s", exc)
        with _ASSET_CACHE_LOCK:
            if _ASSET_CACHE:
                return _ASSET_CACHE
        raise
    with _ASSET_CACHE_LOCK:
        _ASSET_CACHE = assets
        _ASSET_CACHE_EXPIRES_AT = now + _ASSET_CACHE_TTL
    return assets


def refresh_supported_assets(timeout: float = 5.0) -> Dict[str, Dict[str, Any]]:
    """Force a fresh asset list fetch."""
    return get_supported_assets(force=True, timeout=timeout)


def get_asset(symbol: str, *, timeout: float = 5.0) -> Dict[str, Any]:
    """Lookup a single asset by symbol (case insensitive)."""
    assets = get_supported_assets(timeout=timeout)
    try:
        return assets[symbol.upper()]
    except KeyError as exc:
        raise KeyError(f"Unsupported asset symbol: {symbol}") from exc


def get_prices(timeout: float = 5.0) -> Dict[str, Dict[str, Any]]:
    """Fetch the latest price snapshots from the price indexer."""
    url = _build_url("prices")
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()
    raw = resp.json()
    return {
        symbol.upper(): payload
        for symbol, payload in raw.items()
        if isinstance(payload, dict)
    }


def get_price(symbol: str, *, timeout: float = 5.0) -> Optional[Dict[str, Any]]:
    """Fetch a single price snapshot, returning None when unavailable."""
    url = _build_url(f"prices/{symbol}")
    resp = requests.get(url, timeout=timeout)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    payload = resp.json()
    if not isinstance(payload, dict):
        return None
    payload["symbol"] = payload.get("asset", {}).get("symbol", symbol.upper())
    return payload


def get_price_values(timeout: float = 5.0) -> Dict[str, float]:
    """Convenience helper that reduces price snapshots to raw float values."""
    snapshots = get_prices(timeout=timeout)
    values: Dict[str, float] = {}
    for symbol, payload in snapshots.items():
        price = payload.get("price")
        if price is None:
            continue
        try:
            values[symbol.upper()] = float(price)
        except (TypeError, ValueError):
            continue
    return values


def deflex_fetch_quote(
    *,
    from_asa: int,
    to_asa: int,
    amount: int,
    quote_type: str = "fixed-input",
    address: Optional[str] = None,
    opt_in: Optional[bool] = None,
    disabled_protocols: str = "",
    max_group_size: int = 16,
    max_depth: int = 4,
    timeout: float = 30.0,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "fromASAID": int(from_asa),
        "toASAID": int(to_asa),
        "amount": int(amount),
        "type": quote_type,
        "disabled_protocols": disabled_protocols,
        "max_group_size": max_group_size,
        "max_depth": max_depth,
    }
    if address:
        payload["address"] = address
    if opt_in is not None:
        payload["optIn"] = opt_in
    url = _build_url("deflex/fetch-quote")
    resp = requests.post(url, json=payload, timeout=timeout)
    resp.raise_for_status()
    parsed = resp.json()
    if not isinstance(parsed, dict):
        raise RuntimeError("Unexpected response from price indexer fetch-quote endpoint")
    return parsed


def deflex_fetch_swap_transactions(
    *,
    quote: Dict[str, Any],
    address: str,
    slippage: float = 1.0,
    timeout: float = 30.0,
) -> Dict[str, Any]:
    payload = {
        "quote": quote,
        "address": address,
        "slippage": slippage,
    }
    url = _build_url("deflex/fetch-execute-swap-txns")
    resp = requests.post(url, json=payload, timeout=timeout)
    resp.raise_for_status()
    parsed = resp.json()
    if not isinstance(parsed, dict):
        raise RuntimeError("Unexpected response from price indexer swap txn endpoint")
    return parsed
