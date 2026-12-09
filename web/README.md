# nl2sql agent: web interface

Angular app for the agent. It sends questions to the FastAPI backend and shows
the answer, the final SQL (highlighted), every query the agent tried
(including the ones the guardrails stopped) and the result table.

```bash
# in the repository root, with the database running:
uvicorn nl2sql.api:app --reload      # API on :8000

# in web/
npm install
npm start                            # http://localhost:4200, proxies /api to :8000
npm test                             # unit tests (Vitest)
```
