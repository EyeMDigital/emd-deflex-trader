# views/defi.py

import json
from base64 import b64decode

import requests
from flask import Blueprint, render_template, request, jsonify

from services import deflex as deflex_api
from services.wallets import get_funding_wallet
from services.algorand import get_algod_client, is_asset_opted_in, opt_in_asset
from services.price_indexer_client import get_supported_assets, get_price_values
from utils import fetch_assets, fetch_asset_metadata_from_vestige

defi_blueprint = Blueprint(
    'defi',
    __name__,
    template_folder='templates',  # points to RESOURCE_PATH/templates
    static_folder='static'        # points to RESOURCE_PATH/static
)

@defi_blueprint.route('/')
def defi():
    """
    Renders the DeFi “Asset Search” page.
    """
    return render_template('defi.html')


@defi_blueprint.route('/search_assets')
def search_assets():
    """
    Proxy endpoint that calls Vestige’s /assets/search?…
    Expects a query-string parameter “q” (the user’s input).
    Returns the “results” array (or [] on error).
    """
    query = request.args.get('q', '').strip()
    if not query:
        return jsonify([])

    vestige_url = "https://api.vestigelabs.org/assets/search"
    params = {
        "query": query,
        "network_id": 0,
        "denominating_asset_id": 31566704,  # USDC ID
        "limit": 50,
        "offset": 0,
        "order_dir": "desc"
    }

    try:
        resp = requests.get(vestige_url, params=params, timeout=5)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        return jsonify({"error": "Vestige API error", "details": str(e)}), 502

    results = data.get("results", [])
    return jsonify(results)


def _extract_icon(metadata):
    if not isinstance(metadata, dict):
        return None
    candidates = (
        "image_url",
        "image",
        "icon_url",
        "icon",
        "logo",
        "logo_url",
        "logoUri",
    )
    for key in candidates:
        value = metadata.get(key)
        if isinstance(value, str) and value:
            return value
        if isinstance(value, dict):
            for sub_key in ("url", "src", "image", "svg"):
                nested = value.get(sub_key)
                if isinstance(nested, str) and nested:
                    return nested
    return None


def _safe_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _is_nft(raw_decimals: int, total_supply: int, meta: dict, micro_amount: int, ticker: str) -> bool:
    """Heuristic NFT detection.
    Any of these conditions qualifies:
      1. Explicit metadata flag (is_nft / nft)
      2. Single supply & zero raw decimals
      3. Zero raw decimals & micro_amount == 1
      4. Numeric‐only ticker with zero raw decimals and supply <= 1
    """
    if isinstance(meta, dict):
        if meta.get('is_nft') is True or meta.get('nft') is True:
            return True
    if raw_decimals == 0:
        if total_supply == 1:
            return True
        if micro_amount == 1:
            return True
        if ticker and ticker.isdigit() and total_supply <= 1:
            return True
    return False


def _is_lp(meta: dict, name: str, ticker: str) -> bool:
    """Detect common LP / pool tokens via flags or naming patterns."""
    text_parts = [name, ticker]
    if isinstance(meta, dict):
        text_parts.extend([
            meta.get('name'), meta.get('ticker'), meta.get('symbol'), meta.get('unit_name'),
            meta.get('project_name'), meta.get('collection_name')
        ])
        if any(meta.get(k) is True for k in ['is_lp', 'is_pool', 'pool', 'liquidity_pool']):
            return True
    combined = ' '.join([str(p).upper() for p in text_parts if p])
    if not combined:
        return False
    patterns = [
        ' LP ', 'LP-', '-LP', ' POOL ', 'TMPOOL', 'TINYMAN', 'PACT LP', 'PACT ',
        'ALGOFI', 'HUMBLE', 'FOLKS AMM', 'COMETA', 'V2 POOL', 'POOL TOKEN'
    ]
    return any(p in combined for p in patterns)


