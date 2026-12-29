# Meridian | Agentic Business Intelligence

[![Meridian CI](https://github.com/73602pratik/agentic-ai-business-intelligence/actions/workflows/backend-ci.yml/badge.svg)](https://github.com/73602pratik/agentic-ai-business-intelligence/actions/workflows/backend-ci.yml)

Ask questions about retail sales, products and customers. Inspect the result as a chart, a table or SQL, then ask a follow-up or export a CSV.

**Try it** — Ask “Show monthly net revenue from January to November 2011.” Then ask “What about 2010?” Each result should cover the same eleven months. The Online Retail II dataset ends on 9 December 2011, so December is incomplete.

Live chat shows progress as Meridian plans a query, runs it and saves the answer. Choose **Stop waiting** to request cancellation. If the connection drops, **Try again** checks for a saved answer first. Rate any answer with **Helpful** or **Not helpful** and select the same rating again to clear it. Live feedback stays with the conversation. Demo feedback stays in this browser.

## Customer analytics

Choose **New chat → Customer segments** to explore recency, frequency and monetary value (RFM). The **Metric explorer** also offers seven customer measures alongside unique purchasing customers. Both views count known customers with at least one sale in the selected period. Separate lines on one invoice count as one purchase. Cancellation credits reduce net spend without adding purchases or resetting recency.

| Try asking | What the answer measures |
| --- | --- |
| Show repeat customer rate in 2011. | The percentage of buyers with at least two distinct sales invoices in the period. |
| Show customer retention rate from January to November 2011. | The percentage of buyers from January–November 2010 who also purchased in January–November 2011. |
| Show inactive customers in 2011. | Buyers whose most recent purchase was at least 90 days before the last covered day. |
| Show RFM segments in 2011. | Each buyer appears once. Inactive takes precedence. Among the remaining buyers, repeat buyers with at least £1,000 in net spend are High value. The others fall into Repeat or One-time. |
| Show the top five customers by net revenue in 2011. | Buyers ranked by net spend. Purchase frequency and recency are also available. The demo uses anonymous ranks. |

Annual 2011 retention compares 1 January–9 December in both years. A missing or overlapping prior period produces **No data**. For example, annual 2010 retention is unavailable because coverage starts in December 2009. A measured 0% means a prior group existed and none of those buyers returned.

## Accuracy checks

In live chat, try “Show monthly net revenue in France from January to November 2011.” Follow with “What about 2010?” and “How about 2011?” Each answer should keep France and the same eleven months. For “Show the top five customers by net revenue in the UK in 2011,” Meridian applies the UK filter to both sales and credits before ranking the buyers.

The [retail benchmark](backend/README.md#retail-benchmarks) checks 37 questions against the local Online Retail II file or a configured warehouse. It covers historical results, forecasts, customer metrics and unavailable requests. Free-form model planning has a separate opt-in check.

## Choose a starting point

| Goal | What you need | Instructions |
| --- | --- | --- |
| Explore the demo | Node.js 22.14+ and npm | [Demo](#demo) |
| Work on the live app | Node.js, uv, Python 3.12, PostgreSQL and Databricks | [Local development](#local-development) |
| Run the production build on one host | Docker Compose v2+, Node.js for first-time setup, Databricks | [Private deployment](#private-deployment) |

Run commands from the repository root in Git Bash. On a new machine, start with the demo.

## Demo

```bash
npm --prefix frontend ci
npm --prefix frontend run dev
```

Open [Meridian](http://127.0.0.1:3000). The demo uses local aggregates and browser storage. It works without a database or API key. An existing live session may need to be signed out first. Stop the server with **Ctrl+C** before starting another mode.

## Local development

1. Follow the [backend setup](backend/README.md) to configure the database, keys, warehouse and model. Run the migrations before signing in.
2. Install the frontend dependencies and create the private sign-in file once.

```bash
npm --prefix frontend ci
npm --prefix frontend run setup:local
```

3. Start both services in **one terminal**.

```bash
npm --prefix frontend run dev:full
```

Open [Meridian](http://127.0.0.1:3000) and sign in as `user_a` or `user_b` with the corresponding `BI_PASSWORD_USER_*` from `frontend/.env.local`. The [API health endpoint](http://127.0.0.1:8000/api/v1/health) reports service availability. A live question also requires warehouse access.

On later runs, only the start command is needed. If a port is occupied, check the existing terminal first. Run checks in a second terminal. See the [workspace guide](frontend/README.md) for browser shortcuts, other backend ports and live tests.

## Private deployment

The Compose stack runs a standalone Next.js server, FastAPI and PostgreSQL 18. A one-off migration service applies Alembic revisions before FastAPI starts. Only the frontend is published, on `127.0.0.1:3000` by default.

**First start** — Generate separate passwords and API keys for this installation. The command refuses to overwrite an existing file.

```bash
npm --prefix frontend run setup:production
```

Edit the generated `.env.production` in the repository root. Set `DATABRICKS_SERVER_HOSTNAME`, `DATABRICKS_HTTP_PATH`, `LLM_DATABRICKS_ENDPOINT` and `DATABRICKS_TOKEN`. See [Databricks prerequisites](backend/README.md#databricks-prerequisites). Use the generated `BI_PASSWORD_USER_A` and `BI_PASSWORD_USER_B` for the two live accounts. Keep this file private and outside version control.

**Validate and start** — Use a clean shell because exported variables take precedence over the environment file. Run the following commands in the same Git Bash session.

```bash
dc() { docker compose --env-file .env.production -f compose.production.yaml "$@"; }
dc config --quiet
dc up --build -d --wait
dc ps -a
```

The migration service should exit with code 0. Check that the other three services are healthy. Open [Meridian](http://127.0.0.1:3000). For a different host port, set `MERIDIAN_PORT` in `.env.production` before startup.

**Verify the deployment** — From the repository root in Git Bash, run the first command after each release. It checks both sign-ins, the production environment, the migrated database and the metric catalog. It leaves chat history unchanged and makes no Databricks calls.

```bash
BI_TARGET=production npm --prefix frontend run check:live -- --ready
```

Run the next command once to test real warehouse data and model planning. It creates one saved conversation and can incur Databricks charges. The [browser checks](frontend/README.md#quality-checks) can then reopen the result.

```bash
BI_TARGET=production npm --prefix frontend run check:live -- --model
```

**Monitor** — Use `dc ps -a` and `dc logs --tail=60 migrate backend frontend` in the same shell. The backend probe checks PostgreSQL every 10 seconds without starting the warehouse. A failure during startup can indicate a failed migration. If readiness passes but a query fails, use the reported request ID to find the matching backend entry. Check SQL warehouse access for a failed annual benchmark and model endpoint permissions for a failed model request. Keep logs private.

**Updates and recovery** — Back up PostgreSQL and verify a restore before applying a release with migrations. Rebuild from the reviewed commit with `dc up --build -d --wait`. To stop, use `dc down`. The named PostgreSQL volume persists. Avoid `down -v` on a data-bearing deployment. Rolling back code does not undo migrations.

This configuration targets a trusted private host. Before offering public access, terminate HTTPS at a trusted reverse proxy, preserve the external host and scheme, configure centralized identity and request limits, and establish backup and monitoring procedures. The two built-in accounts are for a controlled deployment.

## How a question runs

1. The [Next.js server](frontend/src/lib/server/README.md) checks the session and supplies the appropriate account key to FastAPI.
2. The supervisor recognizes explicit metric requests. More complex questions use the configured model for routing and planning.
3. The [semantic catalog](backend/app/semantic/catalog.yaml) defines the approved metrics and dimensions. The query engine validates the plan and parameterized SQL before execution on Databricks.
4. PostgreSQL keeps each account's conversations. The frontend renders the answer, including coverage limitations and supporting rows.

## Quality checks

[Meridian CI](.github/workflows/backend-ci.yml) runs on pull requests to `main` and pushes to `main`. It checks Python code, PostgreSQL migrations, API behavior, account isolation, frontend linting, TypeScript, unit tests, the production build and desktop and mobile browser flows. It also validates the Compose configuration with temporary credentials. Live Databricks checks are opt-in and can incur charges.

The demo uses precomputed aggregates from [Online Retail II](https://doi.org/10.24432/C5CG6D) by Daqing Chen, UCI Machine Learning Repository, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Reproduction instructions](frontend/README.md#demo-data) describe the local source file and transformation.
