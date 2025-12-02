# Contributing

Thanks for your interest in improving EMD Trader!

## Getting Started
1. Fork the repository.
2. Create a feature branch: `git checkout -b feature/my-change`.
3. Install dependencies from `requirements.txt`.
4. Run the app: `python app.py`

## Pull Requests
- Keep PRs focused; one logical change per PR.
- Include rationale and any security implications.
- Update docs (README / SECURITY.md) if behavior changes.

## Coding Guidelines
- Prefer small, composable functions.
- Avoid logging secrets or mnemonics.
- Use descriptive variable names; avoid single letters.
- Keep dependencies minimal.

## Tests
Add tests where practical (future test harness TBD). For now ensure manual flows work:
- Wallet creation/import
- Quote retrieval & swap execution
- Autotrade loop starting without exceptions

## Commit Hygiene
- No committed secrets or keystore files.
- Run a secret scan before pushing (e.g. gitleaks).

## Security
If you find a vulnerability, follow `SECURITY.md` instead of opening a public issue.

## License
By contributing you agree your changes are licensed under the MIT License.
