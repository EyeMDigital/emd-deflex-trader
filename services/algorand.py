# algorand.py

import os
import sys
import time
import logging
from algosdk.v2client.algod import AlgodClient
from algosdk import mnemonic
from algosdk.transaction import AssetTransferTxn, PaymentTxn, wait_for_confirmation
from algosdk.error import AlgodHTTPError

# ─── 1) PRIMARY & FALLBACK URL LIST ───────────────────────────────────
PRIMARY_ALGOD_URL   = os.getenv(
    'ALGOD_URL',
    'https://mainnet-api.4160.nodely.dev'
)
FALLBACK_ALGOD_URL1 = 'https://mainnet-api.algonode.cloud'
ALGOD_URLS = [PRIMARY_ALGOD_URL, FALLBACK_ALGOD_URL1]

def get_algod_client() -> AlgodClient:
    """
    Attempt to connect to each URL in ALGOD_URLS in order.
    1) Call /health(): if we get {"status":"ok"}, return client.
    2) If /health() returns None or not OK, call status().
       If status() succeeds, treat the node as healthy and return client.
    3) If both fail (health → error/None and status → exception), log and try next URL.
    4) If all URLs fail, raise RuntimeError.
    """
    last_exc = None

    for url in ALGOD_URLS:
        try:
            client = AlgodClient('', url)

            # 1) Try /health()
            try:
                health = client.health()
            except Exception as e:
                logging.getLogger(__name__).warning(
                    f"Algod /health() threw exception at {url}: {e}"
                )
                health = None

            # 2) If /health() did not explicitly return {"status":"ok"}, attempt status()
            if isinstance(health, dict) and health.get("status") == "ok":
                logging.getLogger(__name__).info(f"Connected to Algod at {url} via /health()")
                return client

            # Otherwise, try status()
            try:
                _ = client.status()
                logging.getLogger(__name__).info(
                    f"Connected to Algod at {url} via /status() (health returned {health})"
                )
                return client
            except Exception as e_status:
                raise RuntimeError(
                    f"/health returned {health}, /status() exception: {e_status}"
                )

        except Exception as e:
            last_exc = e
            logging.getLogger(__name__).warning(
                f"Algod health check failed for {url}: {e}"
            )
            # short pause before next URL
            time.sleep(0.5)
            continue

    # If we get here, none of the URLs worked
    raise RuntimeError(f"Could not connect to any Algod endpoint (last error: {last_exc})")

# ─── 2) WALLET MNEMONIC LOOKUP (no changes needed) ────────────────────
def get_wallet_mnemonic(config: dict, address: str) -> str:
    """Return the mnemonic for either the funding or one of the trading wallets."""
    if address == config['funding_wallet']['Funding']['address']:
        return config['funding_wallet']['Funding']['mnemonic']
    for w in config['trading_wallets'].values():
        if w.get('address') == address:
            return w.get('mnemonic')
    raise ValueError(f"Unknown wallet: {address}")

# ─── 3) IS ASSET OPTED IN ───────────────────────────────────────────────
def is_asset_opted_in(address: str, asset_id: int) -> bool:
    """
    Checks if a given wallet address is opted in to the specified asset.
    Retries up to 3 times on 502/504. Returns False if it never succeeds.
    """
    for attempt in range(3):
        try:
            client = get_algod_client()
            account_info = client.account_info(address)
            for asset in account_info.get('assets', []):
                if asset.get('asset-id') == asset_id:
                    return True
            return False

        except AlgodHTTPError as e:
            text = str(e)
            if "502" in text or "504" in text:
                logging.getLogger(__name__).warning(
                    f"is_asset_opted_in({address}, {asset_id}) attempt {attempt+1}/3 got {text}, retrying…"
                )
                time.sleep(1)
                continue
            else:
                logging.getLogger(__name__).error(
                    f"is_asset_opted_in({address}, {asset_id}) unrecoverable AlgodHTTPError: {e}"
                )
                raise

        except Exception as e:
            logging.getLogger(__name__).warning(
                f"is_asset_opted_in({address}, {asset_id}) unexpected error: {e}",
                exc_info=True
            )
            return False

    logging.getLogger(__name__).error(
        f"is_asset_opted_in({address}, {asset_id}) failed after 3 attempts (502/504)."
    )
    return False

