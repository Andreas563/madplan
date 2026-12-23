"""The administrator page in a real browser, with a virtual passkey for each phone. Run by hand like
``test_browser.py``: ``uv run --with playwright pytest tests/test_browser_admin.py``."""

import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from madplan.auth import PasskeyAuth
from madplan.storage import household_dir

from .test_browser_guide import browser, join, make_admin, phone, playwright, site  # noqa: F401

SHOTS = os.environ.get("SHOTS")  # a folder for pictures of the page


def shot(page, name):
    if SHOTS:
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"))


def new_phone(phone, base, url, name, code=False):  # noqa: F811
    page = phone()
    join(page, url, name)
    if code:
        page.check("#rc-ok")
        page.click("#rc-done")
    page.evaluate("state.profile.guide_step = null; saveProfile()")
    page.evaluate("saving")
    page.evaluate("api('/me/guide-done', { method: 'POST' })")
    page.goto(base + "/#os")
    page.reload()
    page.wait_for_selector("#passkeys .line", state="attached")
    return page


def partner_link(page):
    page.click("[data-row=login] > summary")
    page.click("[data-action=invite]")
    url = page.input_value("#invite-url")
    page.click(".sheet-x")
    return url


def test_the_administrator_invites_and_deletes(site, phone):  # noqa: F811
    base, data = site
    andreas = phone()
    andreas.goto(base)
    andreas.click("[data-action=setup]")
    andreas.check("#rc-ok")
    andreas.click("#rc-done")
    andreas.evaluate("state.profile.guide_step = null; saveProfile()")
    andreas.evaluate("saving")
    andreas.goto(base + "/#os")
    andreas.reload()
    andreas.wait_for_selector("#passkeys .line", state="attached")
    assert andreas.locator("[data-action=admin-open]").count() == 0  # not until the server says so
    partner = new_phone(phone, base, partner_link(andreas), "Marie")
    make_admin(andreas, data)

    andreas.click("[data-action=admin-open]")
    andreas.click("[data-action=admin-new]")
    andreas.fill("#admin-form input", "Familien <b>Hansen</b> & co")
    andreas.click("#admin-form button")
    url = andreas.input_value("#invite-url")
    mail = urlsplit(andreas.get_attribute("#admin-mail", "href"))
    assert mail.scheme == "mailto" and mail.path == "" and url in parse_qs(mail.query)["body"][0]
    shot(andreas, "invitation")
    andreas.click(".sheet-x")
    andreas.wait_for_selector("text=venter på første login")

    bo = new_phone(phone, base, url, "Bo", code=True)
    ida = new_phone(phone, base, partner_link(bo), "Ida")
    home = PasskeyAuth(data).overview("")[0][1].id
    folder = household_dir(data, home)
    assert folder.exists()

    # A partner and a friend have no button, and the address and the calls are closed to them.
    for page in (partner, bo):
        assert page.locator("[data-action=admin-open]").count() == 0
        page.goto(base + "/#admin")
        page.reload()
        page.wait_for_selector("#title:has-text('Madplan')")
        status = page.evaluate("api('/admin/overview').catch((e) => e.status)")
        assert status == 403

    andreas.reload()
    card = f"[data-household='{home}']"
    andreas.wait_for_selector(f"{card} :text('Ida')")
    assert andreas.locator(f"{card} b b").count() == 0  # the name is text, not HTML
    shot(andreas, "administrator")

    andreas.click(f"{card} [data-action=admin-limit][aria-label='Færre pladser']")
    andreas.wait_for_selector(f"{card} .stepper b:has-text('5')")
    assert "2 af 5" in andreas.inner_text(card)
    shot(andreas, "loft")
    andreas.click(f"{card} .line:has-text('Ida') [data-action=admin-del-user]")
    andreas.click("#admin-del-user")
    andreas.wait_for_selector("#toast:has-text('er slettet')")
    ida.reload()
    ida.wait_for_selector("[data-action=passkey-login]")
    bo.goto(base + "/#os")
    bo.reload()
    bo.wait_for_selector("[data-row=login] > summary:has-text('mangler')")  # said without unfolding

    andreas.click(f"{card} [data-action=admin-del-home]")
    button = andreas.locator("#admin-del button")
    andreas.fill("#admin-del input", "Familien")
    assert button.is_disabled()
    andreas.fill("#admin-del input", "familien <b>hansen</b> & co")
    shot(andreas, "slet-husstand")
    button.click()
    andreas.wait_for_selector(card, state="detached")
    assert not folder.exists() and home not in (data / "auth.json").read_text()
    bo.reload()
    bo.wait_for_selector("[data-action=passkey-login]")
    bo.click("[data-action=passkey-login]")  # the phone still has the passkey, the server does not
    bo.wait_for_selector("#toast.err")
    for page in (andreas, partner, bo, ida):
        assert page.errors == []
        secret = url.split("=")[1]
        assert not any(secret in address for address, _ in page.sent)  # only ever in a body
