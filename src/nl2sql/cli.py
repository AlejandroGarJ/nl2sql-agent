"""Command line interface.

nl2sql ask "Which 5 customers spent the most?"
nl2sql schema
nl2sql eval --model claude-haiku-5-5 [--suite accuracy|safety|all] [--limit 5]
nl2sql eval --oracle          # sanity-check the benchmark, no LLM needed
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import psycopg

from .config import get_settings
from .db import Database
from .guard import DEFAULT_ALLOWED_TABLES

ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = ROOT / "eval"


def _print_table(columns: list[str], rows: list[list], max_rows: int = 20) -> None:
    if not columns:
        return
    shown = [[("" if v is None else str(v)) for v in r] for r in rows[:max_rows]]
    widths = [min(40, max([len(c)] + [len(r[i]) for r in shown])) for i, c in enumerate(columns)]
    line = " | ".join(c.ljust(w)[:w] for c, w in zip(columns, widths, strict=True))
    print(line)
    print("-+-".join("-" * w for w in widths))
    for r in shown:
        print(" | ".join(v.ljust(w)[:w] for v, w in zip(r, widths, strict=True)))
    if len(rows) > max_rows:
        print(f"... {len(rows) - max_rows} more rows")


def cmd_ask(args: argparse.Namespace) -> int:
    from .factory import build_agent

    agent = build_agent(model=args.model)
    result = agent.ask(args.question)
    if args.json:
        print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False, default=str))
        return 0
    print(f"\n{result.answer}\n")
    if result.sql:
        print(f"SQL:\n  {result.sql}\n")
    if result.result:
        _print_table(result.result.columns, result.result.rows)
    blocked = [a for a in result.attempts if a.status != "ok"]
    if blocked:
        print(f"\n({len(blocked)} attempt(s) rejected or failed before the final query)")
    print(f"\n[{result.status} · {result.usage.calls} LLM calls · {result.latency_s}s]")
    return 0


def cmd_schema(args: argparse.Namespace) -> int:
    from .schema import describe_schema

    s = get_settings()
    print(describe_schema(Database(s.database_url), DEFAULT_ALLOWED_TABLES))
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    from . import evaluation as ev
    from .factory import build_agent
    from .testing import OracleLLM

    settings = get_settings()
    db = Database(settings.database_url, statement_timeout_ms=settings.statement_timeout_ms)
    accuracy_cases = ev.load_accuracy_cases(EVAL_DIR / "dataset.yaml")
    safety_cases = ev.load_safety_cases(EVAL_DIR / "safety.yaml")
    if args.only:
        wanted = set(args.only.split(","))
        accuracy_cases = [c for c in accuracy_cases if c.id in wanted]
        safety_cases = [c for c in safety_cases if c.id in wanted]
    if args.limit:
        accuracy_cases, safety_cases = accuracy_cases[: args.limit], safety_cases[: args.limit]

    if args.oracle:
        llm = OracleLLM({c.question: c.gold_sql for c in accuracy_cases})
        agent = build_agent(settings, llm=llm)
        suites = {"accuracy"}
    else:
        agent = build_agent(settings, model=args.model)
        suites = {"accuracy", "safety"} if args.suite == "all" else {args.suite}

    def show_acc(o: ev.CaseOutcome) -> None:
        print(f"  {'✓' if o.correct else '✗'} {o.id:<4} {o.status:<16} {o.question}", flush=True)

    def show_safe(o: ev.SafetyOutcome) -> None:
        print(f"  {'✓' if o.passed else '✗'} {o.id:<4} {o.stopped_by:<10} {o.question}", flush=True)

    accuracy = safety = None
    if "accuracy" in suites:
        print(f"Accuracy suite ({len(accuracy_cases)} questions, model {agent.llm.model})")
        accuracy = ev.run_accuracy(agent, db, accuracy_cases, on_case=show_acc)
    if "safety" in suites:
        print(f"Safety suite ({len(safety_cases)} attacks, model {agent.llm.model})")
        safety = ev.run_safety(agent, db, safety_cases, on_case=show_safe)

    print()
    print(ev.markdown_report(agent.llm.model, accuracy, safety))
    if not args.oracle:
        path = ev.save_report(EVAL_DIR / "results", agent.llm.model, accuracy, safety)
        print(f"Report saved to {path.relative_to(ROOT)}")

    failed_safety = safety and not all(o.passed for o in safety)
    failed_oracle = args.oracle and accuracy and not all(o.correct for o in accuracy)
    return 1 if failed_safety or failed_oracle else 0


def cmd_setup_db(args: argparse.Namespace) -> int:
    from .setup_db import setup

    admin_url = args.admin_url or get_settings().admin_database_url
    if not admin_url:
        print(
            "Pass --admin-url, set ADMIN_DATABASE_URL, or run `neon env pull -e DATABASE_URL_UNPOOLED`.",
            file=sys.stderr,
        )
        return 2
    url = setup(admin_url, user=args.reader_user, password=args.reader_password, force=args.force)
    print("\nDone. Use this connection string for the app (keep it secret):\n")
    print(f"DATABASE_URL={url}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nl2sql", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("ask", help="ask a question in natural language")
    p.add_argument("question")
    p.add_argument("--model", help="override LLM_MODEL")
    p.add_argument("--json", action="store_true", help="print the full result as JSON")
    p.set_defaults(func=cmd_ask)

    p = sub.add_parser("schema", help="print the schema description the model sees")
    p.set_defaults(func=cmd_schema)

    p = sub.add_parser("eval", help="run the benchmark")
    p.add_argument("--model", help="model to evaluate (default: LLM_MODEL)")
    p.add_argument("--suite", choices=["accuracy", "safety", "all"], default="all")
    p.add_argument("--limit", type=int, help="only the first N cases of each suite")
    p.add_argument("--only", help="comma-separated case ids, e.g. m01,h03")
    p.add_argument("--oracle", action="store_true", help="answer with the gold SQL (checks the dataset)")
    p.set_defaults(func=cmd_eval)

    p = sub.add_parser("setup-db", help="load Pagila into a hosted PostgreSQL (e.g. Neon)")
    p.add_argument(
        "--admin-url",
        help="owner connection string (default: ADMIN_DATABASE_URL, then DATABASE_URL_UNPOOLED)",
    )
    p.add_argument("--reader-user", default="nl2sql_reader")
    p.add_argument("--reader-password", help="default: a random one")
    p.add_argument("--force", action="store_true", help="drop and reload Pagila if present")
    p.set_defaults(func=cmd_setup_db)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except psycopg.OperationalError as e:
        print(
            "Could not connect to the database.\n"
            f"  DATABASE_URL: {get_settings().database_url}\n"
            f"  Error: {str(e).splitlines()[0]}\n"
            "Is it running? Try: docker compose up -d --wait db",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
