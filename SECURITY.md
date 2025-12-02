# Security Policy

## Supported Versions
The project is in its initial public release phase. Security fixes will be applied to the latest published version.

## Handling of Secrets
- Mnemonics/private keys must never be committed.
- Keystore file (`storage/keystore.v1.json`) is excluded via `.gitignore`.
- Use environment variable `EMD_KEYSTORE_PASSPHRASE` or OS keyring; never store plaintext secrets in files.

## Recommended Tools
You can run secret scanning locally:
```powershell
# Example using gitleaks (if installed)
gitleaks detect --source .
```

## Cryptography
Uses AES-256-GCM for per-wallet encryption and PBKDF2-HMAC-SHA256 for key derivation. Iteration count defaults to >=300k; adjust upward over time for defense against brute force.

## Out-of-Scope
- Compromise of the host OS or user account.
- Issues requiring physical access to unlocked runtime memory.
- Third-party service outages.

Thank you for helping keep EMD Trader secure.
