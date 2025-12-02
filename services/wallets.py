# services/wallets.py
import os, sys
from utils import DATA_PATH
from typing import Tuple, List
from services.storage import JsonStore
try:
    from services.keystore import get_keystore
except Exception:
    get_keystore = None

# Match your existing config default
CONFIG_FILE  = 'wallets_config.json'
config_store = JsonStore(CONFIG_FILE, default={"funding_wallet": {}, "trading_wallets": {}})

def load_config() -> dict:
    """Return the full wallets config, auto-migrating old schemas if needed."""
    cfg = config_store.read()
    # Attempt keystore migration of plaintext mnemonics if keystore is unlocked
    try:
        if get_keystore:
            ks = get_keystore()
            migrated = ks.migrate_from_json(cfg)
            if migrated:
                # Optionally strip plaintext mnemonics after successful migration
                fw = cfg.get('funding_wallet', {}).get('Funding')
                if fw and 'mnemonic' in fw:
                    fw['mnemonic'] = '[migrated]'
                for name, tw in (cfg.get('trading_wallets', {}) or {}).items():
                    if 'mnemonic' in tw:
                        tw['mnemonic'] = '[migrated]'
                config_store.write(cfg)
    except Exception:
        # Never fail reads due to migration errors
        pass
    return cfg

def get_funding_wallet() -> Tuple[str, str]:
    """Return (address, mnemonic) for the Funding wallet, preferring keystore."""
    cfg = load_config()
    fw = cfg.get('funding_wallet', {}).get('Funding', {})
    address = fw.get('address')
    if not address:
        raise KeyError("No funding wallet set")
    # Try keystore first
    if get_keystore:
        ks = get_keystore()
        try:
            if ks.has_wallet(address):
                return address, ks.get_secret(address)
        except Exception:
            pass
    # Fallback to legacy JSON mnemonic
    if not fw.get('mnemonic') or fw.get('mnemonic') == '[keystore]':
        raise KeyError("Funding wallet mnemonic unavailable")
    return address, fw['mnemonic']

def get_funding_wallet_address() -> str:
    return get_funding_wallet()[0]

def get_funding_wallet_mnemonic() -> str:
    return get_funding_wallet()[1]

def list_trading_wallets() -> List[str]:
    """List all trading‐wallet names."""
    return list(load_config().get('trading_wallets', {}).keys())

def get_trading_wallet(name: str) -> Tuple[str, str]:
    """Return (address, mnemonic) for the named trading wallet, preferring keystore."""
    tw = load_config().get('trading_wallets', {}).get(name)
    if not tw or not tw.get('address'):
        raise KeyError(f"Trading wallet '{name}' not found")
    address = tw['address']
    if get_keystore:
        ks = get_keystore()
        try:
            if ks.has_wallet(address):
                return address, ks.get_secret(address)
        except Exception:
            pass
    if not tw.get('mnemonic') or tw.get('mnemonic') == '[keystore]':
        raise KeyError(f"Trading wallet mnemonic for '{name}' unavailable")
    return address, tw['mnemonic']

def get_trading_wallet_address(name: str) -> str:
    return get_trading_wallet(name)[0]

def get_trading_wallet_mnemonic(name: str) -> str:
    return get_trading_wallet(name)[1]

def get_wallet_mnemonic(address: str) -> str:
    """Given any wallet address (funding or trading), return its mnemonic.
    Prefers keystore; falls back to legacy JSON.
    """
    # Try keystore
    if get_keystore:
        ks = get_keystore()
        try:
            if ks.has_wallet(address):
                return ks.get_secret(address)
        except Exception:
            pass
    cfg = load_config()

    # 1) Check Funding
    fw = cfg.get('funding_wallet', {}).get('Funding', {})
    if fw.get('address') == address:
        return fw['mnemonic']

    # 2) Check trading wallets
    for tw in cfg.get('trading_wallets', {}).values():
        if tw.get('address') == address:
            if tw.get('mnemonic') and tw.get('mnemonic') != '[keystore]':
                return tw['mnemonic']
            break

    raise KeyError(f"Wallet with address {address} not found")
    
def get_wallet_name(address: str) -> str:
    """
    Given any wallet address (funding or trading), return its app‐assigned name.
    Raises KeyError if the address isn’t found.
    """
    cfg = load_config()

    # Check Funding first
    fw = cfg.get('funding_wallet', {}).get('Funding', {})
    if fw.get('address') == address:
        return 'Funding'

    # Then trading wallets by name
    for name, tw in cfg.get('trading_wallets', {}).items():
        if tw.get('address') == address:
            return name

    raise KeyError(f"Wallet name for address {address} not found")

