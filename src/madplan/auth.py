"""Log in with a passkey (Face ID, fingerprint or the phone's code) instead of a long code.

How it works, all in the browser:

1. Setup: while there is no passkey at all, the first visitor creates one (the owner). Setup then
   closes for good. They get a recovery code, shown once, to keep somewhere safe.
2. A logged-in phone can make an invitation link for another phone (valid 30 minutes, once).
   Opening it creates a passkey on that phone, without the token.
3. Logging in with a passkey gives the phone a session (valid a year, renewed when used). Only a
   hash of the session is saved on the server.

4. Lost every phone: the recovery code lets a phone create a new passkey. The code is then used
   up and a new one is shown. ``MADPLAN_API_TOKEN`` from .env also works as a recovery code.

The passkey itself never leaves the phone: the server only keeps its public key.

Households: every passkey belongs to one household, and a session opens only that one. The first
household ("main") owns the server and is the only one with store logins. ``MADPLAN_API_TOKEN`` only
opens "main".

The administrator is one or more passkeys in "main", chosen on the server with ``madplan admin``, and
never a whole household, the token or a recovery code. Only the administrator can start a new
household (see admin.py), so nobody gets in without a link from them or from a household's own member.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, Self
from urllib.parse import urlsplit

import webauthn
from pydantic import BaseModel, Field, model_validator
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from .files import write_whole

try:
    import fcntl
except ImportError:  # Windows, where only the app itself uses the file
    fcntl = None

SESSION_DAYS = 365
INVITE_MINUTES = 30  # it opens the whole household, so only while they sit together
FAMILY_INVITE_DAYS = 7  # it opens nothing of ours, and a friend may first read it tomorrow
CHALLENGE_SECONDS = 300
MAX_USERS = 6  # in one household, until the administrator chooses another limit for it
MOST_USERS = 20
MAX_CHALLENGES = 5000  # anyone can ask for one, so there is a limit to what they take up
RP_NAME = "Madplan"
MAIN = "main"


class Passkey(BaseModel):
    id: str = Field(description="Passkeyens id (base64url).")
    public_key: str
    sign_count: int = 0
    name: str
    created: datetime
    last_used: datetime | None = None
    household: str = MAIN  # passkeys from before there were households are the owner's
    # Came with an invitation to a household that others had started: "own" until they have told
    # about themselves in the short guide, then "done".
    guide: Literal["own", "done"] | None = None
    admin: bool = False  # only set on the server, with ``madplan admin``


class PasskeyInfo(BaseModel):
    id: str
    name: str
    created: datetime
    last_used: datetime | None = None
    admin: bool = False


class Session(BaseModel):
    hash: str
    passkey_id: str
    created: datetime
    expires: datetime


class Invite(BaseModel):
    hash: str
    expires: datetime
    household: str = MAIN
    by: str = MAIN  # the household that made it, and may take it back
    label: str | None = None  # only on links from before ``AuthData.made``


class InviteInfo(BaseModel):
    id: str
    expires: datetime


class UserInfo(BaseModel):
    id: str
    name: str
    created: datetime
    you: bool = False


class HouseholdInfo(BaseModel):
    """What the administrator sees. Never anything the household has written in the app."""

    id: str
    name: str = Field(description="Det navn, administratoren skrev på invitationen.")
    created: datetime | None
    own: bool = Field(False, description="Administratorens egen. Kan ikke slettes.")
    users: list[UserInfo]
    limit: int = Field(description="Så mange brugere kan der højst komme.")


class OpenInvite(BaseModel):
    id: str
    household: str
    first: bool = Field(description="Starter husstanden. Ellers er det til en, der skal med i den.")
    expires: datetime


class AuthData(BaseModel):
    passkeys: list[Passkey] = Field(default_factory=list)
    sessions: list[Session] = Field(default_factory=list)
    invites: list[Invite] = Field(default_factory=list)
    labels: dict[str, str] = Field(default_factory=dict)  # {household: who it was made for}
    # {household: when it was made}. Every household except main, also while nobody has joined yet.
    made: dict[str, datetime] = Field(default_factory=dict)
    limits: dict[str, int] = Field(default_factory=dict)  # {household: users}, when not MAX_USERS
    recovery_hash: str | None = None  # the main household's
    recovery_hashes: dict[str, str] = Field(default_factory=dict)  # the other households'

    @model_validator(mode="after")
    def _from_before_made(self) -> Self:
        """Households and links from before ``made``."""
        for p in sorted(self.passkeys, key=lambda p: p.created):
            if p.household != MAIN:
                self.made.setdefault(p.household, p.created)
        for i in self.invites:
            if i.household != MAIN and i.household not in self.made:
                self.made[i.household] = i.expires - timedelta(days=FAMILY_INVITE_DAYS)
                if i.label:
                    self.labels.setdefault(i.household, i.label)
        return self

    def limit(self, household: str) -> int:
        return self.limits.get(household, MAX_USERS)

    def check_room(self, household: str) -> None:
        """Only stops new people. A lower limit never removes anyone."""
        if len(self.users(household)) >= self.limit(household):
            raise AuthError(
                f"Husstanden har plads til {self.limit(household)} brugere, og den er fuld. "
                "Fjern en, der ikke bruges, eller bed administratoren om flere pladser."
            )

    def exists(self, household: str) -> bool:
        return household == MAIN or household in self.made

    def name_of(self, household: str) -> str:
        if household == MAIN:
            return "Din egen husstand"
        return self.labels.get(household) or f"Husstand {household[:4]}"

    def users(self, household: str) -> list[Passkey]:
        return [p for p in self.passkeys if p.household == household]

    def recovery_household(self, code: str) -> str | None:
        """The household a recovery code belongs to."""
        given = _hash(_norm(code))
        known = {
            **self.recovery_hashes,
            **({MAIN: self.recovery_hash} if self.recovery_hash else {}),
        }
        return next((h for h, v in known.items() if secrets.compare_digest(v, given)), None)


class AuthError(Exception):
    pass


class _Lock:
    """One writer at a time, also when ``madplan admin`` runs beside the app."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._threads = threading.Lock()

    @contextmanager
    def __call__(self) -> Iterator[None]:
        with self._threads:
            if fcntl is None:
                yield
                return
            fd = os.open(self._path, os.O_RDWR | os.O_CREAT, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                yield
            finally:
                os.close(fd)  # also unlocks


def one_line(text: str, longest: int = 60) -> str:
    """A name safe to show anywhere, also in a terminal."""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())[:longest]


