# updater.py

import logging
import os
import threading
import time
import requests
import asyncio

from services.resilient_algod import ResilientAlgodClient
from services.pricing import PriceUpdater
from services.storage import JsonStore
from services.price_indexer_client import get_supported_assets, get_price_values
from utils import DATA_PATH

TRADE_HISTORY_FILE   = os.path.join(DATA_PATH, 'trade_history.json')
LATEST_URL           = "https://raw.githubusercontent.com/EyeMDigital/EMD_Trader_Updates/main/latest.json"
CHECK_SECONDS        = 24 * 60 * 60  # Daily

# ─── JSON Stores ────────────────────────────────────────────
balances_store       = JsonStore('wallet_balances.json',    default={})
trading_status_store = JsonStore('trading_status.json',     default={})
settings_store       = JsonStore('autotrade_settings.json', default={})
trade_history_store  = JsonStore(TRADE_HISTORY_FILE,         default=[])
update_store         = JsonStore("update_available.json",    default=None)

# ─── “Check‐for‐update” thread (unchanged) ──────────────────
def check_for_update():
    try:
        resp = requests.get(LATEST_URL, timeout=5)
        resp.raise_for_status()
        data = resp.json()
        existing = update_store.read() or {}
        existing_version = existing.get("version")
        if data.get("version") != existing_version:
            update_store.write(data)
    except Exception as e:
        logging.getLogger(__name__).debug(f"Update check failed: {e}")

def update_loop():
    check_for_update()
    while True:
        time.sleep(CHECK_SECONDS)
        check_for_update()

def start_update_checker():
    thread = threading.Thread(target=update_loop, daemon=True)
    thread.start()


# ─── BUILD A ResilientAlgodClient ONCE AT STARTUP ────────────
def get_resilient_client():
    # If you ever need to re-create it, just call ResilientAlgodClient()
    return ResilientAlgodClient()

# Instantiate ONE copy of ResilientAlgodClient here:
algod_client_wrapper = get_resilient_client()

# ─── INSTANTIATE PriceUpdater (using our resilient client) ────
# Assume PriceUpdater’s __init__ signature is something like:
# PriceUpdater(algod_client, assets, balances_store, status_store, settings_store)
updater = PriceUpdater(
    algod_client=algod_client_wrapper,
    asset_provider=get_supported_assets,
    price_provider=get_price_values,
    balances_store=balances_store,
    status_store=trading_status_store,
    settings_store=settings_store,
    trade_history_store=trade_history_store  # if you need it
)

# ─── WRAP THE ENTIRE run() IN A “FOREVER‐RETRY” LOOP ─────────
def _start_price_updater_forever():
    """
    This function will never exit (barring sys.exit). Any exception inside
    updater.run() is caught, logged, and after a short sleep we retry from scratch.
    We also re‐create the Algod client each time, so if primary comes back alive,
    we’ll automatically pick it on the next iteration.
    """
    while True:
        try:
            # If your PriceUpdater stores state internally (e.g. “last traded price”),
            # you might need to preserve that between restarts. Otherwise, re-instantiating
            # a fresh ResilientAlgodClient is fine.
            updater.algod_client = get_resilient_client()
            logging.getLogger(__name__).info("PriceUpdater starting a fresh run() …")
            asyncio.run(updater.run())
            # If run() ever returns normally, that probably means you shut it down on purpose.
            # We break out to end this thread:
            logging.getLogger(__name__).info("PriceUpdater.run() returned normally—thread exiting.")
            break

        except Exception as e:
            logging.getLogger(__name__).error(
                f"PriceUpdater.run() crashed: {e}\nTraceback:", exc_info=True
            )
            # Wait a few seconds before attempting a brand‐new run() cycle
            time.sleep(5)
            logging.getLogger(__name__).info("Restarting PriceUpdater.run() …")
            continue


# ─── ON IMPORT, LAUNCH BOTH THREADS ─────────────────────────
threading.Thread(target=_start_price_updater_forever, daemon=True).start()
threading.Thread(target=start_update_checker,         daemon=True).start()
