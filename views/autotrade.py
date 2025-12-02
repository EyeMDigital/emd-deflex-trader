from flask import Blueprint, render_template, jsonify, request, send_file, current_app
import requests
import os
from algosdk.v2client.algod import AlgodClient
from services.algorand import (
    get_algod_client,
    is_asset_opted_in,
    opt_in_asset,
    transfer_asset    as algorand_transfer_asset,
    get_asset_balance
)
from services.storage import JsonStore
from services.updater import updater, trading_status_store, settings_store, balances_store, trade_history_store
from services.constants import USDC_ID, CARD_ASSET_ID, CARD_TOKENS_REQUIRED_PER_WALLET
from services.price_indexer_client import get_supported_assets, get_asset
from services.wallets import get_funding_wallet_address, get_funding_wallet_mnemonic, get_trading_wallet
from services.trading import execute_swap, log_trade
from utils import DATA_PATH

algod = get_algod_client()
autotrade_blueprint = Blueprint('autotrade', __name__)
latest_prices = {}

WALLETS_CONFIG_FILE      = 'wallets_config.json'

wallets_config_store     = JsonStore(WALLETS_CONFIG_FILE, default={})

def get_funding_wallet_balance(asset_id):
    """Fetch the balance of a specific asset from the funding wallet with correct decimals."""
    wallet_data = wallets_config_store.read()
    # if no funding wallet has been configured yet, return 0
    funding = wallet_data.get("funding_wallet", {}).get("Funding")
    if not funding or "address" not in funding:
        return 0
    funding_wallet_address = funding["address"]
    try:
        account_info = algod.account_info(funding_wallet_address)
        for asset in account_info.get("assets", []):
            if asset["asset-id"] == asset_id:
                asset_info = algod.asset_info(asset_id)
                asset_decimals = asset_info['params'].get('decimals', 0)
                balance_in_whole_units = asset["amount"] / (10 ** asset_decimals)
                return balance_in_whole_units      # Preserve fractional part
        return 0
    except Exception as e:
        print(f"Error fetching funding wallet balance: {e}")
        return 0
        
@autotrade_blueprint.route('/get_funding_wallet_balance')
def get_funding_wallet_balance_api():
    """API route to fetch the CARD balance of the funding wallet."""
    card_balance = get_funding_wallet_balance(CARD_ASSET_ID)
    return jsonify({"balance": f"{card_balance:.3f}"})

# Load or initialize trading status
def load_trading_status():
    return trading_status_store.read()

def save_trading_status(status):
    trading_status_store.write(status)


trading_status = load_trading_status()

@autotrade_blueprint.route('/toggle_trading', methods=['POST'])
def toggle_trading():
    data = request.get_json()
    wallet = data.get('wallet')
    active = data.get('active')

    # Count how many wallets are currently active
    active_wallets = sum(1 for status in trading_status.values() if status)
    
    # Fetch funding wallet CARD balance
    card_balance = get_funding_wallet_balance(CARD_ASSET_ID)

    # Check if enabling a new wallet exceeds the limit
    max_wallets_allowed = card_balance // CARD_TOKENS_REQUIRED_PER_WALLET

    if active and active_wallets >= max_wallets_allowed:
        return jsonify({"error": "Not enough CARD tokens in funding wallet. Please add more tokens or disable an active wallet."}), 400

    trading_status[wallet] = active
    save_trading_status(trading_status)

    return jsonify({"message": f"Trading {'enabled' if active else 'disabled'} for {wallet}"})


@autotrade_blueprint.route('/get_trading_status')
def get_trading_status():
    """Return the trading status ensuring keys are valid strings."""
    try:
        trading_status = trading_status_store.read()

        # Ensure all keys are strings and remove None values
        valid_trading_status = {str(k): v for k, v in trading_status.items() if k is not None}

        return jsonify(valid_trading_status)

    except Exception as e:
        print(f"Error in get_trading_status: {e}")
        return jsonify({"error": str(e)}), 500

    return jsonify({})


@autotrade_blueprint.route('/get_asset_decimals/<int:asset_id>', methods=['GET'])
def get_asset_decimals(asset_id):
    """Fetch the number of decimals for a given Algorand asset."""
    try:
        asset_info = algod.asset_info(asset_id)
        decimals = asset_info['params'].get('decimals', 0)
        return jsonify({"decimals": decimals})
    except Exception as e:
        return jsonify({"error": f"Error fetching asset decimals: {str(e)}"}), 500

