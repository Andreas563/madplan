"""Reminders on the phone, also when the app is closed (Web Push).

Each phone turns them on itself and picks which and when. A text can show on a locked phone, so it
never says anything about gluten, allergies or who lives here. It is encrypted for that one phone
(RFC 8291), so Apple, Google and Mozilla, who deliver it, cannot read it.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import time
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import BaseModel, Field, TypeAdapter, field_validator

from . import backup, choices, groceries, menus, night
from .catalogue import Catalogue
from .files import write_whole
from .offers import DENMARK
from .planner import WEEKDAYS, WeekPlan, note_freeze
from .storage import Storage

log = logging.getLogger(__name__)

Kind = Literal["thaw", "shop", "plan"]
KINDS: tuple[Kind, ...] = ("thaw", "shop", "plan")
MAX_PHONES = 12  # per household
AHEAD = 2  # days before, so there is still time to order
MOST_NAMED = 4  # goods in one text
_PRIVATE = re.compile(
    r"bind|tampon|kondom|inkontinens|trusse|gravid|pille|panodil|ipren|medicin|plaster|creme|øl\b|vin\b|"
    r"spiritus|snus|cigaret", re.IGNORECASE,
)  # fmt: skip
LOOK_EVERY = 300  # seconds
TTL = 4 * 3600  # a phone that is off this long does not get it: it would be too late
# The only servers we ever send to. Anything else could make our server call a machine of theirs.
SERVICES = ("fcm.googleapis.com", "updates.push.services.mozilla.com")
SERVICE_DOMAINS = (".push.apple.com", ".notify.windows.com")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


class Phone(BaseModel):
    """Where one phone gets its reminders, and what it wants."""

    endpoint: str = Field(max_length=1000)
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)
    kinds: list[Kind] = Field(default_factory=lambda: list(KINDS), max_length=len(KINDS))
    hour: int = Field(18, ge=6, le=22, description="Dansk tid.")

    @field_validator("endpoint")
    @classmethod
    def _known_service(cls, url: str) -> str:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if (
            parts.scheme != "https"
            or parts.netloc != host  # no port, user name or password
            or not (host in SERVICES or host.endswith(SERVICE_DOMAINS))
        ):
            raise ValueError("Telefonens beskedtjeneste er ukendt.")
        return url

    @field_validator("p256dh")
    @classmethod
    def _a_key(cls, text: str) -> str:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), _unb64(text))
        return text

    @field_validator("auth")
    @classmethod
    def _a_secret(cls, text: str) -> str:
        if len(_unb64(text)) != 16:
            raise ValueError("Telefonens nøgle er forkert.")
        return text


class SavedPhone(Phone):
    passkey_id: str | None = Field(None, description="Hvem der slog dem til. None: med koden.")
    done: date | None = Field(None, description="Den dag, vi sidst så efter.")


_phones = TypeAdapter(list[SavedPhone])


class PhoneBook:
    """A household's phones with reminders, in ``push.json``."""

    def __init__(self, storage: Storage) -> None:
        self._path = storage.root / "push.json"

    def load(self) -> list[SavedPhone]:
        return _phones.validate_json(self._path.read_bytes()) if self._path.exists() else []

    def _save(self, phones: list[SavedPhone]) -> None:
        write_whole(self._path, _phones.dump_json(phones))

    def find(self, endpoint: str) -> SavedPhone | None:
        return next((p for p in self.load() if p.endpoint == endpoint), None)

    def put(self, phone: SavedPhone) -> None:
        others = [p for p in self.load() if p.endpoint != phone.endpoint]
        self._save([*others, phone][-MAX_PHONES:])

    def remove(self, endpoint: str) -> None:
        phones = self.load()
        if left := [p for p in phones if p.endpoint != endpoint]:
            if len(left) < len(phones):
                self._save(left)
        else:
            self._path.unlink(missing_ok=True)

    def mark(self, endpoint: str, day: date) -> None:
        if phone := self.find(endpoint):  # else it was turned off meanwhile
            self.put(phone.model_copy(update={"done": day}))


# What to say ---------------------------------------------------------------------------------


def _quiet(text: str) -> str:
    """Without a word about health."""
    return " ".join(
        re.sub(r"\w*(?:gluten|laktose|allergi|cøliaki)\w*", "", text, flags=re.IGNORECASE).split()
    )


def _listed(words: list[str]) -> str:
    return " og ".join([", ".join(words[:-1]), words[-1]] if len(words) > 1 else words)


def _as_now(storage: Storage, plan: WeekPlan) -> WeekPlan:
    """The plan with what the app says to freeze now, not what it said when the plan was made."""
    profile = storage.load_profile()
    return note_freeze(plan, profile, choices.for_household(profile, storage.load_recipes(), plan))