@defi_blueprint.route('/wallet_holdings')
def wallet_holdings():
    try:
        address, _ = get_funding_wallet()
    except KeyError:
        return jsonify({"wallet": None, "assets": []})

    try:
        wallet_data = fetch_assets(address)
    except Exception:
        return jsonify({"wallet": address, "assets": []})

    assets_raw = wallet_data.get("assets", [])
    asset_ids = [
        _safe_int(asset.get("asset-id"))
        for asset in assets_raw
        if asset.get("asset-id") is not None
    ]

    metadata_raw = fetch_asset_metadata_from_vestige(asset_ids)
    metadata = {
        _safe_int(key): value
        for key, value in metadata_raw.items()
    }

    try:
        supported_assets = get_supported_assets()
    except Exception:
        supported_assets = {}

    try:
        price_map = get_price_values()
    except Exception:
        price_map = {}

    id_to_symbol = {
        int(info.get("id")): symbol.upper()
        for symbol, info in supported_assets.items()
        if isinstance(info, dict) and info.get("id") is not None
    }

    holdings = []

    algo_info = wallet_data.get("algo", {})
    try:
        algo_available = float(algo_info.get("available", algo_info.get("total", 0)))
    except (TypeError, ValueError):
        algo_available = 0.0
    algo_amount_micro = int(round(algo_available * 1_000_000))
    algo_price = price_map.get("ALGO")
    holdings.append({
        "id": 0,
        "name": "Algorand",
        "ticker": "ALGO",
        "decimals": 6,
        "amount_micro": algo_amount_micro,
        "amount": algo_available,
        "usd_value": (algo_available * algo_price) if algo_price else None,
        "price": algo_price,
        "icon_url": metadata.get(0, {}).get("image") if isinstance(metadata.get(0), dict) else None,
        "is_verified": True,
    })

    for asset in assets_raw:
        asset_id = _safe_int(asset.get("asset-id"))
        if asset_id == 0:
            continue
        micro_amount = _safe_int(asset.get("amount"))
        raw_decimals = _safe_int(asset.get("decimals"), 0)
        meta = metadata.get(asset_id, {})
        if isinstance(meta, dict):
            name = meta.get("name") or meta.get("project_name") or meta.get("collection_name") or f"Asset {asset_id}"
            ticker = meta.get("ticker") or meta.get("symbol") or name
            icon_url = _extract_icon(meta)
            is_verified = bool(meta.get("is_verified") or meta.get("verified"))
            total_supply = _safe_int(meta.get("total_supply") or meta.get("circulating") or meta.get("supply") or 0)
        else:
            name = f"Asset {asset_id}"
            ticker = name
            icon_url = None
            is_verified = False
            total_supply = 0

        # Filter NFTs & LPs before decimals normalization
        if _is_nft(raw_decimals, total_supply, meta, micro_amount, ticker):
            continue
        if _is_lp(meta, name, ticker):
            continue

        # Normalize decimals for remaining tokens
        decimals = raw_decimals if raw_decimals > 0 else _safe_int(meta.get("decimals") if isinstance(meta, dict) else 6, 6)
        decimals = decimals if decimals > 0 else 6

        amount_units = micro_amount / (10 ** decimals)
        symbol = id_to_symbol.get(asset_id) or (ticker or name).upper()
        price = price_map.get(symbol.upper())
        usd_value = (amount_units * price) if price else None

        holdings.append({
            "id": asset_id,
            "name": name,
            "ticker": ticker,
            "decimals": decimals,
            "amount_micro": micro_amount,
            "amount": amount_units,
            "usd_value": usd_value,
            "price": price,
            "icon_url": icon_url,
            "is_verified": is_verified,
        })

    holdings_sorted = sorted(
        holdings,
        key=lambda item: item.get("usd_value") or 0,
        reverse=True,
    )

    return jsonify({
        "wallet": address,
        "assets": holdings_sorted,
    })


