# Meridian server routes

The browser calls Next.js on the same origin. Next.js selects the FastAPI key for the signed-in account. The browser never supplies an owner ID or a backend credential.

## Live accounts

Set the following values in `frontend/.env.local` and restart Next.js. Never commit that file or use a `NEXT_PUBLIC_` prefix.

| Variable | Purpose |
| --- | --- |
| `BI_BACKEND_URL` | Trusted FastAPI origin, default `http://127.0.0.1:8002`. Omit the `/api/v1` path. Use port 8001 for Docker development or 8000 for a direct local server. |
| `BI_API_KEY_USER_A` | The backend's `API_KEY_USER_A` value, at least 32 characters. |
| `BI_PASSWORD_USER_A` | A separate, strong frontend password for `user_a`. |
| `BI_API_KEY_USER_B` | The backend's distinct `API_KEY_USER_B` value. |
| `BI_PASSWORD_USER_B` | A separate, strong frontend password for `user_b`. |

Configure either complete pair or both. Duplicated API keys disable live access because FastAPI would resolve both users to the first owner. Keep FastAPI on a private network. It requires an account key for chat, conversations, the metric catalog and structured queries. The health check remains public.

## Session

The response shape is `{ configured: boolean, user: "user_a" | "user_b" | null }`.

- `GET /api/session` reports whether accounts are configured and whether this browser has an unexpired session.
- `POST /api/session` accepts a JSON object with `username` and `password`. A successful password check triggers a read-only `GET /api/v1/conversations?limit=1` to verify the backend credential. Only the session state returns to the browser.
- `DELETE /api/session` expires this browser's cookie. The app accepts same-origin mutations with an `Origin` header. Send `Content-Type: application/json` on POST and PUT requests.

Cookies are signed, HttpOnly, SameSite Strict, scoped to `/api` and Secure over HTTPS. They expire in eight hours. Logout removes the browser copy. Rotate either secret to invalidate all outstanding cookies for that account. The local login throttle allows ten failures per account per minute per server process. For public deployment, enforce HTTPS, preserve the external host and scheme at the reverse proxy and use centralized identity and rate limiting.

## Analytics

Every route below requires a session. The server sends only its selected `X-API-Key` and a JSON content type, rejects redirects and disables response caching. The proxy uses the existing FastAPI request and success schemas.

| Method | Path | Use |
| --- | --- | --- |
| GET | `/api/v1/health` | Check FastAPI status. |
| GET | `/api/v1/health/ready` | Verify PostgreSQL connectivity and the migrated chat schema. |
| GET | `/api/v1/analytics/metrics` | List approved metrics. |
| POST | `/api/v1/analytics/query` | Submit a metric, start date and exclusive end date. |
| POST | `/api/v1/conversations` | Create a thread before the first question. |
| GET | `/api/v1/conversations` | List recent threads. |
| GET | `/api/v1/conversations/{uuid}` | Load thread details. |
| GET | `/api/v1/conversations/{uuid}/messages` | Read message history. |
| PUT | `/api/v1/conversations/{uuid}/messages/{message_uuid}/feedback` | Rate a saved assistant answer. Send `{"rating":"up"}`, `{"rating":"down"}` or `{"rating":null}` to clear the rating. The response contains the saved rating. |
| POST | `/api/v1/chat` | Send a question and its conversation ID. |
| POST | `/api/v1/chat/stream` | Send the same JSON as `/chat` and receive progress while the answer runs. |

The two list routes accept an optional `limit` from 1 to 100. JSON bodies are capped at 16 KiB. GET and PUT requests time out after 15 seconds. POST requests to FastAPI time out after 120 seconds, including time spent streaming.

The stream uses `text/event-stream`. Each `progress` event contains a JSON object such as `{"stage":"querying"}`. Ignore heartbeat comments. A single `result` event carries the complete chat response, including `message_id` for a saved answer. A terminal `error` event carries only an HTTP status and error code. The browser maps these to a user-facing message. Keep buffering and response transformations disabled for this route on any reverse proxy.

HTTP errors return `{ detail: { code, message } }`. The proxy passes through `X-Request-ID` and `X-Response-Time-MS` when available. On 401, sign in again. Cancelling a browser request aborts the upstream fetch and closes any open stream. The app checks history for the original `client_request_id` UUID before retrying. It reuses that ID for the same interrupted question in the same conversation, so FastAPI can return an answer saved during the retry. Edited questions and intentional repeats after success get a fresh UUID.

Run `npm test` from `frontend/` to exercise the handlers with mocked FastAPI responses and disposable credentials.
