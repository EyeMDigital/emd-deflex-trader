# services/resilient_algod.py

import logging
import time
from algosdk.v2client.algod import AlgodClient
from algosdk.error import AlgodHTTPError

PRIMARY_ALGOD_URL   = "https://mainnet-api.algonode.cloud"
FALLBACK_ALGOD_URL1 = "https://mainnet-api.4160.nodely.dev"
# (Add additional fallback URLs here if desired.)

class ResilientAlgodClient:
    """
    A wrapper around AlgodClient that:
      1) On init, tests each URL’s /health(), and if that returns None or {"status":"error"},
         falls back to calling status(). If both fail, raises.
      2) On any AlgodHTTPError containing “502” or “504”, automatically switches to the next URL and retries once.
      3) Non-502/504 HTTP errors (e.g. 400/404) are propagated immediately.
    """

    def __init__(self):
        self._urls = [PRIMARY_ALGOD_URL, FALLBACK_ALGOD_URL1]
        self._current_index = 0
        self.current_url = self._urls[self._current_index]
        self.client = AlgodClient("", self.current_url)
        self._ensure_healthy()

    def _ensure_healthy(self):
        """
        Verify that self.client is usable. We first call health().
        If health() is None or not {"status":"ok"}, we then try status().
        If status() also fails, we raise RuntimeError.
        """
        # 1) Try /health endpoint
        try:
            health = self.client.health()
        except Exception as e:
            logging.getLogger(__name__).warning(
                f"Algod /health() threw exception at {self.current_url}: {e}"
            )
            health = None

        # 2) If /health() did not return {"status":"ok"}, attempt status()
        if not (isinstance(health, dict) and health.get("status") == "ok"):
            try:
                status_info = self.client.status()
                # If status() succeeds (no exception), we treat the node as healthy.
                logging.getLogger(__name__).info(
                    f"Algod /health() was not OK at {self.current_url}, but /status() succeeded."
                )
                return
            except Exception as e:
                raise RuntimeError(
                    f"Algod health‐check failed at {self.current_url}: "
                    f"/health returned {health}, /status() exception: {e}"
                )

    def _make_client(self, url: str) -> None:
        """
        Rebuild self.client using the given URL. Update self.current_url accordingly,
        then call _ensure_healthy() on the new client.
        """
        self.current_url = url
        self.client = AlgodClient("", url)
        self._ensure_healthy()

    def _switch_to_next(self):
        """
        Move to the next URL in our list. If we exhaust all URLs, raise RuntimeError.
        """
        self._current_index += 1
        if self._current_index >= len(self._urls):
            raise RuntimeError("All Algod endpoints are unreachable.")
        next_url = self._urls[self._current_index]
        logging.getLogger(__name__).warning(
            f"Switching Algod client to fallback URL: {next_url}"
        )
        self._make_client(next_url)

    def _maybe_failover_and_retry(self, func_name: str, *args, **kwargs):
        """
        Call `self.client.<func_name>(*args, **kwargs)`. If we catch a 502/504,
        switch to the next URL (once) and retry exactly one more time. Otherwise, propagate.
        """
        try:
            func = getattr(self.client, func_name)
            return func(*args, **kwargs)

        except AlgodHTTPError as e:
            text = str(e)
            # 502 or 504 → try failover
            if "502" in text or "504" in text:
                logging.getLogger(__name__).warning(
                    f"AlgodHTTPError ({text}) on {self.current_url}. Trying failover…"
                )
                try:
                    self._switch_to_next()
                    func = getattr(self.client, func_name)
                    return func(*args, **kwargs)
                except Exception as second_exc:
                    logging.getLogger(__name__).error(
                        f"Fallback Algod also failed at {self.current_url}: {second_exc}"
                    )
                    # Raise the fallback’s exception (chained from the original)
                    raise second_exc from e
            else:
                # Some non‐502/504 HTTP error (400/404/etc.) → propagate immediately
                raise

    #
    # Wrap whatever AlgodClient methods your app uses. Each one goes through _maybe_failover_and_retry.
    #

    def account_info(self, address: str):
        return self._maybe_failover_and_retry("account_info", address)

    def pending_transaction_info(self, txid: str):
        return self._maybe_failover_and_retry("pending_transaction_info", txid)

    def send_raw_transaction(self, signed_txn_bytes: bytes):
        return self._maybe_failover_and_retry("send_raw_transaction", signed_txn_bytes)

    def suggested_params(self):
        return self._maybe_failover_and_retry("suggested_params")

    def asset_info(self, asset_id: int):
        return self._maybe_failover_and_retry("asset_info", asset_id)

    # If you need other methods (e.g. status, ledger_supply), wrap them here:
    # def status(self):
    #     return self._maybe_failover_and_retry("status")