@defi_blueprint.route('/get_deflex_quote')
def get_deflex_quote():
    """
    Expects query params:
      - from_id  (int): ASA ID of the asset you are spending
      - to_id    (int): ASA ID of the asset you want to receive
      - amount   (int): micro‐amount (integer) of the 'from' asset
    - mode     (str): "fixed_input" or "fixed_output"
    Returns:
      - JSON with quoteAmount, priceImpact, microAlgoTxnsFee, and paths (swap hops)
    """
    # 1) Validate query parameters
    try:
        from_id = int(request.args.get('from_id'))
        to_id   = int(request.args.get('to_id'))
        amount  = int(request.args.get('amount'))
        mode    = request.args.get('mode')  # "fixed_input" or "fixed_output"
        if mode not in ("fixed_input", "fixed_output"):
            raise ValueError("Invalid mode")
    except Exception:
        return jsonify({"error": "Bad or missing query parameters."}), 400

    try:
        # 2) Call Deflex fetchQuote
        qtype = "fixed-input" if mode == "fixed_input" else "fixed-output"
        quote = deflex_api.fetch_quote(
            from_asa=from_id,
            to_asa=to_id,
            amount=amount,
            quote_type=qtype,
        )

        # 3) Extract paths from txnPayload; handle string or dict variants
        payload_obj = quote.get("txnPayload", {})
        if isinstance(payload_obj, str):
            try:
                payload_obj = json.loads(payload_obj)
            except Exception:
                payload_obj = {}

        paths = []
        if isinstance(payload_obj, dict):
            data_field = payload_obj.get("data")
            if isinstance(data_field, str):
                try:
                    data_json = json.loads(data_field)
                    paths = data_json.get("paths", [])
                except Exception:
                    paths = []
            elif isinstance(data_field, dict):
                paths = data_field.get("paths", [])

        return jsonify({
            "quote":            quote.get("quote"),
            "priceImpact":      quote.get("userPriceImpact"),
            "usdIn":            quote.get("usdIn"),
            "usdOut":           quote.get("usdOut"),
            "requiredAppOptIns": quote.get("requiredAppOptIns", []),
            "paths":            paths,
            "raw":              quote,
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@defi_blueprint.route('/execute_swap', methods=['POST'])
def execute_swap():
    """
    Execute a swap via Deflex using the funding wallet.
    Body JSON:
    {
      from_id: int,
      to_id: int,
      amount: float,              # whole units
      mode: 'fixed_input'|'fixed_output',
      slippage: float             # percent, e.g. 0.5
    }
    Returns { txId, received, sent, from_id, to_id }
    """
    try:
        data = request.get_json(force=True)
        from_id = int(data.get('from_id'))
        to_id   = int(data.get('to_id'))
        amount  = float(data.get('amount'))
        mode    = data.get('mode')
        slippage = float(data.get('slippage', 0.5))
        if mode not in ("fixed_input", "fixed_output"):
            return jsonify({"error": "Invalid mode"}), 400

        address, mnem = get_funding_wallet()

        # Determine decimals for conversion
        algod = get_algod_client()
        def _decimals(asset_id: int) -> int:
            if asset_id == 0:
                return 6
            try:
                info = algod.asset_info(asset_id)
                return int(info['params'].get('decimals', 6))
            except Exception:
                return 6

        if mode == "fixed_input":
            micro_amount = int(round(amount * (10 ** _decimals(from_id))))
            qtype = "fixed-input"
        else:
            micro_amount = int(round(amount * (10 ** _decimals(to_id))))
            qtype = "fixed-output"

        # Ensure opt-in for output asset if ASA (non-ALGO)
        output_id = to_id
        if output_id != 0 and not is_asset_opted_in(address, output_id):
            opt_in_asset(address, mnem, output_id)

        # Fetch quote and transactions
        quote = deflex_api.fetch_quote(
            from_asa=from_id,
            to_asa=to_id,
            amount=micro_amount,
            quote_type=qtype,
            address=address,
        )
        txns = deflex_api.fetch_swap_transactions(quote=quote, address=address, slippage=slippage)
        txid = deflex_api.execute_swap_group(txns, signer_mnemonic=mnem)

        return jsonify({
            "txId": txid,
            "from_id": from_id,
            "to_id": to_id,
            "amount": amount,
            "mode": mode,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500
