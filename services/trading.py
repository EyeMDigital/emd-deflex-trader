# services/trading.py
import os, sys
from utils import DATA_PATH
from datetime import datetime, timezone
from algosdk.v2client.algod import AlgodClient
from algosdk import mnemonic

from services.constants import USDC_ID
from services.price_indexer_client import get_asset
from services.algorand import (
    get_algod_client,
    get_asset_balance,
    is_asset_opted_in,
    opt_in_asset,
    transfer_asset
)
from services.wallets import get_trading_wallet
from services.updater import settings_store, trade_history_store
from services import deflex as deflex_api

 


# Initialize Algod client
algod: AlgodClient = get_algod_client()


def log_trade(
    wallet_name: str,
    action: str,
    asset_name: str,
    from_amount: float,
    to_amount: float,
    price: float,
    tx_id: str,
):
    """
    Record a completed swap in the trade history JSON.
    Only logs when a valid tx_id is returned.
    """
    if not tx_id:
        return

    # ISO-format timestamp
    timestamp = datetime.now(timezone.utc).isoformat()

    # Decide symbol, verb, and which qty goes where
    action_up = action.upper()
    if action_up == "BUY":
        symbol    = "💵"
        verb      = "Bought"
        asset_qty = to_amount    # ASA received
        usdc_qty  = from_amount  # USDC spent
    else:
        symbol    = "🚀"
        verb      = "Sold"
        asset_qty = from_amount  # ASA sold
        usdc_qty  = to_amount    # USDC received

    # Build a correct, human-readable description
    description = (
        f"{symbol} {wallet_name} "
        f"{verb} {asset_qty:.6f} {asset_name.upper()} "
        f"for {usdc_qty:.6f} USDC"
    )

    entry = {
        "timestamp":   timestamp,
        "wallet":      wallet_name,
        "action":      action_up,
        "asset":       asset_name.upper(),
        "from_amount": from_amount,
        "to_amount":   to_amount,
        "price":       price,
        "tx_id":       tx_id,
        "description": description,
    }

    logs = trade_history_store.read()
    logs.append(entry)
    trade_history_store.write(logs)



def execute_swap(wallet_name: str, asset_name: str, action: str) -> str:
    """
    1) Look up the trading wallet credentials.
    2) Determine the asset ID from settings or parameter.
    3) Ensure opt-in for USDC and the target ASA.
    4) Fetch a FIXED_INPUT quote and build the transactions.
    5) Sign, submit, and then log the swap only if a tx_id is returned.
    """
    # 1) Wallet
    address, mnem_phrase = get_trading_wallet(wallet_name)
    # Guard: ensure mnemonic is 25 words to avoid WrongMnemonicLengthError
    try:
        words = [w for w in (mnem_phrase or '').strip().split() if w]
        if len(words) != 25:
            # Do not attempt swap with invalid mnemonic
            return None
    except Exception:
        return None

    # 2) Asset configuration
    settings   = settings_store.read().get(wallet_name, {})
    conf_asset = settings.get("asset", asset_name).upper()
    try:
        slippage_pct = float(settings.get("slippage_pct", 0.10))
    except (TypeError, ValueError):
        slippage_pct = 0.10
    if slippage_pct <= 0:
        slippage_pct = 0.10
    if slippage_pct > 10:
        slippage_pct = 10.0
    try:
        asset_info = get_asset(conf_asset)
    except KeyError as exc:
        raise ValueError(f"Unknown asset: {conf_asset}") from exc

    asset_id = int(asset_info["id"])
    asset_decimals = int(asset_info.get("decimals", 6))

    # 3) Ensure opt-in for both USDC and the trading asset
    for a_id in (USDC_ID, asset_id):
        if not is_asset_opted_in(address, a_id):
            opt_in_asset(address, mnem_phrase, a_id)

    # 4) Build quote (Deflex)
    action_upper = action.upper()
    from_asset = USDC_ID   if action_upper == "BUY"  else asset_id
    to_asset   = asset_id  if action_upper == "BUY"  else USDC_ID
    amount_micro = get_asset_balance(address, from_asset)
    if amount_micro <= 0:
        return None  # Nothing available to trade

    quote = deflex_api.fetch_quote(
        from_asa=from_asset,
        to_asa=to_asset,
        amount=amount_micro,
        quote_type="fixed-input",
        address=address,
    )
    to_amount_micro = int(quote.get("quote", 0) or 0)
    from_decimals = 6 if from_asset == USDC_ID else asset_decimals
    to_decimals = asset_decimals if to_asset == asset_id else 6
    from_amount = amount_micro / (10 ** from_decimals)
    to_amount = to_amount_micro / (10 ** to_decimals)
    if action_upper == "BUY":
        price = (from_amount / to_amount) if to_amount else 0
    else:
        price = (to_amount / from_amount) if from_amount else 0

    # 5) Fetch swap txns, sign, and send
    txns = deflex_api.fetch_swap_transactions(
        quote=quote,
        address=address,
        slippage=slippage_pct,
    )
    tx_id = deflex_api.execute_swap_group(txns, signer_mnemonic=mnem_phrase)

    # 6) Log if successful
    log_trade(
        wallet_name,
        action_upper,
        conf_asset,
        from_amount,
        to_amount,
        price,
        tx_id,
    )
    return tx_id
