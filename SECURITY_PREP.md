# Open Source Prep & Sensitive Data Review

## Files to Exclude from Git
Add these to `.gitignore` (already created):
- `storage/keystore.v1.json` (encrypted secrets; never commit)
- `trade_history.json`, `transaction_log.json` (runtime trading logs)
- `wallet_balances.json`, `wallet_balances_bak.json` (runtime balances)
- `trading_status.json` (ephemeral state)
- `update_available.json` (release metadata; regenerated)
- `webview_userdata/` (user/cache data if present)

## Provide Example Configs Instead of Real Ones
Created:
- `wallets_config.example.json`
- `autotrade_settings.example.json`
Publish these; instruct users to copy to real file names and edit.

## Replace / Sanitize Before Initial Commit
- Optionally clear `trade_history.json` → `[]` or remove file.
- Optionally clear `transaction_log.json` → `[]`.
- Ensure no plaintext mnemonics exist (only `[keystore]`).
- Confirm keystore file contains only encrypted records; exclude from repo.

## Environment Variables / Secrets
- Use `EMD_KEYSTORE_PASSPHRASE` only at runtime; never commit .env with real values.
- Avoid printing mnemonic/private key in logs—verify logging paths.

## Cryptography
- AES‑GCM w/ random nonce is good; ensure dependency versions are current (`cryptography`, `keyring`).
- PBKDF2 iterations: consider 300k+ on modern hardware (configurable).

## Recommended Next Hardening Steps
1. Add automated secret scan (e.g., gitleaks / pre‑commit hook).
2. Add `SECURITY.md` with disclosure policy.
3. Add license file (e.g., MIT or Apache‑2.0) prior to public release.
4. Document upgrade/migration path (keystore format versioning).
5. Consider rate limiting mnemonic reveal endpoints.

## Initial Commit Checklist
- [ ] `.gitignore` present and includes sensitive runtime data
- [ ] Example config files only; real runtime JSON removed or emptied
- [ ] README updated with security & setup notes
- [ ] License selected and added (`LICENSE` file)
- [ ] Dependencies pinned (add `requirements.txt` if missing)
- [ ] No secrets in git history (rewrite if accidental leaks occurred)
- [ ] Add basic CONTRIBUTING.md (optional)

## Validation Before Publishing
Run:
```powershell
Get-ChildItem -File | Select-String -Pattern "mnemonic" -SimpleMatch
```
Verify results show only source references, not real secret phrases.
