import asyncio
import logging
from typing import Any, Callable, Dict

from services.storage import JsonStore
from services.resilient_algod import ResilientAlgodClient

logger = logging.getLogger(__name__)



class PriceUpdater:
    """
    Periodically fetches asset prices from the price indexer,
    updates wallet value caches, and triggers trade actions based
    on configured buy/sell thresholds.
    """

    def __init__(
        self,
        algod_client: ResilientAlgodClient,
        asset_provider: Callable[[], Dict[str, Dict[str, Any]]],
        price_provider: Callable[[], Dict[str, float]],
        balances_store: JsonStore,
        status_store: JsonStore,
        settings_store: JsonStore,
        trade_history_store: JsonStore
    ):
        # Blockchain client
        self.algod_client    = algod_client

        # Asset definitions: name -> {"id": int, ...}
        self.asset_provider  = asset_provider
        self.price_provider  = price_provider
        self.assets: Dict[str, Dict[str, Any]] = {}

        # Stores for shared data
        self.balances_store  = balances_store
        self.status_store    = status_store
        self.settings_store  = settings_store
        
        # In-memory cache of latest quotes (name.lower() -> price)
        self.latest_prices: Dict[str, float] = {}

    async def run(self, interval: int = 25):
        """
        Main loop: fetch prices, update caches, and execute trades.
        """
        loop = asyncio.get_event_loop()
        while True:
            # 1) Load current status & settings
            trading_status = self.status_store.read()
            trade_settings = self.settings_store.read()

            # 2) Refresh supported assets from the indexer when needed
            try:
                assets = await loop.run_in_executor(None, self.asset_provider)
                if assets:
                    self.assets = assets
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("PriceUpdater failed to load supported assets: %s", exc)

            if not self.assets:
                logger.debug("No supported assets available; skipping price cycle")
                await asyncio.sleep(interval)
                continue

            # 3) Fetch the latest price values from the indexer
            try:
                price_map = await loop.run_in_executor(None, self.price_provider)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("PriceUpdater failed to load price data: %s", exc)
                await asyncio.sleep(interval)
                continue

            self.latest_prices = {
                symbol.lower(): price
                for symbol, price in price_map.items()
                if price is not None
            }

            # 4) Recompute wallet values
            self._update_wallet_values()

            # 5) Check thresholds & trigger trades
            for wallet, cfg in trade_settings.items():
                if not trading_status.get(wallet):
                    continue
                asset_symbol = cfg.get("asset")
                if not asset_symbol:
                    continue
                asset_name = asset_symbol.lower()
                price = self.latest_prices.get(asset_name)
                if price is None:
                    continue

                buy_price  = float(cfg.get("buy_price", 0))
                sell_price = float(cfg.get("sell_price", 0))

                if price <= buy_price:
                    self._execute_swap(wallet, asset_name, action="BUY")
                elif price >= sell_price:
                    self._execute_swap(wallet, asset_name, action="SELL")

            await asyncio.sleep(interval)

    def _update_wallet_values(self):
        """
        Read wallet balances, revalue them using latest_prices,
        and write them back to balances_store.
        """
        balances = self.balances_store.read()
        for wallet, data in balances.items():
            total_usdc = 0.0
            # data: {asset: amount_micro, ...}
            for asset, micro_amount in data.items():
                if asset == "total_usdc":
                    continue
                price = self.latest_prices.get(asset.lower())
                if price is None:
                    continue
                decimals = self._get_asset_decimals(asset)
                try:
                    amount_units = micro_amount / (10 ** decimals)
                except TypeError:
                    continue
                total_usdc += amount_units * price
            balances[wallet]["total_usdc"] = total_usdc
        self.balances_store.write(balances)

    def _execute_swap(self, wallet: str, asset: str, action: str):
        """
        Delegates a buy or sell swap and logs the transaction.
        """
        # Import your existing execute_swap function
        from services.trading import execute_swap
        tx_id = execute_swap(wallet, asset, action)

    def _get_asset_decimals(self, symbol: str) -> int:
        info = self.assets.get(symbol.upper())
        if info and "decimals" in info:
            try:
                return int(info["decimals"])
            except (TypeError, ValueError):
                pass
        if symbol.upper() == "USDC":
            return 6
        return 6


