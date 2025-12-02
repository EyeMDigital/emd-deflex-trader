# EMD Trader — Security & Wallet Keystore
## Disclaimer

This project is shared openly as software I built for my own use. I’m happy to share it and will provide help when I can, but:

- No guarantees: I do not guarantee performance, feature availability, or the cadence of updates.
- No warranties: The software is provided “as is”, without any express or implied warranties.
- No liability: I assume no liability for financial losses, trading outcomes, or any damages arising from use of this software.

Use at your own risk. Review the code, test in a safe environment, and decide if it meets your needs before relying on it.


This app is being prepared for open source distribution. Secrets (mnemonics and private keys) are never stored in plaintext and are only decrypted in memory when needed. The goals are:

- Protect user wallets on disk using strong, audited primitives
- Support local desktop and server deployments
- Allow unattended (headless) auto‑trading while keeping secrets safe

## Keystore Design (Planned/Implementing)

- Format: `storage/keystore.v1.json` (versioned). Contains only encrypted payloads and non‑sensitive metadata (e.g., public addresses). Atomic write‑then‑rename updates.
- Encryption: AES‑256‑GCM with a 96‑bit random nonce per record. Integrity is enforced by GCM’s authentication tag.
- KDF: PBKDF2‑HMAC‑SHA256 with per‑profile salt and high iteration count (e.g., 200k–500k) when deriving from a user passphrase. No plaintext passphrases are written to disk.
- Key management:
  - Primary: OS keyring managed master key (Windows Credential Manager/DPAPI, macOS Keychain, Linux Secret Service). The app stores a random master key inside the OS keyring and retrieves it on startup.
  - Fallback: Passphrase‑derived master key. On unlock, the user enters a passphrase; the app derives the master key via PBKDF2 and decrypts the keystore. The passphrase is never persisted; only the salt + iteration count are stored.
- Records: each wallet has `{ id, name, address, created_at, enc: { nonce, ciphertext, tag }, kdf?: { salt, iterations } }`.

## Headless Autotrade (Unattended)

Autotrade requires signing without user prompts.

- With OS keyring: The service auto‑unlocks using the OS‑protected master key under the same account, enabling signing when triggers fire.
- With passphrase mode: Provide the passphrase securely at process start (e.g., environment variable injected by the service manager, or stored in OS keyring). The app derives the key on boot, unlocks, and proceeds.

Recommended for servers: run under a dedicated user and rely on the OS keyring. If the platform lacks a keyring, inject `EMD_KEYSTORE_PASSPHRASE` via the service configuration (never hard‑code it in files).

### Example (Windows PowerShell — service or scheduled task)

```powershell
# One‑time: set environment variable for the service account
[System.Environment]::SetEnvironmentVariable('EMD_KEYSTORE_PASSPHRASE','<your strong passphrase>','User')

# Start the app (the app will derive the key on boot)
python .\app.py
```

Alternatively, rely on Windows Credential Manager via the `keyring` Python library—no env var needed.

## Wallet Operations

- Create wallet: Generates a new mnemonic locally; stores the encrypted secret in the keystore.
- Import wallet: Accepts an existing mnemonic; encrypts and stores it.
- Reveal mnemonic: Available only when unlocked; shows temporarily and never writes plaintext to disk.
- Delete wallet: Removes the encrypted record; does not affect network state.

## Backups & Recovery

- Encrypted backup: Export the keystore as an encrypted `.json` file. Restore by providing the same master key (OS keyring) or passphrase.
- Plaintext backup: Users may reveal mnemonic for an offline, paper backup. The app never writes mnemonics to disk.
- Integrity: AES‑GCM tag is verified on every decryption. Failed verification blocks loading.

## Migration From JSON - If you used previous Folk Router powered app

On first run after upgrading, the app can import existing wallet data from `wallets_config.json`:

1. App reads the plaintext wallet only to encrypt it into the keystore (once).
2. App removes or archives the old plaintext file after successful migration.
3. Example configuration files are provided (`wallets_config.example.json`, `autotrade_settings.example.json`). Copy and rename them to create real configs without exposing secrets:
  ```powershell
  Copy-Item wallets_config.example.json wallets_config.json
  Copy-Item autotrade_settings.example.json autotrade_settings.json
  ```
  Then edit addresses and trade parameters locally.

## Threat Model & Limitations

- Protects against casual file inspection, malware that cannot access your OS key store, and accidental leaks.
- If an attacker can execute code under your account and read process memory, they can potentially extract secrets while the app is unlocked—run on trusted machines and accounts only.
- Passphrase security depends on your passphrase strength; prefer OS keyring when available.

## Configuration

- `EMD_KEYSTORE_PROFILE` (optional): profile name to isolate keystores per environment.
- `EMD_KEYSTORE_PASSPHRASE` (optional): passphrase to derive the master key when no OS keyring is present (headless).

## Implementation Notes

- Dependencies (to be added): `cryptography`, `keyring`.
- Module: `services/keystore.py` will provide `unlock()`, `add_wallet()`, `list_wallets()`, `get_secret()`, `remove_wallet()`, `backup()`, and `restore()`.
- Integration: `services/wallets.py` will switch from plaintext JSON to keystore APIs. Signing paths request decrypted keys from the keystore only when needed.

## Running Locally

```powershell
# Optional: set passphrase for headless mode
[System.Environment]::SetEnvironmentVariable('EMD_KEYSTORE_PASSPHRASE','<pass>', 'User')

# Install dependencies
pip install -r requirements.txt

# Start the API/server
python .\app.py

# (Optional) Launch desktop UI wrapper
python .\gui.py
```

## Server Deployment Tips

- Use a dedicated OS user; keep file permissions tight on `storage/`.
- Prefer OS keyring; for containers, consider a host‑level keyring or a secrets manager.
- Monitor logs; never echo mnemonics or private keys.

----

Questions or suggestions about the security model are welcome—please open an issue or PR (see `CONTRIBUTING.md`).