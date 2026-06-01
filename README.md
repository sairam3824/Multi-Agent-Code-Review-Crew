# Multi-Agent Code Review Crew

Multi-Agent Code Review Crew is a Python CLI and FastAPI GitHub App service for reviewing pull request diffs with a set of specialized reviewer agents. Each agent focuses on a narrow concern, such as security or test coverage, and a lead reviewer combines the results into one concise Markdown review.

The project is intentionally small and inspectable: reviewer roles live in YAML, orchestration uses `asyncio`, model access is isolated behind a provider interface, and the CLI and webhook server share the same review pipeline.

## Features

- Parallel reviewer agents for security, performance, readability, test coverage, API design, accessibility, and commit hygiene.
- Lead-reviewer pass that deduplicates, ranks, and summarizes findings.
- Local CLI workflow for reviewing any git repository with two available refs.
- FastAPI webhook endpoint for GitHub App `pull_request` events.
- Constrained reviewer tools for changed-file listing, diff lookup, file reading, code search, and optional static checks.
- Token and cost budgeting before and during review runs.

## Project Structure

```text
agents/                  YAML reviewer definitions
server/main.py           FastAPI app and GitHub webhook endpoint
src/agent_loader.py      Loads reviewer YAML files
src/budget.py            Token and cost tracking
src/cli.py               `crew review` command
src/config.py            Environment-driven settings
src/github_app.py        GitHub App integration
src/lead_reviewer.py     Finding dedupe, ranking, and fallback review output
src/models.py            Shared dataclasses
src/orchestrator.py      Parallel review orchestration
src/providers.py         Reviewer provider interface and Anthropic implementation
src/repository.py        Local and remote repository preparation
src/tools.py             Safe reviewer tool execution
tests/                   Unit tests and fixture repositories
```

## Requirements

- Python 3.11 or newer
- Git
- An Anthropic API key for live model reviews

Optional static-analysis tools such as `ruff`, `bandit`, `semgrep`, or `eslint` can be installed in the runtime. If a reviewer requests one that is not installed, the tool reports it as unavailable instead of failing the review.

## Installation

Create a virtual environment and install the package in editable mode:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Set the model configuration:

```bash
export ANTHROPIC_API_KEY="your_api_key"
export REVIEW_MODEL="your_review_model"
export LEAD_MODEL="your_lead_model"
export PER_PR_TOKEN_BUDGET=120000
```

Optional settings:

```bash
export AGENT_DIR="agents"
export LLM_PROVIDER="anthropic"
export MAX_TOOL_TURNS=10
```

## CLI Usage

Review a local repository diff:

```bash
crew review --repo /path/to/repo --base main --head feature-branch
```

The target repository must be a git repository with both refs available. The CLI clones it to a temporary workspace, checks out the head ref, builds a diff against the base ref, estimates cost, runs matching reviewer agents, and prints a consolidated Markdown review.

## GitHub App Usage

Create a GitHub App with these repository permissions:

- Pull requests: read and write
- Contents: read-only
- Metadata: read-only

Subscribe it to the `Pull request` event, then configure:

```bash
export GITHUB_APP_ID="your_app_id"
export GITHUB_APP_PRIVATE_KEY="-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----"
export GITHUB_WEBHOOK_SECRET="your_webhook_secret"
```

Run the webhook server:

```bash
uvicorn server.main:app --reload --port 8000
```

Health check:

```bash
curl http://127.0.0.1:8000/healthz
```

Use this webhook path in the GitHub App settings:

```text
https://your-tunnel-url/webhooks/github
```

The server processes `pull_request.opened` and `pull_request.synchronize` events. Other events are ignored.

## Reviewer Agents

Reviewer definitions are plain YAML files in `agents/`. A reviewer declares its name, system prompt, file globs, severity threshold, and allowed tools.

Example:

```yaml
name: database
system_prompt: |
  Review schema and query changes for migration safety and query correctness.
focus_files:
  - "**/*.sql"
  - "**/migrations/*.py"
severity_threshold: medium
tools:
  - list_changed_files
  - get_diff
  - read_file
  - search_code
```

Available tools:

- `list_changed_files()`
- `get_diff(path)`
- `read_file(path)`
- `search_code(regex)`
- `run_static_check(tool, path)`

Tool calls are rate-limited through `CrewConfig.tool_rate_limits`.

## Testing

Run the test suite:

```bash
pytest
```

The tests cover local orchestration with mocked model responses, accessibility reviewer selection, webhook signature verification, robust model-output parsing, and repository path-safety checks.

## Security Notes

- Reviewer file and static-check tools are constrained to the prepared repository checkout.
- GitHub webhook signatures are verified when `GITHUB_WEBHOOK_SECRET` is configured.
- The live review provider catches model/tool failures per agent so one failed reviewer does not crash the whole run.

## Limitations

- The live provider implementation is Anthropic-only.
- Static checks depend on tools installed in the runtime.
- The output is a review assistant, not a replacement for human code review.
- Forked pull requests may require additional GitHub App permission and fetch handling depending on repository policy.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for the full text.