def running_out(storage: Storage, catalogue: Catalogue | None, today: date) -> list[str]:
    """What they buy again and again, and may need now. It can be read on a locked phone."""
    book = storage.load_groceries()
    left = groceries.reminders(book, book.items(None), [], today)
    if left and storage.load_profile().hide_treats:
        treats = menus.treat_goods(catalogue, book.regulars)
        left = [d for d in left if d.id not in treats]
    names = [_quiet(d.name) for d in left if not _PRIVATE.search(d.name)]
    return [n[:1].lower() + n[1:] for n in names if n][:MOST_NAMED]


def texts(plans: list[WeekPlan], today: date, out_of: list[str] | None = None) -> dict[Kind, str]:
    """What there is to be reminded of today. ``plans``: the one that counts for each period, the
    latest first. ``out_of``: what is about to run out."""
    out: dict[Kind, str] = {}
    tomorrow = today + timedelta(days=1)
    dinners = [
        d for p in plans for d in p.dinners if d.date == tomorrow and not d.skipped
    ]  # fmt: skip
    if goods := [g for g in dict.fromkeys(_quiet(g) for d in dinners[:1] for g in d.freeze) if g]:
        out["thaw"] = f"Til i morgen: læg {_listed(goods)} fra fryseren i køleskabet."
    then = today + timedelta(days=AHEAD)
    day = WEEKDAYS[then.weekday()]
    if any(p.week_start == then and p.purchase is None for p in plans):
        out["shop"] = f"Madplanen begynder {day}. Husk at bestille varerne."
        if out_of:
            out["shop"] += f" Er I ved at løbe tør for {_listed(out_of)}?"
    last = max((p.week_start + timedelta(days=p.days - 1) for p in plans), default=None)
    if last == then:
        out["plan"] = f"Madplanen slutter {day}. Lav en til de næste dage."
    return out


# Sending -------------------------------------------------------------------------------------


def encrypt(
    text: bytes, phone: Phone, ours: ec.EllipticCurvePrivateKey | None = None, salt: bytes = b""
) -> bytes:
    """RFC 8291 (aes128gcm). ``ours`` and ``salt`` are new for each message; set only in a test."""
    ours, salt = ours or ec.generate_private_key(ec.SECP256R1()), salt or os.urandom(16)
    theirs = _unb64(phone.p256dh)
    shared = ours.exchange(
        ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs)
    )
    our_point = _point(ours.public_key())

    def derive(salt: bytes, secret: bytes, info: bytes, length: int) -> bytes:
        return HKDF(hashes.SHA256(), length, salt, info).derive(secret)

    info = b"WebPush: info\0" + theirs + our_point
    secret = derive(_unb64(phone.auth), shared, info, 32)
    key = derive(salt, secret, b"Content-Encoding: aes128gcm\0", 16)
    nonce = derive(salt, secret, b"Content-Encoding: nonce\0", 12)
    head = salt + (4096).to_bytes(4, "big") + bytes([len(our_point)]) + our_point
    return head + AESGCM(key).encrypt(nonce, text + b"\x02", None)


class Sender:
    """Sends to the phones with our own key (RFC 8292). The key is made the first time, and
    without it every phone must turn its reminders on again."""

    def __init__(self, key_file: Path, contact: str, client: httpx.AsyncClient | None = None):
        if not key_file.exists():
            pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )  # fmt: skip
            write_whole(key_file, pem)
        self._key = serialization.load_pem_private_key(key_file.read_bytes(), None)
        self._contact = contact
        self._client = client or httpx.AsyncClient(timeout=15, follow_redirects=False)
        self.public_key = _b64(_point(self._key.public_key()))

    def _token(self, endpoint: str) -> str:
        parts = urlsplit(endpoint)
        claims = {
            "aud": f"{parts.scheme}://{parts.netloc}", "exp": int(time.time()) + 12 * 3600,
            "sub": self._contact,
        }  # fmt: skip
        signed = ".".join(
            _b64(json.dumps(part).encode()) for part in ({"typ": "JWT", "alg": "ES256"}, claims)
        )
        r, s = utils.decode_dss_signature(
            self._key.sign(signed.encode(), ec.ECDSA(hashes.SHA256()))
        )
        return f"{signed}.{_b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"

    async def send(self, phone: Phone, text: str) -> bool:
        """False: the phone has turned them off. Raises httpx.HTTPError when it did not work."""
        body = json.dumps({"body": text}, ensure_ascii=False).encode()
        res = await self._client.post(
            phone.endpoint, content=encrypt(body, phone),
            headers={
                "Authorization": f"vapid t={self._token(phone.endpoint)}, k={self.public_key}",
                "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                "TTL": str(TTL), "Urgency": "normal",
            },
        )  # fmt: skip
        if res.status_code in (404, 410):
            return False
        if not res.is_success:  # never with the address: it is a secret of the phone
            raise httpx.HTTPError(f"{urlsplit(phone.endpoint).hostname}: {res.status_code}")
        return True

    async def aclose(self) -> None:
        await self._client.aclose()


