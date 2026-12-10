"""One command runs the team:  brief-team run --request "..." --notes notes.md --url https://..."""
import argparse
import asyncio
import json
import sys

from .config import (DEFAULT_MODEL, MAX_QUALITY_ROUNDS, MissingApiKeyError, default_paths,
                     get_api_key, has_api_key)
from .graph import build_workflow
from .runtime import node_outputs, resume, short, start
from .schemas import TaskRequest
from .tools import compute_weekly_review


def _print_event(ev) -> None:
    if ev.output is None:
        return
    name = ev.node_info.path.split("/")[-1]
    print(f"[{name}] {short(ev.output, 600)}\n")


async def _run(args) -> int:
    get_api_key()  # raises with a clear message if the env var is missing
    paths = default_paths()
    wf = build_workflow(paths)
    req = TaskRequest(request=args.request, notes=args.notes or [], urls=args.url or [],
                      questions=args.question or [], evidence_files=args.evidence or [], audience=args.audience,
                      deadline=args.deadline, delivery=args.delivery)
    handle = await start(wf, req, on_event=_print_event)
    while handle.paused:
        print("=" * 70 + "\nAPPROVAL NEEDED (nothing has left yet)\n" + "=" * 70)
        print(handle.approval_message)
        decision = input("\n> ").strip()
        handle = await resume(handle, decision, on_event=_print_event)
    print("Done. Run logged to", paths.runs_log)
    return 0


def _weekly(args) -> int:
    review = compute_weekly_review(default_paths().runs_log, days=args.days)
    print(json.dumps(review, indent=2))
    print("\nNo file was changed. Reply 'yes' to Lead to apply the proposal.")
    return 0


def _inspect(args) -> int:
    wf = build_workflow(default_paths())
    g = wf.graph
    print(f"Workflow: {wf.name}   model: {DEFAULT_MODEL}   max quality rounds: {MAX_QUALITY_ROUNDS}")
    print(f"API key present in env: {has_api_key()}  (value never printed)")
    print(f"Nodes ({len(g.nodes)}): " + ", ".join(n.name for n in g.nodes))
    print(f"Edges ({len(g.edges)}):")
    for e in g.edges:
        r = f"  [{e.route}]" if e.route is not None else ""
        print(f"  {e.from_node.name} -> {e.to_node.name}{r}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="brief-team")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run the team on a task")
    r.add_argument("--request", required=True)
    r.add_argument("--notes", action="append", help="local notes file (repeatable)")
    r.add_argument("--url", action="append", help="reference URL (repeatable)")
    r.add_argument("--question", action="append", help="external question (repeatable)")
    r.add_argument("--evidence", action="append", help="captured evidence file, e.g. saved from docs tools (repeatable)")
    r.add_argument("--audience", default="client")
    r.add_argument("--deadline", default="[TBD]")
    r.add_argument("--delivery", default="markdown", choices=["markdown", "gmail_draft", "gdoc"])
    w = sub.add_parser("weekly-review", help="read runs.jsonl and propose ONE change (edits nothing)")
    w.add_argument("--days", type=int, default=7)
    sub.add_parser("inspect-graph", help="compile the graph and print nodes/edges")
    args = p.parse_args(argv)
    try:
        if args.cmd == "run":
            return asyncio.run(_run(args))
        if args.cmd == "weekly-review":
            return _weekly(args)
        return _inspect(args)
    except MissingApiKeyError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
