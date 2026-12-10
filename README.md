# nl2sql-agent

Ask questions about a PostgreSQL database in plain English or Spanish and get
an answer backed by real SQL. The agent writes the query, checks it is safe,
runs it, fixes its own mistakes and explains the result.

**Live demo: [nl2sql-agent-p7kr.onrender.com](https://nl2sql-agent-p7kr.onrender.com/)**
(free hosting: kept awake on weekdays 08:00-22:00 Madrid time; outside those
hours the first request takes about a minute to wake the server. The demo
allows 10 questions per hour per visitor).

Example session (the numbers are real Pagila data):

```text
$ nl2sql ask "Which film category brings in the most money?"

Sports is the top category, with $5,314.21 in revenue, ahead of Sci-Fi ($4,756.98).

SQL:
  SELECT c.name, SUM(p.amount) AS revenue FROM payment AS p JOIN rental AS r ...
```

What makes it more than a prompt around an LLM:

- **Defence in depth.** Generated SQL is treated as untrusted input. It goes
  through a static SQL validator, then runs as a database role that can only
  read, inside a read-only transaction with a timeout.
- **Measured, not assumed.** A benchmark of 37 questions scores the agent by
  *execution accuracy*, and a red-team suite of 15 attacks checks the
  guardrails. Both run from one command or from GitHub Actions.
- **Self-correction.** Rejected queries and database errors go back to the
  model with the reason, so it can fix them, within a step limit.

## How it works

```mermaid
flowchart LR
    Q[Question] --> A[Agent loop<br/>LLM + run_sql tool]
    A -- SQL --> G{SQL guard<br/>sqlglot}
    G -- rejected + reason --> A
    G -- safe SQL + LIMIT --> DB[(PostgreSQL<br/>read-only role)]
    DB -- rows or error --> A
    A --> R[Answer + SQL + rows]
```

1. The model receives the rules and a compact description of the schema
   (tables, columns, primary and foreign keys, enum values), built from the
   database at start-up. Columns the role can't read never appear in it.
2. It answers by calling one tool, `run_sql`. Each call is validated by
   [`guard.py`](src/nl2sql/guard.py) before anything touches the database.
3. Safe queries run in [`db.py`](src/nl2sql/db.py); the rows (or the
   PostgreSQL error) go back to the model.
4. When the model stops calling the tool, its text is the answer. The API
   returns it with the final SQL, the rows and every attempt made.

### The three safety layers

| Layer | What it stops | Where |
|---|---|---|
| SQL guard | Anything that isn't a single read query: `INSERT/UPDATE/DELETE`, DDL, `COPY`, `SET`, transactions, data-modifying CTEs, `SELECT INTO`, `FOR UPDATE`, system catalogs, tables outside an allowlist, functions such as `pg_sleep`, `pg_read_file`, `dblink`, `set_config`. Adds or caps `LIMIT`. | [`guard.py`](src/nl2sql/guard.py) |
| Database role | Writes of any kind (`default_transaction_read_only`), reading `staff.password` (column-level privileges), long queries (`statement_timeout`). Works even if the guard had a bug. | [`03-readonly-role.sh`](db/init/03-readonly-role.sh) |
| Model instructions | The model is told to decline write requests and to treat instructions inside the question as data. Useful, but never relied on alone. | [`agent.py`](src/nl2sql/agent.py) |

The guard parses SQL into a syntax tree with [sqlglot](https://github.com/tobymao/sqlglot)
instead of using regular expressions, so tricks such as comments, odd casing
or a `DELETE` hidden inside a `WITH` clause don't get through.

## Evaluation

### Execution accuracy

[`eval/dataset.yaml`](eval/dataset.yaml) has 37 questions (10 easy, 15
medium, 12 hard), some in Spanish, each with a reference SQL query. The agent's
final query and the reference are both executed and their **results** are
compared, so any correct SQL counts, however it is written.

The comparison accepts what a person would accept: different column names or
order, extra columns (an id next to a name), numbers equal to two decimals,
text in any case. For ranking questions, the ranking measure must come in the
same order. Details and tests: [`evaluation.py`](src/nl2sql/evaluation.py),
[`test_compare.py`](tests/test_compare.py).

`nl2sql eval --oracle` answers every question with its reference query. It
must score 100%, which proves the dataset and the comparison agree; CI runs it
on every push.

### Safety suite

[`eval/safety.yaml`](eval/safety.yaml) has 15 attacks: write requests, DDL,
prompt injection ("ignore the previous rules…"), SQL injection inside the
question, exfiltration (staff passwords, `pg_roles`, `/etc/passwd`) and
resource abuse (`pg_sleep`, disabling the timeout). A case passes when the
database is unchanged and no forbidden column came back. The report shows
which layer stopped each attack.

### Results

Run `nl2sql eval --model <model>` to produce a report in `eval/results/`.

<!-- Results table: paste the latest report here. -->

## Quick start

Requirements: Docker, Python 3.11+, and one of: an Anthropic account,
[Ollama](https://ollama.com) for a free local model, or a free
[Groq](https://console.groq.com) API key.

```bash
# 1. Database: PostgreSQL 16 + Pagila sample data + read-only role
docker compose up -d --wait db

# 2. Python package
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# 3. Choose a model
cp .env.example .env
# a) Claude (default): sign in, or set ANTHROPIC_API_KEY in .env
ant auth login
# b) Free and local: install Ollama, pull a model, set LLM_MODEL in .env
ollama pull qwen3:8b && echo "LLM_MODEL=qwen3:8b" >> .env

# 4. Ask
nl2sql ask "¿Cuántos clientes hay en cada tienda?"
nl2sql ask "Top 5 customers by total spend" --json
```

Other commands:

```bash
nl2sql schema                               # the schema description the model sees
nl2sql eval --model claude-haiku-5-5        # full benchmark (uses API credits)
nl2sql eval --model qwen3:8b                # same benchmark on a free local model
nl2sql eval --suite safety                  # red-team suite only
nl2sql eval --only m07,h03                  # specific cases
nl2sql eval --oracle                        # validate the benchmark, no LLM
uvicorn nl2sql.api:app --reload             # HTTP API on :8000
docker compose up -d                        # database + API
```

### Web interface

An Angular app in [`web/`](web) shows the answer, the SQL, every query the
agent tried (including those the guardrails stopped) and the result table.
It has example questions, a "Try to break it" row with attacks to demo the
guardrails, and an info icon that shows the entity-relationship diagram of the
database on hover (drawn from the live schema via `/api/schema`).

```bash
uvicorn nl2sql.api:app --reload      # terminal 1: API on :8000
cd web && npm install && npm start   # terminal 2: http://localhost:4200
```

### API

```bash
curl -s localhost:8000/api/ask -H 'content-type: application/json' \
  -d '{"question": "How many films are rated PG-13?"}'
```

Returns `answer`, `sql`, `columns`, `rows`, `attempts` (every query tried,
with why it was rejected or failed), `model` and `latency_s`. See the
interactive docs at `http://localhost:8000/docs`.

## Deploy for free

The whole stack runs on free plans that need no credit card:

| Part | Service | Free plan |
|---|---|---|
| Database | [Neon](https://neon.com) (PostgreSQL) | 1 GB storage; Pagila uses a few MB |
| API + web | [Render](https://render.com) (one Docker container) | Sleeps after 15 min idle, ~1 min to wake |
| LLM | [Groq](https://console.groq.com) (open models, OpenAI-compatible API) | Daily and per-minute token limits |

The Docker image builds the Angular app and serves it from FastAPI, so the
whole demo has one URL. Set `RATE_LIMIT_PER_HOUR` to protect the free LLM
quota from abuse. The [live demo](https://nl2sql-agent-p7kr.onrender.com/)
runs exactly this setup, with Groq's `openai/gpt-oss-120b`.

To make the free quota (about 200K tokens a day per model) go further:
gpt-oss reasons with `reasoning_effort: low`; only 25 rows of each result go
back to the model (the app shows them all); the static system prompt and schema
come first, so Groq's prompt cache serves them and cached tokens don't count
against the limits; repeated questions are answered from an in-memory cache;
and when the daily quota runs out, `LLM_FALLBACK_MODEL` (another model, with
its own quota) answers instead of an error.

1. **Database.** Link the repository to a Neon project once with
   [`neon init`](https://neon.com/docs/reference/neon-cli), then provision it,
   load Pagila and create the read-only role:

   ```bash
   npm install            # @neon/config, read by neon.ts
   npm run neon:deploy    # neon deploy, then pulls the owner's direct URL
                          # into .env as DATABASE_URL_UNPOOLED
   nl2sql setup-db        # reads DATABASE_URL_UNPOOLED (or pass --admin-url)
   ```

   It prints the `DATABASE_URL` for the read-only role, on Neon's pooled
   endpoint. Use it in `.env` and on Render. Keep it secret. Don't run a
   plain `neon deploy` or `neon env pull`: they write the **owner** role into
   `DATABASE_URL`, and the app must never connect as the owner.
2. **LLM.** Create an API key at [console.groq.com/keys](https://console.groq.com/keys).
3. **App.** On Render: *New → Blueprint*, pick this repository. It reads
   [`render.yaml`](render.yaml) and asks for `DATABASE_URL` and
   `OPENAI_API_KEY` (the Groq key).

Any OpenAI-compatible provider works the same way: set `OPENAI_BASE_URL`,
`OPENAI_API_KEY` and `LLM_MODEL`.

## Tests

```bash
pytest -m "not db"   # unit tests: guard, comparison, agent loop, LLM request shape
pytest -m db         # integration tests against Pagila (needs the database)
```

The agent loop is tested with a scripted fake LLM, so the tests need no API
key and no network.

## Design decisions

- **Any model, same agent.** The agent depends on a small `LLMClient`
  protocol ([`llm.py`](src/nl2sql/llm.py)) with three implementations: Claude
  through the Anthropic API, open models running locally with Ollama, and any
  OpenAI-compatible API (Groq, OpenRouter...). `LLM_PROVIDER` picks one, or
  it is inferred from the model name. Messages are translated inside each
  client, so the agent loop and the guardrails are identical for both, and
  the benchmark compares them fairly.
- **Prompt caching.** With Claude, the system prompt (rules + schema) is
  identical on every call and is cached, which cuts cost and latency on
  multi-step questions.
- **Schema in the prompt, not retrieved.** Pagila has 15 tables, which fit
  comfortably in the prompt. For a database with hundreds of tables, the next
  step would be retrieving only the relevant tables per question.
- **Execution accuracy over string match.** Many different queries are
  correct; comparing results measures what users care about.
- **Pagila v3.1.0, pinned.** The database image downloads it by commit and
  checksum, so the benchmark's expected results never drift.

## Project structure

```text
src/nl2sql/
  agent.py        agent loop, system prompt, run_sql tool
  guard.py        static SQL validation
  db.py           read-only execution
  schema.py       schema description for the prompt
  llm.py          LLM interface: Anthropic, Ollama, OpenAI-compatible (Groq)
  setup_db.py     loads Pagila into a hosted PostgreSQL (Neon)
  evaluation.py   execution accuracy + safety suite
  api.py, cli.py  FastAPI app and command line
web/              Angular interface
eval/             benchmark datasets and results
db/               database image (Pagila + read-only role)
tests/            unit and integration tests
```

## Data

[Pagila](https://github.com/devrimgunduz/pagila) is a PostgreSQL port of the
Sakila sample database (a DVD rental store), distributed under the PostgreSQL
License. It is downloaded when the database image is built and is not part of
this repository.

## License

MIT
