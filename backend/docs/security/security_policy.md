# Request and model safeguards

Meridian supports read-only analysis of the retail catalog. The browser sends requests to the same-origin Next.js service. FastAPI authenticates the server-side account key and checks conversation ownership for access to saved chats, retries and ratings.

## From question to result

1. The API screens new conversation titles and chat questions for explicit requests for secrets, instruction overrides or database changes. Recognized requests return `UNSUPPORTED_REQUEST`. This text check can miss unfamiliar wording or flag legitimate questions. Access control and query validation remain necessary for every request.
2. Complete supported questions can use a deterministic plan. A year-only follow-up reuses the previous resolved question only when it matches the immediately preceding plan. Unsupported answers clear that context. A multi-year range needs clarification before a single year can replace it.
3. Free-form model responses must be JSON objects of at most 65,536 characters. Duplicate fields, invalid JSON constants and malformed schema values are rejected. Country filters recognized in a question must survive planning. The service supplies the final explanation when the model cannot produce a query.
4. The SQL builder uses catalog identifiers and bound filter values. The validator checks the generated statement against the approved plan before execution. Use a warehouse identity with read-only access to the required tables.

## Privacy and diagnostics

The API returns a public error code and message. Validation errors use HTTP 422 and omit rejected data. After streaming begins, failures are terminal error events. Use the `X-Request-ID` header to correlate a request with its application log. The application records route templates, status codes and timings. The supplied local runner and backend image disable Uvicorn's separate URL access log.

Saved conversations contain questions, answers and analytical results. A complex follow-up can send recent conversation text and a prior plan to the configured model endpoint. Keep secrets out of prompts, protect database backups, and review the independent logging settings of proxies and external services.

The offline tests cover API error privacy, validation, country filters, unsupported questions, saved history and account isolation. These tests do not constitute a security audit.