@autotrade_blueprint.route('/')
def autotrade():
    # Load wallets from wallets_config.json in the root directory
    wallets_file = 'wallets_config.json'
        
    wallet_data = wallets_config_store.read()

    
    # Load auto-trade settings via JsonStore
    auto_trade_settings = settings_store.read()

    trading_wallets = list(wallet_data.get('trading_wallets', {}).keys())
    trading_wallets.insert(0, "Select Wallet")  # Add default option

    try:
        supported_assets = get_supported_assets()
    except Exception as exc:
        current_app.logger.error("Failed to load supported assets: %s", exc)
        supported_assets = {}

    return render_template(
        'autotrade.html', 
        title='Auto-Trade', 
        SUPPORTED_ASSETS=supported_assets,
        TRADING_WALLETS=trading_wallets,
        AUTO_TRADE_SETTINGS=auto_trade_settings
    )

@autotrade_blueprint.route('/icon/<int:asset_id>')
def get_icon(asset_id):
    icons_dir   = os.path.join(current_app.static_folder, 'icons')
    webp_file   = os.path.join(icons_dir, f'{asset_id}.webp')
    png_file    = os.path.join(icons_dir, f'{asset_id}.png')
    default_png = os.path.join(icons_dir, 'default.png')

    # 1) Serve a bundled .webp if present
    if os.path.exists(webp_file):
        return send_file(webp_file, mimetype='image/webp')

    # 2) Serve a bundled (or previously cached) .png if present
    if os.path.exists(png_file):
        return send_file(png_file, mimetype='image/png')

    # 3) Neither on disk? Fetch a .png from Tinyman and cache it
    try:
        resp = requests.get(f'https://asa-list.tinyman.org/{asset_id}/icon.png',
                            timeout=5)
        if resp.status_code == 200:
            # ensure icons_dir exists
            os.makedirs(icons_dir, exist_ok=True)
            with open(png_file, 'wb') as f:
                f.write(resp.content)
            return send_file(png_file, mimetype='image/png')
    except Exception as e:
        current_app.logger.error(f"Icon fetch failed for {asset_id}: {e}")

    # 4) Ultimate fallback
    return send_file(default_png, mimetype='image/png')

@autotrade_blueprint.route('/get_wallets')
def get_wallets():
    wallet_data = wallets_config_store.read()

    
    trading_wallets = list(wallet_data.get('trading_wallets', {}).keys())
    return jsonify({"wallets": trading_wallets})

@autotrade_blueprint.route('/save_autotrade_config', methods=['POST'])
def save_autotrade_config():
    try:
        data = request.get_json()

        if not data or not all(k in data for k in ['wallet', 'asset', 'buy_price', 'sell_price']):
            return jsonify({"error": "Missing required fields"}), 400

        wallet_name = data["wallet"]
        asset_name = data["asset"]
        trade_mode = data["trade_mode"]
        try:
            asset_info = get_asset(asset_name)
        except KeyError:
            print(f"Error: Asset ID not found for {asset_name}. Check price indexer configuration.")
            return jsonify({"error": f"Asset ID not found for {asset_name}"}), 400

        asset_id = int(asset_info.get("id", 0))
        if asset_id <= 0:
            return jsonify({"error": f"Invalid asset id for {asset_name}"}), 400
        usdc_id = USDC_ID

        wallets_file = 'wallets_config.json'
        wallet_data = wallets_config_store.read()

        
        wallet_info = wallet_data['trading_wallets'].get(wallet_name)
        if not wallet_info:
            return jsonify({"error": "Wallet not found"}), 400

        wallet_address = wallet_info["address"]
        wallet_mnemonic = wallet_info["mnemonic"]

        # get_asset_balance returns microAlgos; convert to ALGOs
        algo_micro   = get_asset_balance(wallet_address, 0)
        algo_balance = algo_micro / 1e6
        print(f"Checking ALGO balance for {wallet_address}: {algo_balance:.6f} ALGO")

        if algo_balance < 0.2:  # Ensure sufficient balance for opt-in (0.1 ALGO per opt-in)
            return jsonify({"error": "Insufficient ALGO balance for opt-in"}), 400

        # Perform asset opt-in if not already opted in
        if not is_asset_opted_in(wallet_address, asset_id):
            print(f"Opting into asset {asset_id} for wallet {wallet_address}")
            opt_in_result = opt_in_asset(wallet_address, wallet_mnemonic, asset_id)
            if not opt_in_result:
                return jsonify({"error": f"Failed to opt-in to asset {asset_id}"}), 500

        # Perform USDC opt-in if not already opted in
        if not is_asset_opted_in(wallet_address, usdc_id):
            print(f"Opting into USDC {usdc_id} for wallet {wallet_address}")
            opt_in_result = opt_in_asset(wallet_address, wallet_mnemonic, usdc_id)
            if not opt_in_result:
                return jsonify({"error": f"Failed to opt-in to USDC {usdc_id}"}), 500

        # Save configuration to file
        # Load, update, and write via JsonStore
        settings = settings_store.read()
        raw_slippage = data.get('slippage_pct', 0.10)
        try:
            slippage_pct = float(raw_slippage)
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid slippage percentage"}), 400

        if slippage_pct <= 0:
            return jsonify({"error": "Slippage must be greater than 0%"}), 400
        if slippage_pct > 10:
            return jsonify({"error": "Slippage cannot exceed 10%"}), 400
        slippage_pct = round(slippage_pct, 4)

        settings[wallet_name] = {
            "asset":     asset_name,
            "buy_price": data["buy_price"],
            "sell_price":data["sell_price"],
            "trade_mode":trade_mode,
            "slippage_pct": slippage_pct
        }
        settings_store.write(settings)

        return jsonify({"message": f"Configuration saved for {wallet_name} and opt-ins completed."})


    except Exception as e:
        print(f"Error saving configuration: {e}")
        return jsonify({"error": str(e)}), 500


    
