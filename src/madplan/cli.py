"""Command line: ``madplan serve`` starts the API, ``madplan demo`` prints a sample week."""

from __future__ import annotations

import argparse
import asyncio
import os

from .config import Settings


def _demo(seed: int | None) -> None:
    from . import basket, planner, shopping
    from .demo import DemoGateway
    from .offers import fetch_plan_offers
    from .storage import Storage

    settings = Settings.from_env()
    profile = Storage(settings.data_dir).load_profile()
    gw = DemoGateway()

    async def run() -> None:
        offers, errors = await fetch_plan_offers(gw, profile)
        plan = planner.make_plan(profile, offers, seed=seed, offer_errors=errors)
        print(f"Uge fra {plan.week_start} ({plan.portions} portioner)\n")
        for d in plan.dinners:
            mark = " (tilbud)" if d.reason and "tilbud" in d.reason else ""
            print(f"  {d.weekday:8} {d.name}{mark}")
        for w in plan.warnings:
            print(f"\n  OBS: {w}")
        print("\nKostråd:")
        for c in plan.kostraad.checks:
            print(f"  [{c.status}] {c.raad}: {c.detail}")
        items = shopping.build(plan, profile)
        print("\nIndkøbsliste:")
        for i in items.items:
            print(f"  {i.line}")
        comparison = await basket.compare(gw, items, profile)
        print(f"\n{comparison.summary}\n(Demo-priser, ikke rigtige.)")

    asyncio.run(run())


def main() -> None:
    parser = argparse.ArgumentParser(prog="madplan")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="Start API'et")
    serve.add_argument("--host", default=os.environ.get("MADPLAN_HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(os.environ.get("MADPLAN_PORT", "8000")))
    demo = sub.add_parser("demo", help="Vis en eksempel-uge med demo-data")
    demo.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()
    if args.cmd == "serve":
        import uvicorn

        from .api import create_app

        uvicorn.run(create_app(), host=args.host, port=args.port)
    else:
        _demo(args.seed)


if __name__ == "__main__":
    main()
