from flask import Blueprint, render_template, jsonify, request
from views.configuration import LOGO_PATH, QR_CODE_FOLDER
from utils import fetch_assets, fetch_asset_metadata_from_vestige, format_assets, DATA_PATH
from services.algorand import (
    is_asset_opted_in,
    opt_in_asset,
    transfer_algo,
    transfer_asset as algorand_transfer_asset,
    opt_out_asset as algorand_opt_out,
    get_asset_balance,
    get_algod_client
)
import os
from datetime import datetime, timezone
from qr_all import generate_qr_code

from services.wallets import get_wallet_mnemonic, get_wallet_name, get_funding_wallet_address
from services.storage import JsonStore

manage_assets_blueprint = Blueprint('manage_assets', __name__)

# Path to store transaction logs
TRANSACTION_LOG_FILE = 'transaction_log.json'
# Centralized JSON store for transaction logs
transaction_log_store = JsonStore(TRANSACTION_LOG_FILE, default=[])

def log_transaction(tx_type, sender, receiver, asset, amount, tx_id):
    try:
        sender_name   = get_wallet_name(sender)
    except KeyError:
        sender_name   = sender
    try:
        receiver_name = get_wallet_name(receiver)
    except KeyError:
        receiver_name = receiver

    entry = {
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'type':      tx_type,
        'sender':    sender_name,
        'receiver':  receiver_name,
        'asset':     asset,
        'amount':    amount,
        'tx_id':     tx_id
    }

    # Append the new entry
    logs = transaction_log_store.read()
    logs.append(entry)
    transaction_log_store.write(logs)


@manage_assets_blueprint.route('/')
def manage_assets_page():
    return render_template('manage_assets.html', title='Manage Assets')


@manage_assets_blueprint.route('/funding-wallet-assets', methods=['GET'])
def funding_wallet_assets():
    try:
        address = get_funding_wallet_address()
    except KeyError:
        return jsonify({'error': 'Funding wallet address not set.'}), 400

    client    = get_algod_client()
    acct_info = client.account_info(address)
    total     = acct_info.get('amount', 0) / 1e6
    available = total

    data      = fetch_assets(address)
    ids       = [a['asset-id'] for a in data.get('assets', [])]
    meta      = fetch_asset_metadata_from_vestige(ids)
    formatted = format_assets(data.get('assets', []), meta)

    return jsonify({
      'algo':   { 'total': total, 'available': available },
      'assets': formatted
    })


@manage_assets_blueprint.route('/trading-wallet-assets', methods=['POST'])
def trading_wallet_assets():
    data = request.get_json() or {}
    wallet_addr = data.get('walletAddress')
    if not wallet_addr:
        return jsonify({'error': 'Wallet address required.'}), 400

    data      = fetch_assets(wallet_addr)
    ids       = [asset['asset-id'] for asset in data.get('assets', [])]
    meta      = fetch_asset_metadata_from_vestige(ids)
    formatted = format_assets(data.get('assets', []), meta)
    return jsonify({'assets': formatted})


@manage_assets_blueprint.route('/transfer_asset', methods=['POST'])
def transfer_asset_route():
    data      = request.get_json() or {}
    from_addr = data.get('fromAddress')
    to_addr   = data.get('toAddress')
    asset_id  = int(data.get('assetId', 0))
    amount    = float(data.get('amount', 0))
    if not from_addr or not to_addr or asset_id < 0 or amount <= 0:
        return jsonify({'error': 'Invalid transfer parameters.'}), 400
    # Centralized wallet→mnemonic lookup
    try:
        from_mnemonic = get_wallet_mnemonic(from_addr)
    except KeyError:
        return jsonify({'error': 'Sender wallet not found.'}), 400

    if asset_id != 0 and not is_asset_opted_in(to_addr, asset_id):
        try:
            rec_mnemonic = get_wallet_mnemonic(to_addr)
        except KeyError:
            return jsonify({'error': 'Recipient wallet not found.'}), 400

        opt_in_res = opt_in_asset(to_addr, rec_mnemonic, asset_id)
        if not opt_in_res:
            return jsonify({'error': 'Opt-in failed.'}), 500

    if asset_id == 0:
        tx_id = transfer_algo(from_addr, to_addr, from_mnemonic, amount)
        asset_label = 'ALGO'
    else:
        tx_id = algorand_transfer_asset(
            from_addr, to_addr, from_mnemonic, asset_id, amount
        )
        asset_label = str(asset_id)

    log_transaction('transfer', from_addr, to_addr, asset_label, amount, tx_id)
    return jsonify({'message': 'Transfer successful', 'txID': tx_id})


@manage_assets_blueprint.route('/opt_in_asset', methods=['POST'])
def opt_in_asset_route():
    data        = request.get_json() or {}
    wallet_addr = data.get('walletAddress')
    asset_id    = int(data.get('assetId', 0))
    if not wallet_addr or asset_id <= 0:
        return jsonify({'error': 'Wallet and asset required.'}), 400

    mnemonic_phrase = get_wallet_mnemonic(wallet_addr)
    if not mnemonic_phrase:
        return jsonify({'error': 'Wallet not found.'}), 400

    tx_id = opt_in_asset(wallet_addr, mnemonic_phrase, asset_id)
    log_transaction('opt-in', wallet_addr, 'Algod', str(asset_id), 0, tx_id)
    return jsonify({'message': 'Opt-in successful', 'txID': tx_id})


@manage_assets_blueprint.route('/opt_out_asset', methods=['POST'])
def opt_out_asset_route():
    data        = request.get_json() or {}
    wallet_addr = data.get('walletAddress')
    asset_id    = int(data.get('assetId', 0))
    if not wallet_addr or asset_id <= 0:
        return jsonify({'error': 'Wallet and asset required.'}), 400

    mnemonic_phrase = get_wallet_mnemonic(wallet_addr)
    if not mnemonic_phrase:
        return jsonify({'error': 'Wallet not found.'}), 400

    tx_id = algorand_opt_out(wallet_addr, mnemonic_phrase, asset_id)
    log_transaction('opt-out', wallet_addr, 'Funding', str(asset_id), 0, tx_id)
    return jsonify({'message': 'Opt-out successful', 'txID': tx_id})


@manage_assets_blueprint.route('/transaction-log', methods=['GET'])
def get_transaction_log():
    """
    Return the full transaction log as a JSON array.
    """
    logs = transaction_log_store.read()
    return jsonify(logs)


@manage_assets_blueprint.route('/generate_address_qr', methods=['POST'])
def generate_address_qr():
    payload = request.get_json() or {}
    address = payload.get('address', '').strip()
    if not address:
        return jsonify({'error': 'Address is required.'}), 400
    # Ensure QR_CODE_FOLDER exists
    os.makedirs(QR_CODE_FOLDER, exist_ok=True)

    outfile = os.path.join(QR_CODE_FOLDER, f"{address}.png")
    generate_qr_code(address, outfile, LOGO_PATH, is_uri=True)

    qr_url = f"/{outfile.replace(os.path.sep, '/')}"
    return jsonify({'qr_url': qr_url})
