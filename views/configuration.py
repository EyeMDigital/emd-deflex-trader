from flask import Blueprint, request, jsonify, render_template, send_file
from algosdk import account, mnemonic
import json
import os
from services.storage import JsonStore
from services.keystore import get_keystore
from services.price_indexer_client import get_supported_assets
from services.keystore import get_keystore
from qr_all import generate_qr_code
from services.wallets import (
    get_funding_wallet_address,
    get_funding_wallet_mnemonic as service_get_funding_wallet_mnemonic,
    get_trading_wallet_mnemonic as service_get_trading_wallet_mnemonic,
)
from utils import DATA_PATH

config_blueprint = Blueprint('configuration', __name__)

CONFIG_FILE = 'wallets_config.json'
LOGO_PATH = "static/images/logo.png"
QR_CODE_FOLDER = "static/qrcodes"

config_store   = JsonStore(
    CONFIG_FILE,
    default={"funding_wallet": {}, "trading_wallets": {}}
)

# Ensure QR code folder exists
if not os.path.exists(QR_CODE_FOLDER):
    os.makedirs(QR_CODE_FOLDER)

@config_blueprint.route('/generate_mnemonic_qr', methods=['POST'])
def generate_mnemonic_qr():
    data = request.get_json()
    wallet_name = data.get('name', '').strip()
    if not wallet_name:
        return jsonify({"error": "Wallet name is required."}), 400

    try:
        mnemonic_phrase = service_get_trading_wallet_mnemonic(wallet_name)
    except KeyError:
        return jsonify({"error": "Wallet mnemonic not found."}), 404
    output_file = os.path.join(QR_CODE_FOLDER, f"{wallet_name}.png")
    # Generate a raw (non-URI) QR
    generate_qr_code(mnemonic_phrase, output_file, LOGO_PATH, is_uri=False)
    return jsonify({"qr_url": f"/{output_file}"})

        
# -----------------------------
# Configuration Management
# -----------------------------
def load_config():
    # Always returns a dict with both top-level keys present
    config = config_store.read()

    # Migrate old funding-wallet key to the "Funding" nesting
    fw = config.get("funding_wallet", {})
    if fw and "Funding" not in fw:
        config["funding_wallet"] = {"Funding": fw}
        config_store.write(config)

    return config

def save_config(config):
    config_store.write(config)

# Funding Wallet Management
@config_blueprint.route('/set_funding_wallet', methods=['POST'])
def set_funding_wallet():
    """Set the funding wallet with 'Funding' as the default key."""
    try:
        data = request.get_json()
        mnemonic_phrase = data.get('mnemonic', '').strip()
        if not mnemonic_phrase:
            return jsonify({"error": "Mnemonic is required"}), 400

        address = account.address_from_private_key(mnemonic.to_private_key(mnemonic_phrase))
        # Store in keystore; persist only address in config
        ks = get_keystore()
        if not ks.master_key:
            ks.unlock()
        if not ks.master_key:
            return jsonify({"error": "Keystore is locked. Configure OS keyring or set EMD_KEYSTORE_PASSPHRASE."}), 400
        ks.add_wallet(id='Funding', name='Funding', address=address, mnemonic=mnemonic_phrase)

        config = load_config()
        config['funding_wallet'] = {
            "Funding": {"address": address, "mnemonic": "[keystore]"}
        }
        save_config(config)
        return jsonify({"message": "Funding wallet set successfully", "address": address})
    except Exception as e:
        return jsonify({"error": str(e)}), 500
 