# ─── 4) OPT IN ASSET ───────────────────────────────────────────────────
def opt_in_asset(address: str, mnemonic_phrase: str, asset_id: int) -> str:
    """
    Performs an opt-in transaction for the given asset.
    Retries up to 3 times if we see 502/504. Returns txid if successful.
    """
    for attempt in range(3):
        try:
            client = get_algod_client()
            params = client.suggested_params()

            txn = AssetTransferTxn(
                sender=address,
                receiver=address,
                amt=0,
                index=asset_id,
                sp=params
            )
            private_key = mnemonic.to_private_key(mnemonic_phrase)
            signed_txn = txn.sign(private_key)

            tx_id = client.send_transaction(signed_txn)
            wait_for_confirmation(client, tx_id, 4)
            return tx_id

        except AlgodHTTPError as e:
            text = str(e)
            if "502" in text or "504" in text:
                logging.getLogger(__name__).warning(
                    f"opt_in_asset({address}, {asset_id}) attempt {attempt+1}/3 got {text}, retrying…"
                )
                time.sleep(1)
                continue
            else:
                logging.getLogger(__name__).error(
                    f"opt_in_asset unrecoverable AlgodHTTPError: {e}"
                )
                raise

        except Exception as e:
            logging.getLogger(__name__).error(
                f"opt_in_asset({address}, {asset_id}) failed unexpectedly: {e}",
                exc_info=True
            )
            raise

    raise RuntimeError(
        f"opt_in_asset({address}, {asset_id}) failed after 3 retries due to repeated 502/504."
    )

# ─── 5) OPT OUT ASSET ──────────────────────────────────────────────────
def opt_out_asset(address: str, mnemonic_phrase: str, asset_id: int) -> str:
    """
    Performs an opt-out (asset close) transaction for the given asset.
    Retries up to 3 times if we see 502/504. Returns txid if successful.
    """
    for attempt in range(3):
        try:
            client = get_algod_client()
            params = client.suggested_params()

            txn = AssetTransferTxn(
                sender=address,
                receiver=address,
                amt=0,
                index=asset_id,
                close_assets_to=address,
                sp=params
            )
            private_key = mnemonic.to_private_key(mnemonic_phrase)
            signed_txn = txn.sign(private_key)

            tx_id = client.send_transaction(signed_txn)
            wait_for_confirmation(client, tx_id, 4)
            return tx_id

        except AlgodHTTPError as e:
            text = str(e)
            if "502" in text or "504" in text:
                logging.getLogger(__name__).warning(
                    f"opt_out_asset({address}, {asset_id}) attempt {attempt+1}/3 got {text}, retrying…"
                )
                time.sleep(1)
                continue
            else:
                logging.getLogger(__name__).error(
                    f"opt_out_asset unrecoverable AlgodHTTPError: {e}"
                )
                raise

        except Exception as e:
            logging.getLogger(__name__).error(
                f"opt_out_asset({address}, {asset_id}) failed unexpectedly: {e}",
                exc_info=True
            )
            raise

    raise RuntimeError(
        f"opt_out_asset({address}, {asset_id}) failed after 3 retries due to repeated 502/504."
    )

# ─── 6) TRANSFER ALGO ──────────────────────────────────────────────────
def transfer_algo(
    sender: str,
    recipient: str,
    mnemonic_phrase: str,
    amount: float
) -> str:
    """
    Transfers ALGO between two accounts.
    Retries up to 3 times if we see 502/504. Returns txid if successful.
    """
    for attempt in range(3):
        try:
            client = get_algod_client()
            params = client.suggested_params()

            micro_amount = int(amount * 1_000_000)
            txn = PaymentTxn(
                sender=sender,
                receiver=recipient,
                amt=micro_amount,
                sp=params
            )
            private_key = mnemonic.to_private_key(mnemonic_phrase)
            signed_txn = txn.sign(private_key)

            tx_id = client.send_transaction(signed_txn)
            wait_for_confirmation(client, tx_id, 4)
            return tx_id

        except AlgodHTTPError as e:
            text = str(e)
            if "502" in text or "504" in text:
                logging.getLogger(__name__).warning(
                    f"transfer_algo({sender}→{recipient}, {amount}) attempt {attempt+1}/3 got {text}, retrying…"
                )
                time.sleep(1)
                continue
            else:
                logging.getLogger(__name__).error(
                    f"transfer_algo unrecoverable AlgodHTTPError: {e}"
                )
                raise

        except Exception as e:
            logging.getLogger(__name__).error(
                f"transfer_algo({sender}→{recipient}, {amount}) failed unexpectedly: {e}",
                exc_info=True
            )
            raise

    raise RuntimeError(
        f"transfer_algo({sender}→{recipient}, {amount}) failed after 3 retries due to repeated 502/504."
    )

