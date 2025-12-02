import os
import json
import base64
from typing import Optional, Dict, Any, List

try:
    import keyring  # type: ignore
except Exception:
    keyring = None

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # type: ignore
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC  # type: ignore
    from cryptography.hazmat.primitives import hashes  # type: ignore
except Exception:
    AESGCM = None  # type: ignore
    PBKDF2HMAC = None  # type: ignore
    hashes = None  # type: ignore

from utils import DATA_PATH


def _b64e(b: bytes) -> str:
    return base64.b64encode(b).decode('utf-8')


def _b64d(s: str) -> bytes:
    return base64.b64decode(s.encode('utf-8'))


class Keystore:
    """Versioned AES-GCM keystore with optional OS keyring master key.

    Safe to import even if optional deps are missing; methods will no-op gracefully
    and `enabled` will be False when cryptography is unavailable.
    """

    FILE_NAME = os.path.join(DATA_PATH, 'storage', 'keystore.v1.json')
    SERVICE_NAME = 'emd-trader-keystore'

    def __init__(self, profile: Optional[str] = None):
        self.profile = profile or os.getenv('EMD_KEYSTORE_PROFILE', 'default')
        self.mode: Optional[str] = None  # 'keyring' or 'passphrase'
        self.master_key: Optional[bytes] = None
        self.enabled = AESGCM is not None

        # ensure dir
        os.makedirs(os.path.dirname(self.FILE_NAME), exist_ok=True)
        if not os.path.exists(self.FILE_NAME):
            self._write({
                'version': 1,
                'profile': self.profile,
                'records': [],
                'meta': {}
            })

        # try auto-unlock via keyring or env
        self.unlock()

    # ---------- storage helpers ----------
    def _read(self) -> Dict[str, Any]:
        with open(self.FILE_NAME, 'r', encoding='utf-8') as f:
            return json.load(f)

    def _write(self, data: Dict[str, Any]):
        tmp = self.FILE_NAME + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, self.FILE_NAME)

    # ---------- key management ----------
    def unlock(self, passphrase: Optional[str] = None) -> bool:
        """Unlock keystore. Prefer OS keyring; fallback to passphrase env/arg.
        Returns True if unlocked; False otherwise.
        """
        if not self.enabled:
            return False

        # 1) Try OS keyring
        if keyring is not None:
            try:
                k = keyring.get_password(self.SERVICE_NAME, self.profile)
                if k:
                    self.master_key = _b64d(k)
                    self.mode = 'keyring'
                    return True
            except Exception:
                pass

        # 2) Try passphrase (env or provided)
        pw = passphrase or os.getenv('EMD_KEYSTORE_PASSPHRASE')
        if pw:
            # derive global master key via PBKDF2
            data = self._read()
            meta = data.setdefault('meta', {})
            salt_b64 = meta.get('salt')
            if not salt_b64:
                # first time setup: generate salt and store
                import os as _os
                salt = _os.urandom(16)
                meta['salt'] = _b64e(salt)
                # default iterations
                meta['iterations'] = meta.get('iterations', 300_000)
                self._write(data)
            else:
                salt = _b64d(salt_b64)
            iterations = int(meta.get('iterations', 300_000))

            if PBKDF2HMAC is None or hashes is None:
                return False

            kdf = PBKDF2HMAC(
                algorithm=hashes.SHA256(),
                length=32,
                salt=salt,
                iterations=iterations,
            )
            self.master_key = kdf.derive(pw.encode('utf-8'))
            self.mode = 'passphrase'
            return True

        return False

    def setup_keyring(self) -> bool:
        """Generate a random master key and store in OS keyring."""
        if keyring is None or not self.enabled:
            return False
        try:
            import os as _os
            mk = _os.urandom(32)
            keyring.set_password(self.SERVICE_NAME, self.profile, _b64e(mk))
            self.master_key = mk
            self.mode = 'keyring'
            return True
        except Exception:
            return False

    # ---------- PIN ops ----------
    def set_pin(self, pin: str) -> None:
        """Set a 4-8 digit PIN used to authorize viewing mnemonics.
        Stores a salted PBKDF2-HMAC-SHA256 hash in keystore meta.
        """
        if not pin.isdigit() or not (4 <= len(pin) <= 8):
            raise ValueError('PIN must be 4-8 digits')
        import os as _os
        salt = _os.urandom(16)
        iterations = 100_000
        if PBKDF2HMAC is None or hashes is None:
            raise RuntimeError('Cryptography not available')
        kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iterations)
        digest = kdf.derive(pin.encode('utf-8'))
        data = self._read()
        meta = data.setdefault('meta', {})
        meta['pin'] = {
            'salt': _b64e(salt),
            'hash': _b64e(digest),
            'iter': iterations,
        }
        self._write(data)

    def has_pin(self) -> bool:
        data = self._read()
        return bool(data.get('meta', {}).get('pin'))

    def verify_pin(self, pin: str) -> bool:
        data = self._read()
        meta = data.get('meta', {})
        pin_meta = meta.get('pin')
        if not pin_meta:
            return False
        try:
            salt = _b64d(pin_meta['salt'])
            iterations = int(pin_meta.get('iter', 100_000))
            if PBKDF2HMAC is None or hashes is None:
                return False
            kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iterations)
            digest = kdf.derive(pin.encode('utf-8'))
            return _b64e(digest) == pin_meta['hash']
        except Exception:
            return False

    # ---------- record ops ----------
    def list_wallets(self) -> List[Dict[str, Any]]:
        data = self._read()
        return [
            {k: r[k] for k in ['id', 'name', 'address', 'created_at'] if k in r}
            for r in data.get('records', [])
        ]

    def has_wallet(self, address: str) -> bool:
        data = self._read()
        return any(r.get('address') == address for r in data.get('records', []))

    def add_wallet(self, *, id: str, name: str, address: str, mnemonic: str) -> None:
        if not self.master_key or AESGCM is None:
            raise RuntimeError('Keystore not unlocked or crypto unavailable')
        aes = AESGCM(self.master_key)
        import os as _os, time
        nonce = _os.urandom(12)
        ct = aes.encrypt(nonce, mnemonic.encode('utf-8'), None)

        data = self._read()
        # replace if exists
        recs = [r for r in data.get('records', []) if r.get('address') != address]
        recs.append({
            'id': id,
            'name': name,
            'address': address,
            'created_at': int(time.time()),
            'enc': {
                'nonce': _b64e(nonce),
                'ct': _b64e(ct)
            }
        })
        data['records'] = recs
        self._write(data)

    def get_secret(self, address: str) -> str:
        if not self.master_key or AESGCM is None:
            raise RuntimeError('Keystore not unlocked or crypto unavailable')
        data = self._read()
        for r in data.get('records', []):
            if r.get('address') == address:
                nonce = _b64d(r['enc']['nonce'])
                ct = _b64d(r['enc']['ct'])
                aes = AESGCM(self.master_key)
                pt = aes.decrypt(nonce, ct, None)
                return pt.decode('utf-8')
        raise KeyError('Wallet not found in keystore')

    def remove_wallet(self, address: str) -> bool:
        """Remove a wallet record by address. Returns True if removed."""
        data = self._read()
        before = len(data.get('records', []))
        data['records'] = [r for r in data.get('records', []) if r.get('address') != address]
        self._write(data)
        return len(data.get('records', [])) < before

    # ---------- migration ----------
    def migrate_from_json(self, cfg: Dict[str, Any]) -> int:
        """Encrypt any plaintext mnemonics found in the legacy config into keystore.
        Returns number of records migrated.
        """
        if not self.master_key:
            return 0
        count = 0
        # funding
        fw = cfg.get('funding_wallet', {}).get('Funding', {})
        if fw.get('mnemonic') and fw.get('address') \
            and fw.get('mnemonic') not in ('[migrated]', '[keystore]') \
            and not self.has_wallet(fw.get('address')):
            try:
                self.add_wallet(id='Funding', name='Funding', address=fw['address'], mnemonic=fw['mnemonic'])
                count += 1
            except Exception:
                pass
        # trading
        for name, tw in (cfg.get('trading_wallets', {}) or {}).items():
            if tw.get('mnemonic') and tw.get('address') \
                and tw.get('mnemonic') not in ('[migrated]', '[keystore]') \
                and not self.has_wallet(tw.get('address')):
                try:
                    self.add_wallet(id=name, name=name, address=tw['address'], mnemonic=tw['mnemonic'])
                    count += 1
                except Exception:
                    pass
        return count


# Singleton accessor
_KS: Optional[Keystore] = None

def get_keystore() -> Keystore:
    global _KS
    if _KS is None:
        _KS = Keystore()
    return _KS
