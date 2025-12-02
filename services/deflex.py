import base64
import time
from typing import Any, Dict, Optional, Tuple

import requests
from algosdk import encoding as algo_encoding
from algosdk import mnemonic as algo_mnemonic
from algosdk.v2client.algod import AlgodClient

from services.algorand import PRIMARY_ALGOD_URL, get_algod_client
from services.price_indexer_client import deflex_fetch_quote, deflex_fetch_swap_transactions


def fetch_quote(
    from_asa: int,
    to_asa: int,
    amount: int,
    quote_type: str = "fixed-input",
    address: Optional[str] = None,
    opt_in: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Proxy Deflex GET /fetchQuote through the price indexer.
    quote_type: 'fixed-input' or 'fixed-output'
    amount: base units (micro for 6-decimal assets)
    Returns parsed JSON dict.
    """
    last_exc: Optional[Exception] = None
    for attempt in range(3):
        try:
            return deflex_fetch_quote(
                from_asa=from_asa,
                to_asa=to_asa,
                amount=amount,
                quote_type=quote_type,
                address=address,
                opt_in=opt_in,
            )
        except Exception as exc:  # pragma: no cover - network failure path
            last_exc = exc
            time.sleep(2 ** attempt)
    raise RuntimeError(f"Deflex fetchQuote via price indexer failed: {last_exc}")


def fetch_swap_transactions(
    quote: Dict[str, Any],
    address: str,
    slippage: float = 1.0,
) -> Dict[str, Any]:
    """
    Call Deflex POST /fetchExecuteSwapTxns to get executable transactions.
    Returns parsed JSON dict with 'txns' list.
    """
    last_exc: Optional[Exception] = None
    for attempt in range(3):
        try:
            return deflex_fetch_swap_transactions(
                quote=quote,
                address=address,
                slippage=slippage,
            )
        except Exception as exc:  # pragma: no cover - network failure path
            last_exc = exc
            time.sleep(2 ** attempt)
    raise RuntimeError(f"Deflex fetchExecuteSwapTxns via price indexer failed: {last_exc}")


def execute_swap_group(
    txns_response: Dict[str, Any],
    signer_mnemonic: str,
) -> str:
    """
    Sign and submit a Deflex transaction group. Returns txid of the first txn.
    """
    algod = get_algod_client()
    pk = algo_mnemonic.to_private_key(signer_mnemonic)

    signed_blobs: list[bytes] = []
    for txn in txns_response.get("txns", []):
        lsig_blob = txn.get("logicSigBlob")
        if lsig_blob not in (None, False):
            # Prefer 'signature' when provided (pre-signed logic-sig blob)
            sig_b64 = txn.get("signature")
            if isinstance(sig_b64, str):
                signed_blobs.append(base64.b64decode(sig_b64))
                continue
            if isinstance(lsig_blob, str):
                signed_blobs.append(base64.b64decode(lsig_blob))
                continue
            elif isinstance(lsig_blob, dict):
                # Case 1: blob provided as base64 in nested field
                for k in ("blob", "data", "lsig", "bytes", "b64"):
                    v = lsig_blob.get(k)
                    if isinstance(v, str):
                        signed_blobs.append(base64.b64decode(v))
                        break
                else:
                    # Case 2: numeric-keyed byte-array object {"0": int, "1": int, ...}
                    if all(isinstance(k, str) and k.isdigit() for k in lsig_blob.keys()):
                        try:
                            length = len(lsig_blob)
                            arr = bytearray(length)
                            for i in range(length):
                                arr[i] = int(lsig_blob[str(i)])
                            signed_blobs.append(bytes(arr))
                            continue
                        except Exception:
                            pass
                    raise RuntimeError("Unexpected logicSigBlob format")
                continue
            else:
                raise RuntimeError("Unexpected logicSigBlob type")

        data_b64 = txn.get("data")
        if not data_b64:
            raise RuntimeError("Missing txn data in Deflex response")
        # algosdk.encoding.msgpack_decode expects a base64 string
        unsigned_txn = algo_encoding.msgpack_decode(data_b64)
        signed = unsigned_txn.sign(pk)
        # msgpack_encode returns base64 str; convert to raw bytes for submission
        signed_blobs.append(base64.b64decode(algo_encoding.msgpack_encode(signed)))

    # Submit as a single concatenated bytes blob for the group
    group_bytes = b"".join(signed_blobs)
    try:
        txid = algod.send_raw_transaction(group_bytes)
        return txid
    except Exception:
        # Fallback to direct REST call to avoid SDK encoding quirks
        url = PRIMARY_ALGOD_URL.rstrip("/") + "/v2/transactions"
        headers = {"Content-Type": "application/x-binary"}
        r = requests.post(url, headers=headers, data=group_bytes, timeout=30)
        r.raise_for_status()
        j = r.json()
        return j.get("txId") or j.get("txid") or ""


def get_fixed_output_quote(
    pay_asset: str,
    output_asset_id: int,
    output_amount_whole: float,
    from_address: Optional[str] = None,
) -> Tuple[float, str]:
    """
    Convenience wrapper to fetch a fixed-output quote via Deflex.
    Returns (cost_in_whole_units, cost_asset_name).
    """
    pay_id = 0 if pay_asset == "ALGO" else 31566704

    # Estimate decimals for output asset; rely on 6 by default
    # Caller should pass whole units; convert to base by querying Algod for decimals
    algod = get_algod_client()
    decimals = 6
    try:
        if output_asset_id == 0:
            decimals = 6
        else:
            info = algod.asset_info(output_asset_id)
            decimals = int(info["params"].get("decimals", 6))
    except Exception:
        pass

    output_amount_base = int(round(output_amount_whole * (10 ** decimals)))

    quote = fetch_quote(
        from_asa=pay_id,
        to_asa=output_asset_id,
        amount=output_amount_base,
        quote_type="fixed-output",
        address=from_address,
    )

    # For fixed-output, API returns 'quote' as input asset in base units
    cost_micro = int(quote.get("quote", 0) or 0)
    cost_whole = cost_micro / 1e6  # ALGO/USDC both 6 decimals
    return cost_whole, pay_asset


def execute_fixed_output_swap(
    funding_mnemonic: str,
    pay_asset: str,
    output_asset_id: int,
    output_amount_whole: float,
    slippage: float = 1.0,
) -> Tuple[str, float, str]:
    """
    Build and execute a fixed-output swap via Deflex.
    Returns (txid, actual_cost_in_whole_units, cost_asset_name).
    """
    pk_addr = algo_mnemonic.to_public_key(funding_mnemonic)
    pay_id = 0 if pay_asset == "ALGO" else 31566704

    algod = get_algod_client()
    decimals = 6
    try:
        if output_asset_id == 0:
            decimals = 6
        else:
            info = algod.asset_info(output_asset_id)
            decimals = int(info["params"].get("decimals", 6))
    except Exception:
        pass

    output_amount_base = int(round(output_amount_whole * (10 ** decimals)))

    quote = fetch_quote(
        from_asa=pay_id,
        to_asa=output_asset_id,
        amount=output_amount_base,
        quote_type="fixed-output",
        address=pk_addr,
    )

    txns = fetch_swap_transactions(quote=quote, address=pk_addr, slippage=slippage)
    txid = execute_swap_group(txns, signer_mnemonic=funding_mnemonic)

    actual_cost_whole = (int(quote.get("quote", 0) or 0)) / 1e6
    return txid, actual_cost_whole, pay_asset
