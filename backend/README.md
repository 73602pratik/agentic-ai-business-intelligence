# Meridian backend

FastAPI serves the analytics API. PostgreSQL stores conversation history and ownership. Databricks provides the retail warehouse and model endpoint. A new PostgreSQL database contains no retail transactions.

## Local setup in Git Bash

Run these commands from the repository root. Install uv and make a PostgreSQL server available first. The project uses Python 3.12. The container and CI use PostgreSQL 18.

```bash
cd backend
uv sync --locked --python 3.12
cp -n .env.example .env
```

Edit `backend/.env` in your editor. Keep one definition of each variable.

| Settings | What to enter |
| --- | --- |
| `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | An existing database and login with permission to apply migrations. The example targets local PostgreSQL on port 5432. |
| `API_KEY_USER_A`, `API_KEY_USER_B` | Two distinct random keys of at least 32 characters. Each maps to a separate conversation owner. |
| Databricks connection and model | Use the values described below. |
| `QUERY_CACHE_ENABLED` | Disabled by default. Keep it off when measuring uncached responses. |

To generate one random key locally, run `uv run python -c "import secrets; print(secrets.token_hex(32))"`. Run it separately for each account. Do not share the output. The browser uses separate passwords generated during [frontend setup](../README.md#local-development).

After configuring PostgreSQL, run the following from `backend/`.

```bash
uv run alembic upgrade head
uv run alembic current
cd ..
```

Continue with [local development](../README.md#local-development) to launch both services. To run only the API, execute `uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log` from `backend/`.

## Databricks prerequisites

- `DATABRICKS_SERVER_HOSTNAME` is the workspace hostname without a protocol or path.
- `DATABRICKS_HTTP_PATH` is the SQL warehouse HTTP path. The identity needs warehouse access and read access to the five tables in the [catalog](app/semantic/catalog.yaml) under `workspace.retail_gold`.
- `LLM_DATABRICKS_ENDPOINT` is the model endpoint identifier used through the workspace gateway. Grant the identity permission to query it.
- For local CLI authentication, use `cli` for both `DATABRICKS_AUTH_TYPE` and `LLM_DATABRICKS_AUTH`. Set `LLM_DATABRICKS_PROFILE` to your signed-in profile. If the example profile expires, run `databricks auth login --profile retail-bi` in Git Bash and finish the browser sign-in.
- For a token, set both authentication modes to `pat` and supply `DATABRICKS_TOKEN`. The [production Compose stack](../README.md#private-deployment) sets the two modes automatically.

The raw dataset is not bundled with the API. The warehouse tables must already exist. The [frontend demo](../README.md#demo) runs independently of Databricks.

## API and tests

Use [OpenAPI docs](http://127.0.0.1:8000/docs) when running locally. The metric catalog, structured query, conversation and chat endpoints require `X-API-Key`. The [frontend proxy](../frontend/src/lib/server/README.md) handles this header for browser requests.

The direct API offers two probes without an account key. `GET /api/v1/health` checks the process. `GET /api/v1/health/ready` also checks PostgreSQL and the columns used for conversation ownership and saved responses. It returns HTTP 503 if the database or schema is unavailable. Neither probe calls Databricks. Match `X-Request-ID` to the backend timing log to see the route template, status and duration.

### Streaming chat and feedback

Apply `uv run alembic upgrade head` before upgrading an existing server. Revision `6a17edf3dc81` adds a nullable rating to messages. Existing answers start unrated.

Both `POST /api/v1/chat` and `POST /api/v1/chat/stream` accept a JSON question and an optional conversation ID. With a conversation, include a fresh `client_request_id` UUID for each new question. Use the same UUID and question when retrying an interrupted submission so the service can return an already saved answer. Reusing that UUID for a different question in the same conversation produces a conflict.

The streaming route sends server-sent events. Authenticate and check the HTTP status first. Each `progress` event names a workflow stage. Ignore heartbeat comments. A `result` event contains the complete chat response, including the saved assistant's `message_id`. An `error` event ends the stream with a status and code. Disconnecting requests cancellation of the active SQL cursor and stops subsequent work at the next checkpoint. An in-flight model call or database commit may still complete.

Send `PUT /api/v1/conversations/{conversation_id}/messages/{message_id}/feedback` with `{"rating":"up"}`, `{"rating":"down"}` or `{"rating":null}` to clear a rating. Only the conversation owner can rate a saved assistant message. Read the current rating from the message history. Ratings leave conversation order unchanged.

### Tests

From `backend/`, run the default tests without external queries.

```bash
uv run ruff check --select E9,F63,F7,F82 app tests
uv run pytest -q
```

The integration suite uses a running API and creates conversations. The [CI workflow](../.github/workflows/backend-ci.yml) shows how to run it against a disposable PostgreSQL database with temporary keys. Keep `BI_RUN_LIVE_CHAT` and `BI_RUN_AGENT_EVAL` disabled unless you intend to use Databricks.

### Retail benchmarks

From `backend/` in Git Bash, run the [37 questions](evaluations/benchmark_questions.json) locally with the existing `../data_engineering/data/raw/online_retail_ii.parquet` file. The file is excluded from Git. The optional DuckDB dependency is only used for local evaluation.

```bash
BI_RUN_LOCAL_BENCHMARKS=1 BI_RUN_AGENT_EVAL=0 uv run --with duckdb python -m pytest -q tests/test_agent_evaluation.py
```

The [local runner](evaluations/local_retail.py) reconstructs the required retail tables in memory, disables the chat cache and fails on unexpected model calls. It runs the chat workflow and validated SQL without a server, warehouse or saved conversation. Results measure these specific questions on the local data. They do not measure general model accuracy or verify Databricks connectivity.

To check the same cases against a running API, set `BI_TEST_API_KEY` privately and disable its query cache. The default API is `http://127.0.0.1:8000`. Use `BI_TEST_BASE_URL` only for a trusted backend. This option can incur Databricks charges.

```bash
BI_RUN_LOCAL_BENCHMARKS=0 BI_RUN_AGENT_EVAL=1 uv run python -m pytest -q tests/test_agent_evaluation.py
```

Use the [frontend model check](../frontend/README.md#quality-checks) to exercise free-form model planning separately. See [request and model safeguards](docs/security/security_policy.md) for the validation rules and limitations.

## Troubleshooting

| Symptom | First check |
| --- | --- |
| Login fails | Confirm that the two API keys are distinct, match the frontend environment and are at least 32 characters long. Verify the migration revision. |
| The catalog loads but a query fails | Check the warehouse HTTP path, credentials, table access and warehouse status. |
| Simple totals work but complex questions fail | Verify the model endpoint, profile or token and model access. Explicit totals can skip the model. |
| Port 3000 or 8000 is occupied | Reuse the running workspace, or stop its original terminal with Ctrl+C before starting another copy. |
