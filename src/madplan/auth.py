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
household ("main") owns the server and is the only one with store logins. It can also make a link
that starts a new, separate household. ``MADPLAN_API_TOKEN`` only opens "main".
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import tempfile
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import webauthn
from pydantic import BaseModel, Field
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

SESSION_DAYS = 365
INVITE_MINUTES = 30  # it opens the whole household, so only while they sit together
FAMILY_INVITE_DAYS = 7  # it opens nothing of ours, and a friend may first read it tomorrow
CHALLENGE_SECONDS = 300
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


class PasskeyInfo(BaseModel):
    id: str
    name: str
    created: datetime
    last_used: datetime | None = None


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
    label: str | None = None  # who it is for, when it starts a new household


class InviteInfo(BaseModel):
    id: str
    label: str | None = None
    new_household: bool
    expires: datetime


class HouseholdInfo(BaseModel):
    id: str
    label: str | None = Field(None, description="Det navn, ejeren skrev på invitationen.")
    created: datetime
    phones: int


class AuthData(BaseModel):
    passkeys: list[Passkey] = Field(default_factory=list)
    sessions: list[Session] = Field(default_factory=list)
    invites: list[Invite] = Field(default_factory=list)
    labels: dict[str, str] = Field(default_factory=dict)  # {household: who it was made for}
    recovery_hash: str | None = None  # the main household's
    recovery_hashes: dict[str, str] = Field(default_factory=dict)  # the other households'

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


def _recovery_code() -> str:
    """Easy to write down: 5 groups of 4 letters and digits, no 0/O or 1/l/I (about 120 bits)."""
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(alphabet) for _ in range(25))
    return "-".join(raw[i : i + 5] for i in range(0, 25, 5))