Households = Callable[[], list[tuple[Storage, set[str], bool]]]


async def remind(
    sender: Sender, households: Households, now: datetime, catalogue: Catalogue | None = None
) -> None:
    """Send what is due this hour. ``households``: each one's files, its passkeys, and whether the
    server's own code may also be used there. A phone whose passkey is gone gets nothing more."""
    here = now.astimezone(DENMARK)
    today = here.date()
    for storage, passkeys, by_code in households():
        book = PhoneBook(storage)
        said: dict[Kind, str] | None = None
        for phone in book.load():
            if not (phone.passkey_id in passkeys or (phone.passkey_id is None and by_code)):
                book.remove(phone.endpoint)
                continue
            if phone.hour != here.hour or phone.done == today:
                continue
            if said is None:
                said = texts(
                    [_as_now(storage, p) for p in storage.periods(3)], today,
                    running_out(storage, catalogue, today),
                )  # fmt: skip
            text = " ".join(said[k] for k in KINDS if k in phone.kinds and k in said)
            try:
                if text and not await sender.send(phone, text):
                    book.remove(phone.endpoint)
                    continue
            except httpx.HTTPError as exc:  # tried again in a few minutes, within the hour
                log.warning("a reminder was not sent: %s", exc or type(exc).__name__)
                continue
            book.mark(phone.endpoint, today)


ALARM_HOURS = range(8, 22)  # Danish time: nobody is woken
BACKUP_LATE = 26 * 3600
STUCK = 12 * 3600  # a night's work that has run this long is not coming back


def troubles(catalogue: Catalogue | None, backups: Path | None, now: datetime) -> list[str]:
    """What has gone wrong on the server, for its owner."""
    found = []
    if catalogue:
        stuck = {
            store for (store, _), run in catalogue.nights().items()
            if run.ended is None and now.timestamp() - run.started > STUCK
        }  # fmt: skip
        bad = [n.store for n in night.report(catalogue) if n.state == "warn" or n.store in stuck]
        if bad:
            found.append(f"Nattens hentning fejlede: {_listed(bad)}.")
    if backups:
        checked = backups / backup.CHECKED
        if not checked.exists() or now.timestamp() - checked.stat().st_mtime > BACKUP_LATE:
            found.append("Sikkerhedskopien er ikke blevet lavet.")
    return found


async def alarm(
    sender: Sender,
    households: Households,
    catalogue: Catalogue | None,
    backups: Path | None,
    told: Path,
    admins: Callable[[], set[str]],
    now: datetime,
) -> None:
    """Also send it to the administrators' phones, once a day while something is wrong. Only those
    that have turned reminders on: the others see it in the app. ``told``: remembers the day we last
    did."""
    here = now.astimezone(DENMARK)
    today = here.date().isoformat()
    if here.hour not in ALARM_HOURS or (told.exists() and told.read_text() == today):
        return
    wrong = await asyncio.to_thread(troubles, catalogue, backups, now)
    if not wrong:
        return
    chosen = admins()
    for storage, _, by_code in households():
        if not by_code:  # administrators are only in the first household
            continue
        for phone in PhoneBook(storage).load():
            if phone.passkey_id not in chosen:
                continue
            try:
                if await sender.send(phone, " ".join(wrong)):
                    write_whole(told, today.encode())
            except httpx.HTTPError as exc:  # tried again in a few minutes
                log.warning("an alarm was not sent: %s", exc or type(exc).__name__)


async def remind_forever(
    sender: Sender,
    households: Households,
    catalogue: Catalogue | None = None,
    sleep: Callable[[float], Awaitable] = asyncio.sleep,
    watch: tuple[Path | None, Path, Callable[[], set[str]]] | None = None,
) -> None:
    """``watch``: the backup folder, where ``alarm`` remembers and who the administrators are;
    None: no alarms."""
    started = True
    while True:
        try:
            await remind(sender, households, datetime.now(DENMARK), catalogue)
        except Exception:
            log.warning("the reminders failed", exc_info=True)
        # Not at once: the night's work and the backup are given time to begin.
        if watch and not started:
            try:
                await alarm(sender, households, catalogue, *watch, datetime.now(DENMARK))
            except Exception:
                log.warning("the alarm failed", exc_info=True)
        started = False
        await sleep(LOOK_EVERY)
