# Contributing

Thanks for your interest in improving WeChatPdfExporter.

## Before You Start

- Use GitHub Issues for reproducible bugs and concrete feature requests.
- Use GitHub Discussions for setup questions, usage help, and ideas that still need scoping.
- For large changes, open an issue or discussion before you spend time on implementation.

## Development Setup

This project targets macOS. The `Safari 原网页` export mode also requires Safari remote automation.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python app.py
```

To build the macOS app bundle:

```bash
./build_mac_app.sh --arch arm64
```

Or build the Intel variant:

```bash
./build_mac_app.sh --arch x64
```

## Pull Request Guidelines

- Keep changes focused. Separate refactors from behavior changes when possible.
- Update documentation when the user-facing behavior or setup changes.
- Do not commit generated artifacts from `build/`, `dist/`, or `output/`.
- Include a short verification note in the pull request description.
- If your change affects export fidelity, include before/after notes or screenshots when practical.

## Coding Expectations

- Prefer clear, explicit code over clever shortcuts.
- Preserve the existing user workflow unless the change intentionally improves it.
- Keep platform-specific behavior documented in code comments or README when needed.

## Legal

By contributing, you agree that your contributions will be licensed under the MIT License in this repository.
Only submit code, assets, and documentation that you have the right to share under that license.