def _norm(code: str) -> str:
    return "".join(c for c in code.upper() if c.isalnum())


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
        self._lock = threading.Lock()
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
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data.model_dump_json(indent=2))
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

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
        with self._lock:
            data = self._load()
            code = self._new_recovery(data, household)
            self._save(data)
        return code

    def recovery_valid(self, code: str) -> bool:
        return bool(code) and self._load().recovery_household(code) is not None

    def passkeys(self, household: str) -> list[PasskeyInfo]:
        return [
            PasskeyInfo(**p.model_dump()) for p in self._load().passkeys if p.household == household
        ]

    def delete_passkey(self, passkey_id: str, household: str) -> bool:
        """Delete one of the household's own passkeys. Never the last one: then only the recovery
        code would open the household."""
        with self._lock:
            data = self._load()
            own = [p.id for p in data.passkeys if p.household == household]
            if passkey_id not in own:
                return False
            if len(own) == 1:
                raise AuthError("Det er den sidste passkey. Opret en ny, før du sletter den.")
            data.passkeys = [p for p in data.passkeys if p.id != passkey_id]
            data.sessions = [s for s in data.sessions if s.passkey_id != passkey_id]
            # Whoever is removed may have made a link to come back with.
            data.invites = [i for i in data.invites if i.household != household]
            self._save(data)
            return True

    def passkey_of(self, token: str) -> Passkey | None:
        """The passkey a session was opened with."""
        data = self._load()
        h = _hash(token)
        pid = next((s.passkey_id for s in data.sessions if secrets.compare_digest(s.hash, h)), None)
        return next((p for p in data.passkeys if p.id == pid), None)

    def finish_guide(self, passkey_id: str) -> None:
        with self._lock:
            data = self._load()
            for p in data.passkeys:
                if p.id == passkey_id and p.guide:
                    p.guide = "done"
            self._save(data)

    # Households ------------------------------------------------------------------------------

    def households(self) -> list[HouseholdInfo]:
        """The other households, oldest first. Nothing about what is in them."""
        found: dict[str, HouseholdInfo] = {}
        data = self._load()
        for p in sorted(data.passkeys, key=lambda p: p.created):
            if p.household == MAIN:
                continue
            info = found.setdefault(
                p.household,
                HouseholdInfo(
                    id=p.household, label=data.labels.get(p.household), created=p.created, phones=0
                ),
            )
            info.phones += 1
        return list(found.values())

    def delete_household(self, household: str) -> bool:
        """Remove every way into another household. The caller deletes its files."""
        if household == MAIN:
            raise AuthError("Den første husstand kan ikke slettes her.")
        with self._lock:
            data = self._load()
            gone = {p.id for p in data.passkeys if p.household == household}
            data.passkeys = [p for p in data.passkeys if p.id not in gone]
            data.sessions = [s for s in data.sessions if s.passkey_id not in gone]
            data.invites = [i for i in data.invites if i.household != household]
            data.recovery_hashes.pop(household, None)
            data.labels.pop(household, None)
            self._save(data)
        return bool(gone)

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
            with self._lock:  # read again: someone else may have changed the file
                data = self._load()
                found = find(data)
                if found:
                    found[0].expires = now + timedelta(days=SESSION_DAYS)
                    self._save(data)
        return found[1] if found else None

    def end_session(self, token: str) -> None:
        with self._lock:
            data = self._load()
            data.sessions = [s for s in data.sessions if s.hash != _hash(token)]
            self._save(data)

    # Invitations -----------------------------------------------------------------------------

    def new_invite(
        self, household: str | None, by: str | None = None, label: str | None = None
    ) -> tuple[str, datetime]:
        """``household``: the one to join. None: start a new, separate one, for ``label``."""
        code = secrets.token_urlsafe(24)
        lasts = (
            timedelta(minutes=INVITE_MINUTES) if household else timedelta(days=FAMILY_INVITE_DAYS)
        )
        expires = _now() + lasts
        with self._lock:
            data = self._load()
            data.invites.append(Invite(
                hash=_hash(code), expires=expires, household=household or secrets.token_hex(8),
                by=household or by or MAIN, label=label,
            ))  # fmt: skip
            self._save(data)
        return code, expires

    def invites(self, by: str) -> list[InviteInfo]:
        """The household's links that nobody has used yet. Never the code itself."""
        return [
            InviteInfo(
                id=i.hash[:16], label=i.label, new_household=i.household != by, expires=i.expires
            )
            for i in self._load().invites
            if i.by == by and i.expires > _now()
        ]

    def cancel_invite(self, invite_id: str, by: str) -> bool:
        with self._lock:
            data = self._load()
            kept = [i for i in data.invites if i.by != by or i.hash[:16] != invite_id]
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
        cid = secrets.token_urlsafe(16)
        self._challenges[cid] = (challenge, kind, now + CHALLENGE_SECONDS)
        return cid

    def _take_challenge(self, cid: str, kind: str) -> bytes:
        entry = self._challenges.pop(cid, None)
        if entry is None or entry[1] != kind or entry[2] < time.monotonic():
            raise AuthError("Forsøget er udløbet. Prøv igen.")
        return entry[0]

    # Register --------------------------------------------------------------------------------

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
        with self._lock:
            data = self._load()
            new_code: str | None = None
            guide: Literal["own"] | None = None
            if setup:
                if data.passkeys:  # checked again under the lock: only one owner
                    raise AuthError("Madplanen er allerede sat op. Log ind, eller bed om et link.")
                household = MAIN
                new_code = self._new_recovery(data, household)
            elif recovery is not None:
                by_token = bool(recovery_token) and secrets.compare_digest(
                    recovery.strip(), recovery_token or ""
                )
                owner = MAIN if by_token else data.recovery_household(recovery)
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
                    if found.label:
                        data.labels[household] = found.label
            pid = bytes_to_base64url(verified.credential_id)
            if any(p.id == pid and p.household != household for p in data.passkeys):
                raise AuthError("Den passkey hører til en anden madplan.")
            data.passkeys = [p for p in data.passkeys if p.id != pid]
            data.passkeys.append(
                Passkey(
                    id=pid,
                    public_key=bytes_to_base64url(verified.credential_public_key),
                    sign_count=verified.sign_count,
                    name=name.strip()[:60] or "Telefon",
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
        rp_id, origin = relying_party(public_url)
        pid = str(credential.get("id", ""))
        with self._lock:
            data = self._load()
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
                raise AuthError(f"Login med passkey fejlede: {exc}") from exc
            passkey.sign_count = verified.new_sign_count
            passkey.last_used = _now()
            token = self._new_session(data, pid)
            self._save(data)
        return token