# ─── 7) TRANSFER ASA ───────────────────────────────────────────────────
def transfer_asset(
    sender: str,
    recipient: str,
    mnemonic_phrase: str,
    asset_id: int,
    amount: float
) -> str:
    """
    Transfers an ASA between two accounts.
    Retries up to 3 times if we see 502/504. Returns txid if successful.
    """
    for attempt in range(3):
        try:
            client = get_algod_client()
            info = client.asset_info(asset_id)
            decimals = info['params'].get('decimals', 0)
            params = client.suggested_params()

            micro_amount = int(amount * (10 ** decimals))
            txn = AssetTransferTxn(
                sender=sender,
                receiver=recipient,
                amt=micro_amount,
                index=asset_id,
                sp=params
            )
            private_key = mnemonic.to_private_key(mnemonic_phrase)
            signed_txn = txn.sign(private_key)

            tx_id = client.send_transaction(signed_txn)
            wait_for_confirmation(client, tx_id, 4)
            return tx_id

        except AlgodHTTPError as e:
            text = str(e)
            if "502" in text or "504" in text:
                logging.getLogger(__name__).warning(
                    f"transfer_asset({sender}→{recipient}, ASA={asset_id}, {amount}) "
                    f"attempt {attempt+1}/3 got {text}, retrying…"
                )
                time.sleep(1)
                continue
            else:
                logging.getLogger(__name__).error(
                    f"transfer_asset unrecoverable AlgodHTTPError: {e}"
                )
                raise

        except Exception as e:
            logging.getLogger(__name__).error(
                f"transfer_asset({sender}→{recipient}, ASA={asset_id}, {amount}) "
                f"failed unexpectedly: {e}",
                exc_info=True
            )
            raise

    raise RuntimeError(
        f"transfer_asset({sender}→{recipient}, ASA={asset_id}, {amount}) "
        f"failed after 3 retries due to repeated 502/504."
    )

# ─── 8) GET ASSET BALANCE ──────────────────────────────────────────────
def get_asset_balance(address: str, asset_id: int) -> int:
    """
    Returns the balance (in micro-units) of asset_id for address.
    If asset_id == 0, returns Algo balance. Otherwise returns ASA balance.
    Retries up to 3 times on 502/504. Returns 0 if still failing.
    """
    for attempt in range(3):
        try:
            client = get_algod_client()
            account_info = client.account_info(address)

            if asset_id == 0:
                # Native ALGO
                return account_info.get("amount", 0)

            # ASA: find it in the "assets" list
            for asset in account_info.get("assets", []):
                if asset.get("asset-id") == asset_id:
                    return asset.get("amount", 0)

            # Not found → return 0
            return 0

        except AlgodHTTPError as e:
            text = str(e)
            if "502" in text or "504" in text:
                logging.getLogger(__name__).warning(
                    f"get_asset_balance({address}, {asset_id}) attempt {attempt+1}/3 got {text}, retrying…"
                )
                time.sleep(1)
                continue
            else:
                logging.getLogger(__name__).error(
                    f"get_asset_balance unrecoverable AlgodHTTPError: {e}"
                )
                return 0

        except Exception as e:
            logging.getLogger(__name__).error(
                f"get_asset_balance({address}, {asset_id}) unexpected error: {e}",
                exc_info=True
            )
            return 0

    logging.getLogger(__name__).error(
        f"get_asset_balance({address}, {asset_id}) failed after 3 retries (502/504)."
    )
    return 0
