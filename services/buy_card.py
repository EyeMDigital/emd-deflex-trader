# ── services/buy_card.py ──
from flask import Blueprint, request, jsonify
from services.deflex import get_fixed_output_quote, execute_fixed_output_swap
from services.wallets import get_wallet_mnemonic, get_wallet_name, get_funding_wallet_address, get_funding_wallet_mnemonic

bp = Blueprint('purchase_card', __name__, url_prefix='/purchase_card')

# CARD token ASA ID
CARD_ASA_ID = 1183554043

@bp.route('/quote')
def quote_card():
    """
    GET /purchase_card/quote?pay_asset=ALGO&card_amount=10.0
    Returns JSON { cost: <float>, costAsset: <"ALGO"|"USDC"> }.
    """
    pay_asset = request.args.get('pay_asset')
    try:
        card_amount = float(request.args.get('card_amount'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Invalid card_amount'}), 400

    if pay_asset not in ['ALGO', 'USDC']:
        return jsonify({'error': 'Invalid pay_asset'}), 400

    try:
        # 1) Fetch the funding wallet’s address
        fw_address = get_funding_wallet_address()

        # 2) Ask FolksRouter for a fixed‐output quote
        cost, cost_asset_name = get_fixed_output_quote(
            pay_asset=pay_asset,
            output_asset_id=CARD_ASA_ID,
            output_amount=card_amount,
            from_address=fw_address
        )
        # e.g. cost = 0.123456, cost_asset_name = "ALGO" or "USDC"
        return jsonify({'cost': cost, 'costAsset': cost_asset_name})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/execute', methods=['POST'])
def execute_card_purchase():
    """
    POST /purchase_card/execute
    Body = { pay_asset: "ALGO"|"USDC", card_amount: <float> }
    Returns JSON { txId: <str>, actualCost: <float>, costAsset: <"ALGO"|"USDC"> }.
    """
    data = request.get_json()
    pay_asset = data.get('pay_asset')
    card_amount = data.get('card_amount')

    if pay_asset not in ['ALGO', 'USDC']:
        return jsonify({'error': 'Invalid pay_asset'}), 400
    try:
        card_amount = float(card_amount)
    except (TypeError, ValueError):
        return jsonify({'error': 'Invalid card_amount'}), 400

    try:
         # 1) Fetch the funding wallet’s mnemonic
        fw_mnemonic = get_funding_wallet_mnemonic()

        # 2) Perform the fixed‐output swap via FolksRouter
        tx_id, actual_cost, cost_asset_name = execute_fixed_output_swap(
            funding_mnemonic=fw_mnemonic,
            pay_asset=pay_asset,
            output_asset_id=CARD_ASA_ID,
            output_amount=card_amount
        )
        # actual_cost is the final cost (float in whole units), cost_asset_name is same as pay_asset
        return jsonify({
            'txId': tx_id,
            'actualCost': actual_cost,
            'costAsset': cost_asset_name
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
