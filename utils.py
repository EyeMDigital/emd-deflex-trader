import os
import sys
import algosdk
import requests
from flask import Blueprint, jsonify

wallet_blueprint = Blueprint('wallet', __name__)

# Use the new Vestige Labs API for asset metadata
VESTIGE_API_BASE = "https://api.vestigelabs.org/assets"
ALGOD_URL = 'https://mainnet-api.algonode.cloud'  # Replace with your preferred Algod URL

if getattr(sys, 'frozen', False):
    RESOURCE_PATH = sys._MEIPASS
    DATA_PATH     = os.path.dirname(sys.executable)
else:
    RESOURCE_PATH = os.path.abspath(os.path.dirname(__file__))
    DATA_PATH     = RESOURCE_PATH

def get_algod_client():
    """Return an Algod client instance."""
    return algosdk.v2client.algod.AlgodClient('', ALGOD_URL)

def fetch_assets(wallet_address):
    """Fetch assets and ALGO balance for a given wallet address."""
    algod_client = get_algod_client()
    account_info = algod_client.account_info(wallet_address)

    # Calculate ALGO balances
    total_algo = account_info["amount"] / 1e6  # Convert from microAlgos to ALGO
    min_balance = account_info.get("min-balance", 0) / 1e6  # Minimum balance in ALGO
    available_algo = max(total_algo - min_balance, 0)  # Prevent negative balances

    # Debugging
    print(f"Total ALGO: {total_algo}, Available ALGO: {available_algo}")

    return {
        "algo": {
            "total": total_algo,
            "available": available_algo
        },
        "assets": account_info.get('assets', [])
    }


def filter_vestige_tracked_assets(assets):
    """Filter assets based on whether they are tracked by Vestige."""
    tracked_assets = fetch_vestige_tracked_assets()
    return [
        asset for asset in assets
        if asset["asset-id"] in tracked_assets
    ]


def fetch_asset_metadata_from_vestige(asset_ids):
    """
    Fetch metadata from Vestige Labs in batches of up to 50 asset IDs per call.
    Endpoint:  https://api.vestigelabs.org/assets?asset_ids=<csv>&network_id=0

    Returns a dict mapping asset_id → metadata dict.
    """
    if not asset_ids:
        return {}

    BATCH_SIZE = 50
    vestige_metadata = {}

    for i in range(0, len(asset_ids), BATCH_SIZE):
        batch = asset_ids[i : i + BATCH_SIZE]
        ids_csv = ",".join(str(a) for a in batch)
        url = f"https://api.vestigelabs.org/assets?asset_ids={ids_csv}&network_id=0"

        try:
            resp = requests.get(url, headers={"Accept": "application/json"}, timeout=10)
            resp.raise_for_status()
            body = resp.json()

            # If Vestige returns a dict with "data", use it; 
            # if it returns a top‐level list, just use body directly
            if isinstance(body, dict):
                assets_list = body.get("data", [])
            elif isinstance(body, list):
                assets_list = body
            else:
                assets_list = []

            for entry in assets_list:
                # Vestige’s payload uses "id" for the ASA ID
                aid = entry.get("asset_id") or entry.get("id")
                if aid in batch:
                    vestige_metadata[aid] = entry

        except requests.exceptions.RequestException as e:
            print(f"Error fetching Vestige metadata for batch {batch[:3]}…: {e}")
            # If a batch fails, skip it (you could also retry here if desired)

    return vestige_metadata





def fetch_vestige_tracked_assets():
    """
    Fetch the set of all ASA IDs that Vestige is currently tracking.
    Since the old endpoint (free-api.vestige.fi/assets) is no longer reliable,
    we now hit the new API without filtering on asset_ids. This may return a large list,
    but Vestige still supports paginated /assets/list if needed. For simplicity
    we assume Vestige will return a reasonably sized array here.
    """
    url = f"{VESTIGE_API_BASE}?network_id=0"
    try:
        resp = requests.get(url, headers={"Accept": "application/json"}, timeout=10)
        if resp.status_code != 200:
            print(f"Error fetching Vestige assets: {resp.status_code} {resp.text}")
            return set()

        body = resp.json()
        assets_list = body.get("data", body)

        return { (entry.get("asset_id") or entry.get("id")) for entry in assets_list }

    except Exception as e:
        print(f"Exception while fetching Vestige assets: {e}")
        return set()


def format_assets(assets, vestige_metadata):
    """Format assets for display using Vestige metadata."""
    formatted = []
    for asset in assets:
        asset_id = asset["asset-id"]
        decimals = asset.get("decimals", 0)
        unit_name = asset.get("unit-name", f"Asset {asset_id}")

        # Skip assets not in the metadata dict
        if asset_id not in vestige_metadata:
            continue

        metadata = vestige_metadata[asset_id]
        # Vestige’s schema usually has "ticker" and "decimals"
        unit_name = metadata.get("ticker", unit_name)
        decimals = metadata.get("decimals", decimals)

        formatted.append({
            "id":       asset_id,
            "amount":   asset["amount"],
            "decimals": decimals,
            "name":     unit_name
        })
    return formatted


@wallet_blueprint.route('/wallets', methods=['GET'])
def fetch_wallets():
    """Fetch trading wallets and funding wallet."""
    try:
        from views.configuration import load_config
        config = load_config()

        # Get funding wallet
        funding_wallet = config.get('funding_wallet', {}).get('Funding', {})
        funding_wallet_entry = {
            "name": funding_wallet.get("name", "Funding Wallet"),
            "address": funding_wallet.get("address", "")
        }

        # Get trading wallets
        trading_wallets = config.get('trading_wallets', {})
        trading_wallet_entries = [
            {"name": name, "address": wallet["address"]}
            for name, wallet in trading_wallets.items()
        ]

        # Combine funding wallet and trading wallets
        wallets = [funding_wallet_entry] + trading_wallet_entries
        return jsonify({"wallets": wallets})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@wallet_blueprint.route('/wallet-assets/<wallet_address>', methods=['GET'])
def fetch_wallet_assets(wallet_address):
    """Fetch assets and ALGO balance for a specific wallet."""
    try:
        wallet_data = fetch_assets(wallet_address)

        # Fetch Vestige metadata only for the ASAs this wallet holds
        asset_ids = [asset["asset-id"] for asset in wallet_data["assets"]]
        vestige_metadata = fetch_asset_metadata_from_vestige(asset_ids)

        # Format assets (filtering out any that Vestige did not return)
        formatted_assets = format_assets(wallet_data["assets"], vestige_metadata)

        return jsonify({
            "algo":   wallet_data["algo"],   # Include ALGO balances
            "assets": formatted_assets
        })
    except Exception as e:
        print(f"Error fetching wallet assets for {wallet_address}: {e}")
        return jsonify({"error": str(e)}), 500
