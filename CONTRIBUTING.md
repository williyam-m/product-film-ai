# Contributing to product-film-ai

Thank you for helping. Bug reports, fixes, docs, new recorders and new integrations are all
welcome.

## Before you start

- **Bugs:** open an issue with what you did, what you expected and what happened, plus the
  version (`pfa version`, the server's image or commit), your coding agent and your OS. For a
  film problem, the review page in `.pfa/local/reviews/` (check it holds nothing private) or the
  failed version's error from the studio helps most.
- **Security issues:** never in public. See [SECURITY.md](SECURITY.md).
- **Larger changes** (a new recorder, a new background service, a change to the take manifest,
  the API or the MCP tools): open an issue first so we can agree on the shape before you write it.

## Set up

[docs/development.md](docs/development.md) has the full setup. In short:

```bash
python3 -m venv .venv
.venv/bin/pip install -r server/requirements-dev.txt -e "./agent[agent,dev]"
.venv/bin/pfa install-browser
(cd web && npm ci)
scripts/dev.sh
```

## Checks a change must pass

```bash
ruff check .
(cd server && pytest && python manage.py makemigrations --check --dry-run --settings=pfa_server.test_settings)
(cd agent && pytest)
(cd web && npm run typecheck && npm test)
```

A change to recording, uploading or rendering should also pass the end-to-end MCP session in
[docs/development.md](docs/development.md#end-to-end-runs).

## Guidelines

- **One logical change per pull request**, with tests. A bug fix includes a test that fails
  without it.
- **Coding agents are users.** Tool descriptions, tool answers and API errors are read by agents
  that act on them: say what happened and what to do next, plainly. Add a stable `code` to new
  errors agents might branch on.
- **Keep the agent and the server in step.** The server imports the agent's manifest schema and
  secret scanner. A manifest change needs a compatible default (older agents keep uploading) and
  a test on both sides.
- **Never weaken a safeguard quietly.** Changes to the outbound guard, the secret scan, the
  confirmation code, token scopes or roles need a test for the case they protect against.
- **New MCP tools** go in `agent/pfa/tools.py` (the behaviour) and `agent/pfa/mcp_server.py` (the
  schema, description and annotations), and are listed in `docs/agents/llms.txt`.
- **New settings** go in `server/pfa_server/settings.py` with a safe default, `compose.yaml`,
  `.env.example` and the table in `docs/self-hosting.md`.
- **Migrations** are generated with `makemigrations` and committed with the model change.
- **Style:** ruff for Python (`ruff.toml`); strict TypeScript with 2-space indents
  (`.editorconfig`). Match the code around you.
- **Commits:** a short imperative subject, and a body that explains why.

## License

By contributing you agree that your contributions are licensed under the
[Apache License 2.0](LICENSE).