@autotrade_blueprint.route('/get_wallet_config')
def get_wallet_config():
    wallet = request.args.get('wallet')
    configs = settings_store.read()
    return jsonify(configs.get(wallet, {}))

    
    
@autotrade_blueprint.route('/remove_autotrade_config', methods=['POST'])
def remove_autotrade_config():
    try:
        data = request.get_json()
        print("Received data for removal:", data)

        if 'wallet' not in data:
            return jsonify({"error": "Missing wallet parameter"}), 400

        wallet = data['wallet']
        settings = settings_store.read()
        if wallet in settings:
            del settings[wallet]
            settings_store.write(settings)
            return jsonify({"message": f"Configuration removed for {wallet}."})
        return jsonify({"error": f"No configuration found for {wallet}."}), 404


    except Exception as e:
        print(f"Error removing configuration: {e}")
        return jsonify({"error": "An error occurred while removing the configuration."}), 500

    
@autotrade_blueprint.route('/get_asset_prices')
def get_asset_prices():
    """Return the latest asset prices fetched by the PriceUpdater."""
    return jsonify(updater.latest_prices)

@autotrade_blueprint.route('/get_trade_history', methods=['GET'])
def get_trade_history():
    """Return the trade transaction history."""
    logs = trade_history_store.read()
    return jsonify(logs)


# ─── single endpoint for both balances & values ───
@autotrade_blueprint.route('/get_wallet_balances')
def get_wallet_balances_api():
    """
    Return for each trading wallet:
      - usdc: current USDC balance (float, 6dp)
      - active_asset: the configured asset ticker
      - assets_held: { ticker: { balance: float, 6dp } }
      - total_value: USDC + (asset_balance * latest_price), 2dp
    """
    cfg      = wallets_config_store.read().get('trading_wallets', {})
    settings = settings_store.read()
    result   = {}

    try:
        assets = get_supported_assets()
    except Exception as exc:
        current_app.logger.error("Failed to load supported assets for wallet balances: %s", exc)
        assets = {}

    for name, tw in cfg.items():
        addr = tw['address']
        # 1) USDC balance
        usdc_micro = get_asset_balance(addr, USDC_ID)
        usdc = round(usdc_micro / 1e6, 6)

        # 2) Active asset + its value
        active = settings.get(name, {}).get('asset')
        held   = {}
        total  = usdc

        if active:
            info = assets.get(active.upper())
            if info:
                asset_id = int(info.get('id', 0))
                decimals = int(info.get('decimals', 6))
                micro_amt = get_asset_balance(addr, asset_id)
                balance   = round(micro_amt / (10 ** decimals), 6)
                held[active] = { "balance": balance }

                price_per_unit = updater.latest_prices.get(active.lower()) or 0.0
                total += balance * price_per_unit


        result[name] = {
            "usdc":         usdc,
            "active_asset": active or "",
            "assets_held":  held,
            "total_value":  round(total, 2)
        }

    return jsonify(result)


