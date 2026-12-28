# Meridian · Agentic business intelligence

Next.js, TypeScript, Tailwind CSS and Recharts provide a chat workspace for the existing FastAPI application. All frontend configuration, scripts and tests live here. Node.js 22.14 or newer is required.

## Use the local app

Open [Meridian](http://127.0.0.1:3000). The first conversation uses local, precomputed data. Choose **Sign in** and enter `user_a` or `user_b`. Their passwords are the corresponding `BI_PASSWORD_USER_A` and `BI_PASSWORD_USER_B` entries in your private `frontend/.env.local`. Keep the file out of source control. Backend API keys are for the server only.

* **New chat** starts a conversation on the first submitted question. Try “Show monthly net revenue from January to November 2011.” Then ask “What about 2010?”
* **Search chats** searches the loaded titles. **Saved chats** stores shortcuts on this device, separated by account. The API exposes up to 100 recent conversations and 100 recent messages per conversation.
* **Chart**, **Table** and **SQL** show the same result. Switch between line and bar charts, expand the result, sort rows or download the returned data. Forecast tables separate actual values from estimates.
* **Key insights** expands the service's findings and recommendations. Select the agent name for the interpreted question, plan, date window, result count, cache state and query duration.
* **Metric explorer** sends a structured request for a selected metric and period. In live mode, click **Run query** to use the warehouse. **Ask in chat** sends the question into the active conversation.
* Live questions show the current step, including when the warehouse is running. **Stop waiting** closes the stream and requests cancellation. Work already in progress can finish. The app checks for a saved answer after an interruption and again before **Try again**. Use **Edit question** to change the prompt.
* Choose **Helpful** or **Not helpful** below an answer. Select the same rating again to clear it. Your live ratings are stored with the conversation. Demo ratings stay in the current browser.
* Press Ctrl+K to search, Enter to send and Shift+Enter for a new line.

## Start both services

Complete the [backend setup](../backend/README.md) first. From the repository root, run the following in Git Bash or PowerShell.

```bash
cd frontend
npm ci
# First setup only, skip this if .env.local already exists
npm run setup:local
npm run dev:full
```

The setup script reads just the two API keys it needs from `../backend/.env`, generates two different local sign-in passwords and writes `.env.local` once. It refuses to overwrite an existing file. If you rotate a backend key, update the matching frontend variable manually. The combined runner launches the existing virtual environment's Python with bytecode writes disabled on port 8000 and Next.js on port 3000. Both listen on loopback. Stop them together with Ctrl+C.

For a production build on the same workstation run `npm run build` followed by `npm run start:full`. When FastAPI is already running, use `npm run dev` or `npm start` to launch just Next.js. For a demo without the backend, run `npm ci` and `npm run dev` with no environment file.

## Other backends and deployment

For the full private Docker stack, follow the [deployment guide](../README.md#private-deployment). Its generated root `.env.production` is independent of `frontend/.env.local`. The following ports apply when running Next.js on the workstation.

| Backend | BI_BACKEND_URL | Key source |
| --- | --- | --- |
| Local Python | http://127.0.0.1:8000 | Local backend environment |
| Development Docker | http://127.0.0.1:8001 | Development container environment |
| Staging Docker | http://127.0.0.1:8002 | Staging container environment |

Copy `.env.example` to `.env.local` for manual configuration, or use `npm run setup:local -- --staging` on first setup for staging. Set the correct URL and keys for that environment, then restart Next.js. A healthy FastAPI endpoint does not establish Databricks connectivity. The existing staging container needs a valid Databricks credential for both SQL and model inference. A 403 with “Invalid Token” from Databricks calls for a refreshed credential in the backend deployment.

Browsers use same-origin Next.js routes. Next.js verifies a signed HttpOnly session and forwards the appropriate account's API key to FastAPI. Sessions last eight hours. Credentials never need a `NEXT_PUBLIC_` prefix. The two local accounts are intended for development. For public deployment use a trusted identity provider, HTTPS, centralized rate limiting and a private FastAPI service. See [server routes and authentication](src/lib/server/README.md).

## Quality checks

From `frontend/` in Git Bash, run the standard checks.

```bash
npm run lint
npm run typecheck
npm test
npm run build
npm run test:e2e
```

The browser tests use installed Google Chrome on Windows. Other platforms default to Playwright Chromium, installed with `npx playwright install chromium`. By default the tests start or reuse a workstation build on port 3000. Set `BI_TARGET=production` for the running private Docker deployment. Both test commands then read the root `.env.production` and use its loopback port. Playwright will not start a fallback server.

With the full stack running, check sign-in, API health, PostgreSQL and the catalog without querying Databricks. The second command also tests the live sign-in and sign-out controls in a browser.

```bash
BI_TARGET=production npm run check:live -- --ready
BI_TARGET=production BI_LIVE_BROWSER=ready npm run test:e2e
```

To test real data, run the following commands for the same deployment. Omit `BI_TARGET=production` on both commands for local development. The HTTP check creates a saved conversation, verifies the 2011 annual benchmark, checks each monthly result from January through November in 2011 and 2010, and confirms that the other account cannot read the saved exchange. The optional `--model` flag adds a separate UK product ranking to exercise model planning. These queries can incur charges. The browser test reopens the saved chart and checks a table value.

```bash
BI_TARGET=production npm run check:live -- --model
BI_TARGET=production BI_LIVE_BROWSER=1 npm run test:e2e
```

For Phase 24, run `npm run check:live -- --customers` against the local stack. This includes the standard live queries and saved conversation, then compares the repeat rate, January–November retention, RFM counts and top five customer values with the local aggregates. These checks can incur Databricks charges. Use `--ready` alone to check authentication, storage and the expanded catalog without starting the warehouse. The local checks and browser tests respect `PORT` when an alternate Next.js server is running.

To check streaming and feedback against the local warehouse connection, run `BI_LIVE_BROWSER=stream npm run test:e2e -- --grep "stream an answer"`. This optional test creates one saved conversation, queries 2011 repeat customers, checks the result of 2,717, reloads the rating and then clears it. It can incur Databricks charges.

The timing table shows the full HTTP round trip, FastAPI processing and the warehouse portion of chat queries, in milliseconds. The durations overlap. A dash indicates an unavailable measurement. The expected 404 for the other account confirms isolation. A failed step exits with a nonzero status.

## Demo data

Aggregated from [Online Retail II](https://doi.org/10.24432/C5CG6D), Daqing Chen, UCI Machine Learning Repository, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Coverage runs from 1 December 2009 through 9 December 2011. December 2011 is partial. The example chart compares complete months only. No raw invoice or customer records ship with the UI.

The demo handles a limited set of questions using deterministic rules. It shows equivalent SQL for inspection. Forecasts use local validation and test periods. Demo messages and bookmarks remain in browser storage. Live chat history is retrieved from FastAPI. Live failures surface explicitly and never substitute demo values.

The [customer metrics](../README.md#customer-analytics) cover individual months, calendar quarters, full years and January–November of 2010 and 2011, plus December 2009. Rankings use the ten largest values for each measure independently, for full years and January–November. No buyer identifier links ranks across measures. Customer metrics use distinct buyers from each period, so adding monthly counts will overstate the annual total when buyers return.

To reproduce the aggregates with Python and DuckDB available, run `python scripts/aggregate_sample.py` from here. It reads the existing local Parquet file, reconciles overlapping sheets, checks both annual benchmark amounts and replaces only `src/lib/sample/aggregates.json`.
