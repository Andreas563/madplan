"""Command line: ``madplan serve`` starts the API, ``madplan demo`` prints a sample week."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os

from .auth import MAIN, PasskeyAuth, one_line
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


def _admin(remove: bool) -> None:
    """Choose who may open the administrator page. Only someone on the server can run this."""
    passkeys = PasskeyAuth(Settings.from_env().data_dir)
    people = [p for p in passkeys.passkeys(MAIN) if p.admin or not remove]
    if not people:
        print("Der er ingen administrator." if remove else "Opret først en passkey i appen.")
        return
    print("Passkeys i den husstand, der ejer serveren:\n")
    for n, p in enumerate(people, 1):
        used = f", sidst logget ind {p.last_used:%d-%m-%Y}" if p.last_used else ""
        mark = "  (administrator)" if p.admin else ""
        print(f"  {n}. {one_line(p.name)}, oprettet {p.created:%d-%m-%Y %H:%M} UTC{used}{mark}")
    what = "ikke længere skal være administrator" if remove else "skal være administrator"
    answer = input(f"\nSkriv nummeret på den, der {what} (Enter: ingen): ").strip()
    if not answer:
        print("Intet er ændret.")
    elif not answer.isdecimal() or not 1 <= int(answer) <= len(people):
        raise SystemExit("Det nummer findes ikke. Intet er ændret.")
    elif passkeys.set_admin(people[int(answer) - 1].id, not remove):
        name = one_line(people[int(answer) - 1].name)
        print(f"{name} er {'ikke længere' if remove else 'nu'} administrator. Genindlæs appen.")
    else:
        raise SystemExit("Passkeyen findes ikke længere. Intet er ændret.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="madplan")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="Start API'et")
    serve.add_argument("--host", default=os.environ.get("MADPLAN_HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(os.environ.get("MADPLAN_PORT", "8000")))
    demo = sub.add_parser("demo", help="Vis en eksempel-uge med demo-data")
    demo.add_argument("--seed", type=int, default=None)
    admin = sub.add_parser("admin", help="Vælg, hvem der kan åbne administratorsiden")
    admin.add_argument("--fjern", action="store_true", help="Tag rollen fra en igen")
    args = parser.parse_args()
    if args.cmd == "serve":
        import uvicorn

        from .api import create_app

        # The night's numbers in the container's log. Only this part of the app: other lines at
        # this level could one day name something about a household.
        shown = logging.StreamHandler()
        shown.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logging.getLogger("madplan.night").addHandler(shown)
        logging.getLogger("madplan.night").setLevel(logging.INFO)

        uvicorn.run(create_app(), host=args.host, port=args.port)
        # With the line before and the container's end, this shows where a slow stop goes.
        logging.getLogger("uvicorn.error").info("server stopped, Python is closing")
    elif args.cmd == "admin":
        _admin(args.fjern)
    else:
        _demo(args.seed)


if __name__ == "__main__":
    main()
