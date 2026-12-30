"""The administrator's calls: households, people and open links, and nothing the households have
written in the app.

Every call here goes through ``the_admin``, which asks the server's own list of administrators each
time. Someone else in the same household is refused, and so are the token from .env and a phone let in
with the recovery code. Deleting also needs the passkey again, for that one thing.
"""

import asyncio
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .auth import MAIN, MOST_USERS, AuthError, HouseholdInfo, OpenInvite, Passkey, PasskeyAuth
from .night import StoreNight
from .storage import household_dir, remove_household
from .vault import Vault


class Overview(BaseModel):
    can_invite: bool = Field(description="Serveren kan have andre husstande.")
    households: list[HouseholdInfo]
    invites: list[OpenInvite]
    stores: list[StoreNight] = Field(description="Hvordan nattens hentning gik.")


class NewHousehold(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class Limit(BaseModel):
    limit: int = Field(ge=1, le=MOST_USERS)


class FirstLink(BaseModel):
    household: str
    name: str
    url: str = Field(description="Vises kun nu. Serveren gemmer det ikke.")
    expires: datetime


class ConfirmRequest(BaseModel):
    what: Literal["household", "user"]
    id: str = Field(max_length=1400)


class Confirmed(BaseModel):
    challenge_id: str
    credential: dict[str, Any]


class DeleteHousehold(Confirmed):
    name: str = Field(max_length=200, description="Husstandens navn, skrevet af administratoren.")


def make_router(
    passkeys: PasskeyAuth,
    data_dir: Path,
    signed_in: Callable[[str | None], Any],
    public_url: Callable[[Request], str],
    can_invite: bool,
    stores: Callable[[], list[StoreNight]] = list,
    alarms: Callable[[], list[str]] = list,
) -> APIRouter:
    """``signed_in`` raises 401 for whoever is not logged in at all."""

    def the_admin(
        request: Request,
        response: Response,
        authorization: Annotated[str | None, Header()] = None,
        origin: Annotated[str | None, Header()] = None,
        sec_fetch_site: Annotated[str | None, Header()] = None,
    ) -> Passkey:
        signed_in(authorization)
        admin = passkeys.admin_of((authorization or "").removeprefix("Bearer ").strip())
        if admin is None:
            raise HTTPException(403, "Det kan kun administratoren.")
        # The session is no cookie, so other pages cannot send it. This holds if that changes.
        if sec_fetch_site not in (None, "same-origin", "none") or origin not in (
            None,
            public_url(request),
        ):
            raise HTTPException(403, "Kaldet kom fra en anden hjemmeside.")
        response.headers["Cache-Control"] = "no-store"
        return admin

    Admin = Annotated[Passkey, Depends(the_admin)]
    router = APIRouter(prefix="/admin", dependencies=[Depends(the_admin)])

    def call(fn: Callable[..., Any], *args: Any) -> Any:
        try:
            return fn(*args)
        except AuthError as exc:
            raise HTTPException(400, str(exc)) from exc

    def find(household: str) -> HouseholdInfo:
        homes, _ = passkeys.overview("")
        found = next((h for h in homes if h.id == household and not h.own), None)
        if found is None:
            raise HTTPException(404, "Husstanden findes ikke længere.")
        return found

    def link(request: Request, household: str, name: str, code: str, end: datetime) -> FirstLink:
        # After "#", so the code is never sent to the server by the browser, or written in its log.
        url = f"{public_url(request)}/#ny={code}"
        return FirstLink(household=household, name=name, url=url, expires=end)

    @router.get("/overview")
    async def overview(admin: Admin) -> Overview:
        homes, invites = passkeys.overview(admin.id)
        return Overview(
            can_invite=can_invite,
            households=homes,
            invites=invites,
            stores=await asyncio.to_thread(stores),
        )

    @router.get("/alarms")
    async def read_alarms() -> list[str]:
        """What has gone wrong on the server. Nothing about any household."""
        return await asyncio.to_thread(alarms)

    @router.post("/households")
    async def start_household(req: NewHousehold, request: Request) -> FirstLink:
        """A new household, and a link for its first person. It works once, for 7 days."""
        if not can_invite:
            raise HTTPException(404, "Andre husstande er ikke slået til på serveren.")
        household, code, expires = call(passkeys.start_household, req.name)
        return link(request, household, find(household).name, code, expires)

    @router.post("/households/{household}/link")
    async def new_first_link(household: str, request: Request) -> FirstLink:
        """When the link was lost or ran out. Only while nobody has joined."""
        name = find(household).name
        code, expires = call(passkeys.new_first_link, household)
        return link(request, household, name, code, expires)

    @router.put("/households/{household}/limit")
    async def set_limit(household: str, req: Limit) -> dict[str, bool]:
        """How many can be in the household. Those who are there already always stay."""
        call(passkeys.set_limit, household, req.limit)
        return {"ok": True}

    @router.delete("/invites/{invite_id}")
    async def withdraw_invite(invite_id: str) -> dict[str, bool]:
        if not passkeys.withdraw_invite(invite_id):
            raise HTTPException(404, "Linket er brugt eller udløbet.")
        return {"ok": True}

    @router.post("/confirm")
    async def confirm_options(admin: Admin, req: ConfirmRequest, request: Request) -> Any:
        """Start using the passkey again, to delete this one household or user."""
        return call(passkeys.confirm_options, public_url(request), admin.id, f"{req.what}:{req.id}")

    @router.post("/households/{household}/delete")
    async def delete_household(
        admin: Admin, household: str, req: DeleteHousehold, request: Request
    ) -> dict[str, bool]:
        if household == MAIN:
            raise HTTPException(400, "Din egen husstand kan ikke slettes her.")
        if " ".join(req.name.split()).casefold() != find(household).name.casefold():
            raise HTTPException(400, "Navnet passer ikke.")
        call(
            passkeys.confirm, public_url(request), admin.id, f"household:{household}",
            req.challenge_id, req.credential,
        )  # fmt: skip
        delete_everything(passkeys, data_dir, household)
        return {"ok": True}

    @router.post("/users/{passkey_id}/delete")
    async def delete_user(
        admin: Admin, passkey_id: str, req: Confirmed, request: Request
    ) -> dict[str, bool]:
        call(
            passkeys.confirm, public_url(request), admin.id, f"user:{passkey_id}",
            req.challenge_id, req.credential,
        )  # fmt: skip
        household = call(passkeys.delete_user, passkey_id)
        Vault(household_dir(data_dir, household), household).remove_key(passkey_id)
        return {"ok": True}

    return router


def delete_everything(passkeys: PasskeyAuth, data_dir: Path, household: str) -> bool:
    """A household's files and every way into it."""
    if not passkeys.exists(household):
        return False
    remove_household(data_dir, household)  # first: if it fails, they can still try again
    passkeys.delete_household(household)
    remove_household(data_dir, household)  # a request in between may have made an empty one
    return True