def _recovery_code() -> str:
    """Easy to write down: 5 groups of 4 letters and digits, no 0/O or 1/l/I (about 120 bits)."""
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(alphabet) for _ in range(25))
    return "-".join(raw[i : i + 5] for i in range(0, 25, 5))


def _norm(code: str) -> str:
    return "".join(c for c in code.upper() if c.isalnum())


def same(given: str, secret: str | None) -> bool:
    """Compared in the same time whatever is wrong, and with any letters in ``given``."""
    return bool(secret) and secrets.compare_digest(given.encode(), (secret or "").encode())


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


def relying_party(public_url: str) -> tuple[str, str]:
    """'https://madplan.example.dk' -> ('madplan.example.dk', 'https://madplan.example.dk')."""
    parts = urlsplit(public_url)
    if not parts.scheme or not parts.hostname:
        raise AuthError(f"Ugyldig adresse: {public_url}")
    return parts.hostname, f"{parts.scheme}://{parts.netloc}"


class PasskeyAuth:
    def __init__(self, data_dir: Path) -> None:
        self.path = data_dir / "auth.json"
        self._lock = _Lock(data_dir / "auth.lock")
        self._challenges: dict[str, tuple[bytes, str, float]] = {}

    # Storage ---------------------------------------------------------------------------------

    def _load(self) -> AuthData:
        if not self.path.exists():
            return AuthData()
        return AuthData.model_validate_json(self.path.read_text(encoding="utf-8"))

    def _save(self, data: AuthData) -> None:
        now = _now()
        data.sessions = [s for s in data.sessions if s.expires > now]
        data.invites = [i for i in data.invites if i.expires > now]
        write_whole(self.path, data.model_dump_json(indent=2))

    def has_passkeys(self) -> bool:
        return bool(self._load().passkeys)

    def setup_open(self) -> bool:
        """True until the first passkey exists. Then nobody can join without being let in."""
        data = self._load()
        return not data.passkeys and data.recovery_hash is None

    # Recovery code ---------------------------------------------------------------------------

    def _new_recovery(self, data: AuthData, household: str) -> str:
        code = _recovery_code()
        if household == MAIN:
            data.recovery_hash = _hash(_norm(code))
        else:
            data.recovery_hashes[household] = _hash(_norm(code))
        return code

    def new_recovery_code(self, household: str) -> str:
        with self._lock():
            data = self._load()
            code = self._new_recovery(data, household)
            self._save(data)
        return code

    def recovery_valid(self, code: str) -> bool:
        return bool(code) and self._load().recovery_household(code) is not None

    def has_recovery(self, household: str) -> bool:
        data = self._load()
        return bool(
            data.recovery_hash if household == MAIN else data.recovery_hashes.get(household)
        )

    def passkeys(self, household: str) -> list[PasskeyInfo]:
        return [
            PasskeyInfo(**p.model_dump()) for p in self._load().passkeys if p.household == household
        ]

    def delete_passkey(self, passkey_id: str, household: str) -> bool:
        """Delete one of the household's own passkeys. Never the last one: then only the recovery
        code would open the household."""
        with self._lock():
            data = self._load()
            own = {p.id: p for p in data.users(household)}
            if passkey_id not in own:
                return False
            if own[passkey_id].admin:  # or anyone else in the household could lock them out
                raise AuthError(
                    "Det er administratorens passkey. Fjern først rollen på serveren med: "
                    "madplan admin --fjern"
                )
            if len(own) == 1:
                raise AuthError("Det er den sidste passkey. Opret en ny, før du sletter den.")
            self._drop_user(data, own[passkey_id])
            self._save(data)
            return True

    @staticmethod
    def _drop_user(data: AuthData, passkey: Passkey) -> None:
        data.passkeys = [p for p in data.passkeys if p.id != passkey.id]
        data.sessions = [s for s in data.sessions if s.passkey_id != passkey.id]
        # Whoever is removed may have made a link to come back with.
        data.invites = [i for i in data.invites if i.household != passkey.household]

    def passkey_of(self, token: str) -> Passkey | None:
        """The passkey a valid session was opened with."""
        data = self._load()
        h, now = _hash(token), _now()
        pid = next(
            (
                s.passkey_id
                for s in data.sessions
                if secrets.compare_digest(s.hash, h) and s.expires > now
            ),
            None,
        )
        return next((p for p in data.passkeys if p.id == pid), None)

    def finish_guide(self, passkey_id: str) -> None:
        with self._lock():
            data = self._load()
            for p in data.passkeys:
                if p.id == passkey_id and p.guide:
                    p.guide = "done"
            self._save(data)

    # Households ------------------------------------------------------------------------------

    def exists(self, household: str) -> bool:
        return self._load().exists(household)

    def delete_household(self, household: str) -> bool:
        """Remove every way into another household. The caller deletes its files."""
        if household == MAIN:
            raise AuthError("Den første husstand kan ikke slettes her.")
        with self._lock():
            data = self._load()
            if not data.exists(household):
                return False
            gone = {p.id for p in data.users(household)}
            data.passkeys = [p for p in data.passkeys if p.id not in gone]
            data.sessions = [s for s in data.sessions if s.passkey_id not in gone]
            data.invites = [i for i in data.invites if i.household != household]
            data.recovery_hashes.pop(household, None)
            data.labels.pop(household, None)
            data.made.pop(household, None)
            data.limits.pop(household, None)
            self._save(data)
        return True

    # Administrator ---------------------------------------------------------------------------

    def admin_of(self, token: str) -> Passkey | None:
        """The administrator's passkey, when the session was opened with it. Asked on every call,
        so it stops at once when the role is taken away on the server."""
        passkey = self.passkey_of(token) if token.startswith("s_") else None
        return passkey if passkey and passkey.admin and passkey.household == MAIN else None

    def set_admin(self, passkey_id: str, on: bool) -> bool:
        """Only for the command on the server. The app has no call that reaches this."""
        with self._lock():
            data = self._load()
            found = next((p for p in data.users(MAIN) if p.id == passkey_id), None)
            if found:
                found.admin = on
                self._save(data)
        return found is not None

    def overview(self, you: str) -> tuple[list[HouseholdInfo], list[OpenInvite]]:
        """Every household, our own first, and every link that still works. Never a code."""
        data = self._load()
        homes = [
            HouseholdInfo(
                id=h, name=data.name_of(h), created=data.made.get(h), own=h == MAIN,
                users=[
                    UserInfo(id=p.id, name=p.name, created=p.created, you=p.id == you)
                    for p in data.users(h)
                ],
                limit=data.limit(h),
            )
            for h in (MAIN, *sorted(data.made, key=lambda h: data.made[h]))
        ]  # fmt: skip
        now = _now()
        return homes, [
            OpenInvite(
                id=i.hash[:16], household=i.household, first=not data.users(i.household),
                expires=i.expires,
            )
            for i in data.invites if i.expires > now
        ]  # fmt: skip

    def start_household(self, name: str) -> tuple[str, str, datetime]:
        """A new household and the link for its first person. Returns its id, the code and when
        the link stops working."""
        name = one_line(name)
        if not name:
            raise AuthError("Skriv et navn til husstanden.")
        with self._lock():
            data = self._load()
            if any(data.name_of(h).casefold() == name.casefold() for h in (MAIN, *data.made)):
                raise AuthError("Der er allerede en husstand med det navn. Vælg et andet.")
            household = secrets.token_hex(8)
            data.made[household] = _now()
            data.labels[household] = name
            code, expires = self._first_link(data, household)
            self._save(data)
        return household, code, expires

    def new_first_link(self, household: str) -> tuple[str, datetime]:
        """A new link for a household nobody has joined yet. The old one stops working. Never for
        one in use: whoever opened it could read their plan, so only its own members can invite."""
        with self._lock():
            data = self._load()
            if household == MAIN or not data.exists(household):
                raise AuthError("Husstanden findes ikke længere.")
            if data.users(household):
                raise AuthError("Husstanden er i brug. Den inviterer selv sine egne.")
            data.invites = [i for i in data.invites if i.household != household]
            code, expires = self._first_link(data, household)
            self._save(data)
        return code, expires

    @staticmethod
    def _first_link(data: AuthData, household: str) -> tuple[str, datetime]:
        code, expires = secrets.token_urlsafe(24), _now() + timedelta(days=FAMILY_INVITE_DAYS)
        data.invites.append(Invite(hash=_hash(code), expires=expires, household=household))
        return code, expires

    def set_limit(self, household: str, limit: int) -> None:
        with self._lock():
            data = self._load()
            if not data.exists(household):
                raise AuthError("Husstanden findes ikke længere.")
            data.limits[household] = limit
            self._save(data)

    def withdraw_invite(self, invite_id: str) -> bool:
        """Any household's link, by the administrator."""
        with self._lock():
            data = self._load()
            kept = [i for i in data.invites if i.hash[:16] != invite_id]
            gone = len(kept) < len(data.invites)
            data.invites = kept
            self._save(data)
        return gone

    def delete_user(self, passkey_id: str) -> str:
        """Remove someone from another household, and every way back in they may know: its links
        and its recovery code. Returns the household."""
        with self._lock():
            data = self._load()
            found = next((p for p in data.passkeys if p.id == passkey_id), None)
            if found is None:
                raise AuthError("Brugeren findes ikke længere.")
            if found.household == MAIN:
                raise AuthError("Din egen husstand styrer du under Indstillinger.")
            if len(data.users(found.household)) == 1:
                raise AuthError("Det er husstandens eneste bruger. Slet hele husstanden i stedet.")
            self._drop_user(data, found)
            data.recovery_hashes.pop(found.household, None)
            self._save(data)
        return found.household

    def confirm_options(self, public_url: str, passkey_id: str, what: str) -> dict[str, Any]:
        """Ask for the passkey again before ``what``. The answer is good for that one thing."""
        rp_id, _ = relying_party(public_url)
        options = webauthn.generate_authentication_options(
            rp_id=rp_id,
            allow_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(passkey_id))],
            user_verification=UserVerificationRequirement.REQUIRED,
        )
        cid = self._challenge(f"confirm:{passkey_id}:{what}", options.challenge)
        return {"challenge_id": cid, "options": json.loads(webauthn.options_to_json(options))}

    def confirm(
        self, public_url: str, passkey_id: str, what: str, challenge_id: str,
        credential: dict[str, Any],
    ) -> None:  # fmt: skip
        challenge = self._take_challenge(challenge_id, f"confirm:{passkey_id}:{what}")
        if credential.get("id") != passkey_id:
            raise AuthError("Bekræft med den passkey, du er logget ind med.")
        with self._lock():
            data = self._load()
            self._verify(data, public_url, challenge, credential)
            self._save(data)

    # Sessions --------------------------------------------------------------------------------

    def _new_session(self, data: AuthData, passkey_id: str) -> str:
        token = "s_" + secrets.token_urlsafe(32)
        now = _now()
        data.sessions.append(
            Session(
                hash=_hash(token),
                passkey_id=passkey_id,
                created=now,
                expires=now + timedelta(days=SESSION_DAYS),
            )
        )
        return token

    def check_session(self, token: str) -> str | None:
        """The household a valid session opens. Renews it when it is more than a day old."""
        if not token.startswith("s_"):
            return None
        h = _hash(token)
        now = _now()

        def find(data: AuthData) -> tuple[Session, str] | None:
            homes = {p.id: p.household for p in data.passkeys}
            return next(
                (
                    (s, homes[s.passkey_id])
                    for s in data.sessions
                    if secrets.compare_digest(s.hash, h)
                    and s.expires > now
                    and s.passkey_id in homes
                ),
                None,
            )

        found = find(self._load())
        if found and found[0].expires - now < timedelta(days=SESSION_DAYS - 1):
            with self._lock():  # read again: someone else may have changed the file
                data = self._load()
                found = find(data)
                if found:
                    found[0].expires = now + timedelta(days=SESSION_DAYS)
                    self._save(data)
        return found[1] if found else None

    def end_session(self, token: str) -> None:
        with self._lock():
            data = self._load()
            data.sessions = [s for s in data.sessions if s.hash != _hash(token)]
            self._save(data)

    # Invitations -----------------------------------------------------------------------------

    def new_invite(self, household: str) -> tuple[str, datetime]:
        """For one more person in ``household``, made by someone in it."""
        code, expires = secrets.token_urlsafe(24), _now() + timedelta(minutes=INVITE_MINUTES)
        with self._lock():
            data = self._load()
            if not data.exists(household):  # deleted while they asked
                raise AuthError("Husstanden findes ikke længere.")
            data.check_room(household)
            data.invites.append(
                Invite(hash=_hash(code), expires=expires, household=household, by=household)
            )
            self._save(data)
        return code, expires

    def invites(self, household: str) -> list[InviteInfo]:
        """The links to the household that nobody has used yet. Never the code itself."""
        return [
            InviteInfo(id=i.hash[:16], expires=i.expires)
            for i in self._load().invites
            if i.household == household and i.expires > _now()
        ]

    def cancel_invite(self, invite_id: str, household: str) -> bool:
        with self._lock():
            data = self._load()
            kept = [i for i in data.invites if i.household != household or i.hash[:16] != invite_id]
            gone = len(kept) < len(data.invites)
            data.invites = kept
            self._save(data)
        return gone

    def invite_valid(self, code: str) -> bool:
        h = _hash(code)
        return any(
            secrets.compare_digest(i.hash, h) and i.expires > _now() for i in self._load().invites
        )

    # Challenges ------------------------------------------------------------------------------

    def _challenge(self, kind: str, challenge: bytes) -> str:
        now = time.monotonic()
        self._challenges = {k: v for k, v in self._challenges.items() if v[2] > now}
        while len(self._challenges) >= MAX_CHALLENGES:
            self._challenges.pop(next(iter(self._challenges)))  # the oldest
        cid = secrets.token_urlsafe(16)
        self._challenges[cid] = (challenge, kind, now + CHALLENGE_SECONDS)
        return cid

    def _take_challenge(self, cid: str, kind: str) -> bytes:
        entry = self._challenges.pop(cid, None)
        if entry is None or entry[1] != kind or entry[2] < time.monotonic():
            raise AuthError("Forsøget er udløbet. Prøv igen.")
        return entry[0]

    # Register --------------------------------------------------------------------------------

    def check_room(self, household: str | None = None, invite: str | None = None) -> None:
        """Before the phone makes a passkey it cannot use. ``register`` checks again."""
        data = self._load()
        if invite is not None:
            h = _hash(invite)
            household = next((i.household for i in data.invites if i.hash == h), None)
        if household:
            data.check_room(household)

    def registration_options(
        self, public_url: str, name: str, household: str | None = None
    ) -> dict[str, Any]:
        """``household``: whose passkeys the phone should not make again, when we know it."""
        rp_id, _ = relying_party(public_url)
        existing = [p for p in self._load().passkeys if p.household == household]
        options = webauthn.generate_registration_options(
            rp_id=rp_id,
            rp_name=RP_NAME,
            user_id=secrets.token_bytes(16),
            user_name=name,
            user_display_name=name,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED,
                user_verification=UserVerificationRequirement.REQUIRED,
            ),
            exclude_credentials=[
                PublicKeyCredentialDescriptor(id=base64url_to_bytes(p.id)) for p in existing
            ],
        )
        cid = self._challenge("register", options.challenge)
        return {"challenge_id": cid, "options": json.loads(webauthn.options_to_json(options))}

    def register(
        self,
        public_url: str,
        challenge_id: str,
        credential: dict[str, Any],
        name: str,
        invite: str | None = None,
        *,
        setup: bool = False,
        recovery: str | None = None,
        recovery_token: str | None = None,
        household: str = MAIN,
    ) -> tuple[str, str | None]:
        """Save the new passkey. Returns a session for this phone, and a new recovery code when
        one is made (at setup and after using the old one), to show once.

        ``recovery_token``: the server's own token, accepted as a recovery code.
        ``household``: the logged-in phone's. An invitation or recovery code knows its own."""
        challenge = self._take_challenge(challenge_id, "register")
        rp_id, origin = relying_party(public_url)
        try:
            verified = webauthn.verify_registration_response(
                credential=credential,
                expected_challenge=challenge,
                expected_rp_id=rp_id,
                expected_origin=origin,
                require_user_verification=True,
            )
        except Exception as exc:  # the library raises several exception types
            raise AuthError(f"Passkeyen kunne ikke godkendes: {exc}") from exc
        with self._lock():
            data = self._load()
            new_code: str | None = None
            guide: Literal["own"] | None = None
            if setup:
                if data.passkeys:  # checked again under the lock: only one owner
                    raise AuthError("Madplanen er allerede sat op. Log ind, eller bed om et link.")
                household = MAIN
                new_code = self._new_recovery(data, household)
            elif recovery is not None:
                owner = (
                    MAIN
                    if same(recovery.strip(), recovery_token)
                    else data.recovery_household(recovery)
                )
                if owner is None:
                    raise AuthError("Genoprettelseskoden passer ikke.")
                household = owner
                new_code = self._new_recovery(data, household)  # the old code is used up
            elif invite is not None:
                h = _hash(invite)
                found = next((i for i in data.invites if i.hash == h and i.expires > _now()), None)
                if found is None:
                    raise AuthError("Invitationen er udløbet eller brugt. Lav en ny.")
                data.invites = [i for i in data.invites if i.hash != h]  # once only
                household = found.household
                if any(p.household == household for p in data.passkeys):
                    guide = "own"
                elif household != MAIN:  # a new household
                    if found.by == household:  # it was deleted after the link was made
                        raise AuthError("Husstanden findes ikke længere.")
                    new_code = self._new_recovery(data, household)
            if not data.exists(household):  # deleted while the phone made its passkey
                raise AuthError("Husstanden findes ikke længere.")
            pid = bytes_to_base64url(verified.credential_id)
            # A phone makes a new id each time. Else someone could put their own key in the place
            # of another's, and take away the administrator's.
            if any(p.id == pid for p in data.passkeys):
                raise AuthError("Den passkey er allerede i brug.")
            if recovery is None:  # who has lost every phone must always get in again
                data.check_room(household)
            data.passkeys.append(
                Passkey(
                    id=pid,
                    public_key=bytes_to_base64url(verified.credential_public_key),
                    sign_count=verified.sign_count,
                    name=one_line(name) or "Telefon",
                    created=_now(),
                    last_used=_now(),
                    household=household,
                    guide=guide,
                )
            )
            token = self._new_session(data, pid)
            self._save(data)
        return token, new_code

    # Log in ----------------------------------------------------------------------------------

    def login_options(self, public_url: str) -> dict[str, Any]:
        rp_id, _ = relying_party(public_url)
        options = webauthn.generate_authentication_options(
            rp_id=rp_id, user_verification=UserVerificationRequirement.REQUIRED
        )
        cid = self._challenge("login", options.challenge)
        return {"challenge_id": cid, "options": json.loads(webauthn.options_to_json(options))}

    def login(self, public_url: str, challenge_id: str, credential: dict[str, Any]) -> str:
        challenge = self._take_challenge(challenge_id, "login")
        with self._lock():
            data = self._load()
            passkey = self._verify(data, public_url, challenge, credential)
            token = self._new_session(data, passkey.id)
            self._save(data)
        return token

    @staticmethod
    def _verify(
        data: AuthData, public_url: str, challenge: bytes, credential: dict[str, Any]
    ) -> Passkey:
        rp_id, origin = relying_party(public_url)
        pid = str(credential.get("id", ""))
        passkey = next((p for p in data.passkeys if p.id == pid), None)
        if passkey is None:
            raise AuthError("Den passkey kender vi ikke. Den kan være slettet.")
        try:
            verified = webauthn.verify_authentication_response(
                credential=credential,
                expected_challenge=challenge,
                expected_rp_id=rp_id,
                expected_origin=origin,
                credential_public_key=base64url_to_bytes(passkey.public_key),
                credential_current_sign_count=passkey.sign_count,
                require_user_verification=True,
            )
        except Exception as exc:
            raise AuthError(f"Passkeyen kunne ikke godkendes: {exc}") from exc
        passkey.sign_count = verified.new_sign_count
        passkey.last_used = _now()
        return passkey