@config_blueprint.route('/get_funding_wallet', methods=['GET'])
def get_funding_wallet():
    try:
        address = get_funding_wallet_address()
        return jsonify({"address": address})
    except KeyError:
        return jsonify({"error": "No funding wallet set."}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@config_blueprint.route('/get_funding_wallet_mnemonic', methods=['GET'])
def get_funding_wallet_mnemonic():
    try:
        # Require PIN for viewing mnemonics
        pin = request.args.get('pin', '').strip()
        ks = get_keystore()
        if not ks.verify_pin(pin):
            return jsonify({"error": "PIN verification failed."}), 403
        cfg = load_config()
        fw = cfg.get('funding_wallet', {}).get('Funding', {})
        addr = fw.get('address')
        if not ks.master_key:
            ks.unlock()
        if not ks.master_key:
            return jsonify({"error": "Keystore is locked."}), 400
        phrase = ks.get_secret(addr)
        if phrase in ['[migrated]', '[keystore]']:
            return jsonify({"error": "Mnemonic placeholder detected. Use replace mnemonic flow to re-enter the real mnemonic."}), 409
        return jsonify({"mnemonic": phrase})
    except KeyError:
        return jsonify({"error": "No funding wallet set."}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# Trading Wallet Management
@config_blueprint.route('/add_trading_wallet', methods=['POST'])
def add_trading_wallet():
    """Add or restore a trading wallet while preventing duplicate imports."""
    try:
        data = request.get_json()
        wallet_name = data.get('name', '').strip()
        is_new_wallet = data.get('is_new_wallet', False)
        mnemonic_phrase = data.get('mnemonic', '').strip()

        if not wallet_name:
            return jsonify({"error": "Wallet name is required."}), 400

        config = load_config()

        # Check if the wallet name already exists
        if wallet_name in config['trading_wallets']:
            return jsonify({"error": "Wallet name already exists."}), 400

        ks = get_keystore()
        if not ks.master_key:
            ks.unlock()
        if not ks.master_key:
            return jsonify({"error": "Keystore is locked. Unlock before adding wallets."}), 400

        if is_new_wallet:
            private_key, address = account.generate_account()
            mnemonic_phrase = mnemonic.from_private_key(private_key)
        else:
            try:
                address = account.address_from_private_key(mnemonic.to_private_key(mnemonic_phrase))
            except Exception:
                return jsonify({"error": "Invalid mnemonic."}), 400

            # Check if the wallet address already exists
            existing_wallets = [wallet["address"] for wallet in config['trading_wallets'].values()]
            if address in existing_wallets:
                return jsonify({"error": "This wallet has already been imported."}), 400

        # Persist public address only; store secret in keystore
        config['trading_wallets'][wallet_name] = {"address": address, "mnemonic": "[keystore]"}
        ks.add_wallet(id=wallet_name, name=wallet_name, address=address, mnemonic=mnemonic_phrase)
        save_config(config)

        return jsonify({"message": f"Trading wallet '{wallet_name}' added successfully.", "address": address})

    except Exception as e:
        return jsonify({"error": f"An unexpected error occurred: {str(e)}"}), 500

@config_blueprint.route('/get_trading_wallet_mnemonic', methods=['POST'])
def get_trading_wallet_mnemonic():
    try:
        data = request.get_json() or {}
        wallet_name = data.get('name', '').strip()  # ensure bound early
        pin = data.get('pin', '').strip()
        ks = get_keystore()
        if not ks.verify_pin(pin):
            return jsonify({"error": "PIN verification failed."}), 403
        if not wallet_name:
            return jsonify({"error": "Wallet name is required."}), 400
        if not ks.master_key:
            ks.unlock()
        if not ks.master_key:
            return jsonify({"error": "Keystore is locked."}), 400
        cfg = load_config()
        tw = cfg.get('trading_wallets', {}).get(wallet_name)
        if not tw:
            return jsonify({"error": f"Wallet '{wallet_name}' not found."}), 404
        address = tw.get('address')
        phrase = ks.get_secret(address)
        if phrase in ['[migrated]', '[keystore]']:
            return jsonify({"error": "Mnemonic placeholder detected. Use replace mnemonic flow to re-enter the real mnemonic."}), 409
        return jsonify({"mnemonic": phrase})
    except KeyError:
        return jsonify({"error": "Wallet not found."}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@config_blueprint.route('/delete_wallet', methods=['POST'])
def delete_wallet():
    """Delete a wallet (funding or trading)."""
    try:
        data = request.get_json()
        wallet_name = data.get('name', '').strip()
        wallet_type = data.get('type', '').strip()  # "funding" or "trading"

        config = load_config()
        if wallet_type == "funding":
            ks = get_keystore()
            fw = config.get('funding_wallet', {}).get('Funding', {})
            if fw.get('address'):
                try:
                    ks.remove_wallet(fw['address'])
                except Exception:
                    pass
            config['funding_wallet'] = {}
        elif wallet_type == "trading" and wallet_name in config.get('trading_wallets', {}):
            ks = get_keystore()
            addr = config['trading_wallets'][wallet_name].get('address')
            if addr:
                try:
                    ks.remove_wallet(addr)
                except Exception:
                    pass
            del config['trading_wallets'][wallet_name]
        else:
            return jsonify({"error": "Invalid wallet name or type."}), 400

        save_config(config)
        return jsonify({"message": "Wallet deleted successfully."})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# -----------------------------
# Utility Routes
# -----------------------------
@config_blueprint.route('/')
def configuration_page():
    """Render the Configuration page."""
    return render_template('configuration.html')


@config_blueprint.route('/list_wallets', methods=['GET'])
def list_wallets():
    """List all wallets."""
    config = load_config()
    return jsonify(config)

@config_blueprint.route('/unlock_keystore', methods=['POST'])
def unlock_keystore():
    """Unlock the keystore using a passphrase (fallback mode)."""
    try:
        data = request.get_json() or {}
        pw = data.get('passphrase', '').strip()
        ks = get_keystore()
        ok = ks.unlock(pw) if pw else ks.unlock()
        if not ok:
            return jsonify({"error": "Failed to unlock keystore. Ensure cryptography installed and passphrase correct or OS keyring configured."}), 400
        return jsonify({"message": "Keystore unlocked", "mode": ks.mode})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@config_blueprint.route('/setup_keyring', methods=['POST'])
def setup_keyring():
    """Generate and persist a random master key in the OS keyring."""
    try:
        ks = get_keystore()
        ok = ks.setup_keyring()
        if not ok:
            return jsonify({"error": "Keyring not available or cryptography missing."}), 400
        return jsonify({"message": "Keyring master key created", "mode": ks.mode})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@config_blueprint.route('/keystore_diagnostics', methods=['GET'])
def keystore_diagnostics():
    """Report keystore runtime diagnostics: keyring/crypto availability and state."""
    try:
        # Import flags
        try:
            import keyring  # type: ignore
            keyring_available = keyring is not None
        except Exception:
            keyring_available = False
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # type: ignore
            from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC  # type: ignore
            from cryptography.hazmat.primitives import hashes  # type: ignore
            crypto_available = AESGCM is not None and PBKDF2HMAC is not None and hashes is not None
        except Exception:
            crypto_available = False

        ks = get_keystore()
        return jsonify({
            "keyring_available": keyring_available,
            "cryptography_available": crypto_available,
            "unlocked": bool(getattr(ks, 'master_key', None)),
            "mode": getattr(ks, 'mode', None),
            "has_pin": ks.has_pin(),
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@config_blueprint.route('/set_keystore_pin', methods=['POST'])
def set_keystore_pin():
    """Set or change the keystore PIN.
    Body JSON:
      - new_pin (required): 4-8 digits
      - confirm_pin (required): must match new_pin
      - current_pin (required if a PIN already exists)
    """
    try:
        data = request.get_json() or {}
        new_pin = (data.get('new_pin') or '').strip()
        confirm_pin = (data.get('confirm_pin') or '').strip()
        current_pin = (data.get('current_pin') or '').strip()
        if not new_pin or not confirm_pin:
            return jsonify({"error": "new_pin and confirm_pin are required."}), 400
        if new_pin != confirm_pin:
            return jsonify({"error": "PINs do not match."}), 400
        if not new_pin.isdigit() or not (4 <= len(new_pin) <= 8):
            return jsonify({"error": "PIN must be 4-8 digits."}), 400
        ks = get_keystore()
        if ks.has_pin():
            if not current_pin:
                return jsonify({"error": "current_pin required to change existing PIN."}), 400
            if not ks.verify_pin(current_pin):
                return jsonify({"error": "Current PIN incorrect."}), 403
        ks.set_pin(new_pin)
        return jsonify({"message": "PIN updated successfully.", "has_pin": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@config_blueprint.route('/verify_keystore_pin', methods=['POST'])
def verify_keystore_pin():
    """Verify PIN without revealing any secret (for UI flow)."""
    try:
        data = request.get_json() or {}
        pin = data.get('pin', '').strip()
        ks = get_keystore()
        return jsonify({"ok": ks.verify_pin(pin)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@config_blueprint.route('/check_wallet_assets', methods=['POST'])
def check_wallet_assets():
    from utils import fetch_assets  # Ensure this import works without circular dependency
    """Check if a trading wallet has assets before deletion."""
    try:
        data = request.get_json()

        if not data or 'address' not in data:
            return jsonify({"error": "Wallet address is required."}), 400

        wallet_address = data['address']
        wallet_data = fetch_assets(wallet_address)

        asset_count = len(wallet_data.get('assets', []))
        algo_balance = wallet_data.get('algo', {}).get('total', 0)

        if asset_count > 0 or algo_balance > 0:
            return jsonify({
                "warning": f"The wallet contains {asset_count} assets and {algo_balance} ALGO. Please backup or transfer them before deletion."
            }), 200

        return jsonify({"message": "Wallet is empty and safe to delete."})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@config_blueprint.route('/readiness_check', methods=['GET'])
def readiness_check():
    """Return autotrade readiness signals for end-user guidance."""
    try:
        ks = get_keystore()
        keystore_unlocked = bool(getattr(ks, 'master_key', None))

        cfg = load_config()
        fw = cfg.get('funding_wallet', {}).get('Funding', {})
        funding_set = bool(fw.get('address'))

        price_indexer_ok = False
        indexer_error = None
        try:
            # small timeout for a quick ping
            _ = get_supported_assets(timeout=3.0)
            price_indexer_ok = True
        except Exception as e:
            indexer_error = str(e)

        ready = keystore_unlocked and funding_set and price_indexer_ok
        return jsonify({
            "keystore_unlocked": keystore_unlocked,
            "funding_set": funding_set,
            "price_indexer_ok": price_indexer_ok,
            "ready": ready,
            "indexer_error": indexer_error,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# -----------------------------
# Keystore Backup/Restore
# -----------------------------
@config_blueprint.route('/download_keystore', methods=['GET'])
def download_keystore():
    """Send the encrypted keystore file for backup."""
    try:
        ks = get_keystore()
        path = ks.FILE_NAME
        if not os.path.exists(path):
            return jsonify({"error": "Keystore file not found."}), 404
        return send_file(path, as_attachment=True, download_name='keystore.v1.json')
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@config_blueprint.route('/upload_keystore', methods=['POST'])
def upload_keystore():
    """Replace the keystore file with an uploaded one (same format)."""
    try:
        if 'file' not in request.files:
            return jsonify({"error": "No file uploaded."}), 400
        file = request.files['file']
        content = file.read()
        # Basic validation
        try:
            data = json.loads(content.decode('utf-8'))
        except Exception:
            return jsonify({"error": "Invalid JSON file."}), 400
        if data.get('version') != 1 or 'records' not in data:
            return jsonify({"error": "Unsupported keystore format."}), 400

        ks = get_keystore()
        dest = ks.FILE_NAME
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        tmp = dest + '.upload.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, dest)
        return jsonify({"message": "Keystore restored successfully."})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@config_blueprint.route('/rename_trading_wallet', methods=['POST'])
def rename_trading_wallet():
    """Rename a trading wallet. Prevent name collisions and preserve address."""
    try:
        data = request.get_json() or {}
        old_name = data.get('old_name', '').strip()
        new_name = data.get('new_name', '').strip()
        if not old_name or not new_name:
            return jsonify({"error": "Both old_name and new_name are required."}), 400
        cfg = load_config()
        tws = cfg.get('trading_wallets', {})
        if old_name not in tws:
            return jsonify({"error": f"Wallet '{old_name}' not found."}), 404
        if new_name in tws:
            return jsonify({"error": "Target name already exists."}), 400

        # Move entry
        tws[new_name] = tws.pop(old_name)
        save_config(cfg)

        # Update record name in keystore (if present)
        try:
            ks = get_keystore()
            addr = tws[new_name].get('address')
            secret = ks.get_secret(addr)
            ks.add_wallet(id=new_name, name=new_name, address=addr, mnemonic=secret)
        except Exception:
            pass

        return jsonify({"message": "Wallet renamed successfully."})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@config_blueprint.route('/replace_wallet_mnemonic', methods=['POST'])
def replace_wallet_mnemonic():
    """Re-store a mnemonic into the keystore when placeholder '[migrated]' or '[keystore]' prevents backup.
    Body JSON:
      - wallet_type: 'funding' or 'trading'
      - name: required if wallet_type == 'trading'
      - mnemonic: new mnemonic phrase
      - pin: PIN for authorization
    """
    try:
        data = request.get_json() or {}
        wtype = (data.get('wallet_type') or '').strip()
        name = (data.get('name') or '').strip()
        phrase = (data.get('mnemonic') or '').strip()
        pin = (data.get('pin') or '').strip()
        if not phrase:
            return jsonify({"error": "mnemonic required"}), 400
        ks = get_keystore()
        if not ks.verify_pin(pin):
            return jsonify({"error": "PIN verification failed."}), 403
        if not ks.master_key:
            ks.unlock()
        if not ks.master_key:
            return jsonify({"error": "Keystore locked."}), 400
        cfg = load_config()
        if wtype == 'funding':
            fw = cfg.get('funding_wallet', {}).get('Funding', {})
            addr = fw.get('address')
            if not addr:
                return jsonify({"error": "Funding wallet not set."}), 404
            ks.add_wallet(id='Funding', name='Funding', address=addr, mnemonic=phrase)
            # ensure config mnemonic sentinel
            cfg.setdefault('funding_wallet', {})['Funding']['mnemonic'] = '[keystore]'
            save_config(cfg)
            return jsonify({"message": "Funding wallet mnemonic replaced."})
        elif wtype == 'trading':
            if not name:
                return jsonify({"error": "name required for trading wallet."}), 400
            tw = cfg.get('trading_wallets', {}).get(name)
            if not tw:
                return jsonify({"error": "Trading wallet not found."}), 404
            addr = tw.get('address')
            ks.add_wallet(id=name, name=name, address=addr, mnemonic=phrase)
            cfg.get('trading_wallets', {})[name]['mnemonic'] = '[keystore]'
            save_config(cfg)
            return jsonify({"message": f"Trading wallet '{name}' mnemonic replaced."})
        else:
            return jsonify({"error": "wallet_type must be 'funding' or 'trading'"}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500

