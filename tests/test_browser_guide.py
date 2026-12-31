"""The guide and a partner's own passkey, in a real browser with one virtual passkey for each phone.
Run by hand like ``test_browser.py``: ``uv run --with playwright pytest tests/test_browser_guide.py``.
"""

import socket
import sys
import threading
import time
from datetime import date, timedelta
from pathlib import Path

import pytest
import uvicorn

from madplan.api import create_app
from madplan.auth import PasskeyAuth
from madplan.config import Settings
from madplan.demo import DemoGateway
from madplan.profile import Member, Profile
from madplan.storage import Storage, household_dir

from .test_browser import browser, playwright  # noqa: F401

ROOT = Path(__file__).parent.parent


@pytest.fixture
def site(tmp_path, monkeypatch):
    """An empty server, with stores that other households can log in to."""
    memory, data = tmp_path / "memory", tmp_path / "data"
    memory.mkdir()
    fake = f"{sys.executable} {ROOT / 'tests' / 'fake_handle_mcp.py'}"
    monkeypatch.setenv("HANDLE_LOGIN_COMMAND", fake)
    monkeypatch.setenv("HANDLE_COMMAND", fake)
    monkeypatch.setenv("GUEST_LOGIN_DIR", str(memory))
    monkeypatch.syspath_prepend(str(ROOT / "deploy"))
    for name in ("store_login", "guest_stores"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    import guest_stores

    stores = guest_stores.serve(0)
    threading.Thread(target=stores.serve_forever, daemon=True).start()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    settings = Settings(
        store_mode="demo",
        api_token="t",
        data_dir=data,
        guest_store_url=f"http://127.0.0.1:{stores.server_port}",
    )
    app = create_app(settings, DemoGateway(), DemoGateway())
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://localhost:{port}", data
    server.should_exit = True
    thread.join(5)
    stores.shutdown()


@pytest.fixture
def phone(browser):  # noqa: F811
    """Makes a phone: its own browser with its own passkeys, which no other phone can use."""
    contexts = []

    def new():
        context = browser.new_context(
            service_workers="block", viewport={"width": 390, "height": 844}, locale="da-DK"
        )
        context.set_default_timeout(8_000)
        contexts.append(context)
        page = context.new_page()
        page.errors, page.sent = [], []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.on("request", lambda r: page.sent.append((r.url, r.post_data or "")))
        page.answer = lambda d: d.accept()
        page.on("dialog", page.answer)
        cdp = context.new_cdp_session(page)
        cdp.send("WebAuthn.enable")
        cdp.send("WebAuthn.addVirtualAuthenticator", {"options": {
            "protocol": "ctap2", "ctap2Version": "ctap2_1", "transport": "internal",
            "hasResidentKey": True, "hasUserVerification": True, "isUserVerified": True,
            "hasPrf": True, "automaticPresenceSimulation": True,
        }})  # fmt: skip
        return page

    yield new
    for c in contexts:
        c.close()


def go(page, text="Videre"):
    step = page.locator(".guide-bar i.on").count()
    page.click(f"#guide-next:has-text('{text}')")
    page.wait_for_selector(f".guide-bar i.on:nth-child({step + 1})")


def add(page, key, words):
    page.fill(f"[data-chip-add='{key}'] input", words)
    page.click(f"[data-chip-add='{key}'] button")


def saved_code(page):
    page.check("#rc-ok")
    page.click("#rc-done")


def close_guide(page):
    page.click("[data-action=guide-close]")
    page.wait_for_selector("#tabs:not([hidden])")


def open_settings(page):
    """With every row unfolded."""
    page.click("[data-tab=os]")
    page.wait_for_selector(".fold")
    page.evaluate("document.querySelectorAll('.fold').forEach((d) => { d.open = true; })")


def settings(page):
    open_settings(page)
    page.wait_for_selector("#passkeys .line")


def link(page, family=None):
    settings(page)
    if family:
        page.click("[data-action=admin-open]")
        page.click("[data-action=admin-new]")
        page.fill("#admin-form input", family)
        page.click("#admin-form button")
    else:
        page.click("[data-action=invite]")
    page.wait_for_selector("#invite-url")
    url = page.input_value("#invite-url")
    page.click(".sheet-x")
    return url


def make_admin(page, data):
    """What ``madplan admin`` does on the server."""
    assert PasskeyAuth(data).set_admin(page.evaluate("state.me.passkey_id"), True)
    page.reload()
    page.wait_for_selector("#tabs:not([hidden])")


def join(page, url, name):
    page.goto(url)
    page.fill("#invite input", name)
    page.click("#invite button")
    page.wait_for_selector(".guide-bar")


def celiac(page, i=0):
    """Gluten first, and then coeliac disease below it."""
    box = page.locator(f"[data-allergy-pick='{i}']")
    assert box.locator("[data-what=celiac]").count() == 0
    box.locator("[data-a=gluten]").click()
    assert box.locator("[data-what=traces]").is_disabled()
    box.locator("[data-what=celiac]").check()
    box.locator("[data-what=traces]").uncheck()


def owner_through_the_guide(page, base):
    page.goto(base)
    page.click("[data-action=setup]")
    saved_code(page)
    page.fill("[data-member='0'][data-field=name]", "Anna")
    page.click("[data-action=member-add]")
    page.fill("[data-member='1'][data-field=name]", "Voksen 2")
    go(page)
    assert "Ingen har allergier" in page.inner_text("#guide-next")
    celiac(page)
    assert page.inner_text("#guide-next") == "Videre"
    go(page)


def test_the_guide_saves_as_it_goes_and_is_only_shown_once(site, phone):
    base, data = site
    page = phone()
    owner_through_the_guide(page, base)
    page.fill("[data-chip-add=likes] input", "laks, tacos")  # typed, but "Tilføj" is not pressed
    go(page)
    page.reload()  # the phone was closed: the guide goes on where it was
    page.wait_for_selector("text=Noget, I aldrig vil købe?")
    add(page, "never_buy", "koriander, blåhval")
    page.wait_for_selector("#never-hits :text('stødt koriander')")
    assert "blåhval" in page.inner_text("#never-hits")
    go(page)
    page.click(".choices label:has([data-rule=max_cook_minutes][value='30'])")
    go(page)
    page.reload()  # opened right on this step, so the list is fetched here too
    page.wait_for_selector("text=Hvis opskrifter?")
    page.wait_for_selector("[name=recipe-source]")
    assert page.input_value("[name=recipe-source]:checked") == "valdemarsro"
    page.click(".choices label:has([name=recipe-source][value=madplan])")
    go(page)
    go(page)
    assert page.is_checked("#show-treats")  # sweets show, unless they say no
    page.click("label:has(#show-treats)")
    go(page)
    page.wait_for_selector("text=I er klar")
    assert "Højst 30 min" in page.inner_text("#main")
    page.click("[data-action=guide-close]")
    profile = Storage(data).load_profile()
    assert profile.hide_treats
    assert profile.guide_step is None and profile.likes == ["laks", "tacos"]
    assert profile.never_buy == ["koriander", "blåhval"] and profile.rules.max_cook_minutes == 30
    assert [(m.name, m.celiac) for m in profile.members] == [("Anna", True), ("Voksen 2", False)]
    page.reload()
    page.wait_for_selector("#tabs:not([hidden])")
    # They can open it themselves, and looking changes nothing.
    settings(page)
    page.click("[data-action=guide-open]")
    page.wait_for_selector("text=Hvem spiser med?")
    page.click("[data-action=guide-close]")
    page.wait_for_selector("#tabs:not([hidden])")
    assert Storage(data).load_profile() == profile
    assert page.errors == []


def heading(page, text):
    page.wait_for_selector(f"#main h2:text-is('{text}')")


def test_the_phones_back_button_never_goes_past_the_allergies(site, phone):
    base, data = site
    page = phone()
    out = {"logged_in": False, "email": None}
    page.route("**/store-logins", lambda r: r.fulfill(json={"nemlig": out, "rema1000": out}))
    page.goto(base)
    page.click("[data-action=setup]")
    saved_code(page)
    heading(page, "Hvem spiser med?")
    assert page.locator("[data-action=guide-skip], [data-action=guide-close]").count() == 0
    go(page)
    heading(page, "Allergier")
    assert page.locator("[data-action=guide-skip], [data-action=guide-close]").count() == 0
    assert page.is_hidden("#tabs")
    page.go_back()
    heading(page, "Hvem spiser med?")
    page.goto(f"{base}/#indkob")  # an address does not get them past it either
    page.reload()
    heading(page, "Allergier")
    profile = Storage(data).load_profile()
    assert profile.guide_step == 1 and profile.gluten_free
    go(page, "Ingen har allergier. Videre")
    for _ in range(2):
        go(page)
    heading(page, "Jeres uge")
    page.locator("label:has([data-rule=easy])").click()
    page.click("[data-key=ready_dinners][data-d='1']")
    assert page.is_checked("[data-rule=easy]")
    page.click("[data-key=fish_dinners][data-d='1']")  # fish days are not tucked away
    page.click("[data-row=advice] summary")
    page.click("[data-key=vegetarian_dinners][data-d='1']")  # drawn again, and still open
    page.click("[data-key=vegetarian_dinners][data-d='1']")
    assert "🫘 4" in page.inner_text("[data-row=advice] summary")
    assert page.is_visible("[data-key=max_red_meat_dinners][data-d='1']")
    page.click("[data-row=advice] summary")
    go(page)
    go(page)
    heading(page, "Hvor handler I?")
    page.wait_for_selector("[data-login-row=nemlig] .login-row")
    assert page.input_value("[name=home_store]:checked") == "nemlig"
    assert page.locator("[data-login-row=rema1000] button").count() == 0
    page.go_back()
    heading(page, "Hvis opskrifter?")
    for _ in range(3):
        go(page)
    summary = page.inner_text("#main")
    assert "Nem mad og 1 dag med færdigret" in summary and "nemlig.com. Priser også fra" in summary
    assert "Alle retter i madplanen er glutenfri" in summary  # nobody asked for ordinary goods
    page.go_back()
    page.wait_for_selector("#tabs:not([hidden])")
    page.click("[data-action=new-plan]")
    assert page.is_checked("#np-easy") and page.inner_text("#np-ready") == "1"
    page.click("#sheet .sheet-x")
    # Opened again from the settings: back goes a step back, and then out of the guide.
    settings(page)
    page.click("[data-action=guide-open]")
    go(page)
    page.go_back()
    heading(page, "Hvem spiser med?")
    page.go_back()
    page.wait_for_selector("#tabs:not([hidden])")
    saved = Storage(data).load_profile()
    assert (
        saved.guide_step is None
        and saved.rules.easy is True
        and saved.rules.fish_dinners == 3
        and saved.gluten_free
    )
    assert page.errors == []


@pytest.mark.parametrize("guests", [False, True])
def test_a_partner_joins_with_their_own_passkey(site, phone, guests):
    base, data = site
    ours, theirs = phone(), phone()
    owner_through_the_guide(ours, base)
    ours.click("[data-action=guide-skip]")
    close_guide(ours)
    home = "main"
    if guests:
        make_admin(ours, data)
        url = link(ours, "Familien Hansen")
        ours = phone()
        join(ours, url, "Bo")
        saved_code(ours)
        ours.fill("[data-member='0'][data-field=name]", "Anna")
        ours.click("[data-action=member-add]")
        ours.fill("[data-member='1'][data-field=name]", "Voksen 2")
        go(ours)
        assert ours.locator("[data-a=gluten]").count() == 0  # not before they have said yes
        ours.click("[data-action=consent]")
        ours.wait_for_selector("#consent", state="detached")
        celiac(ours)
        go(ours)
        ours.click("[data-action=guide-skip]")
        close_guide(ours)
        settings(ours)
        ours.click("[data-login-row=nemlig] [data-action=store-login]")
        ours.fill("#store-login [name=email]", "gaest@b.dk")
        ours.fill("#store-login [name=password]", "hemmeligt-kodeord-123")
        ours.click("#store-login button")
        ours.wait_for_selector("[data-login-row=nemlig] .ok")
        other = PasskeyAuth(data).overview("")[0][1]
        home = other.id
        assert other.name == "Familien Hansen"
    storage = Storage(household_dir(data, home))
    before = storage.load_profile()

    url = link(ours)
    assert ("~" in url) == guests  # the key to the store logins, after "#"
    join(theirs, url, "Marie")
    if guests:
        theirs.click("#join-key")
        theirs.wait_for_selector("#sheet", state="hidden")
        key = url.split("~")[1]
        assert not any(key in part for r in theirs.sent for part in r)  # never sent to join
    assert theirs.locator("[data-rule], [data-root], [data-store-toggle]").count() == 0
    theirs.click("[data-action=guide-me][data-i=new]")
    heading(theirs, "Om dig")
    theirs.go_back()  # they chose wrong
    heading(theirs, "Hvem er du?")
    theirs.click("[data-action=guide-me][data-i='1']")
    assert theirs.input_value("[data-member='1'][data-field=name]") == "Marie"
    theirs.click("[data-a=mælk]")
    go(theirs)
    add(theirs, "members.1.dislikes", "lever")
    add(theirs, "never_buy", "koriander")
    theirs.wait_for_selector("[data-chip-add=never_buy]")
    go(theirs)
    close_guide(theirs)

    after = storage.load_profile()
    assert len(after.members) == 2 and after.home_store == before.home_store
    assert after.members[0] == before.members[0]  # the household's answers stand
    assert after.members[1].name == "Marie" and after.members[1].allergies == ["mælk"]
    assert after.members[1].dislikes == ["lever"] and after.never_buy == ["koriander"]
    assert after.stores == before.stores and after.rules == before.rules

    # Two passkeys, two phones, one household. Each logs in with its own.
    ids = {p.evaluate("state.me.passkey_id") for p in (ours, theirs)}
    assert len(ids) == 2 and {p.id for p in PasskeyAuth(data).passkeys(home)} == ids
    settings(theirs)
    theirs.click("[data-action=logout]")
    theirs.click("[data-action=passkey-login]")
    theirs.wait_for_selector("#tabs:not([hidden])")  # and the guide does not come again
    assert theirs.evaluate("state.me.guide") == "done"
    if guests:  # their own passkey opens the store login
        assert theirs.evaluate("Vault.current()") is None
        opened = theirs.evaluate("unlockStores().then((ok) => ok && Vault.current())")
        assert opened == key

    # The link works once, and whoever is removed is out.
    again = phone()
    again.goto(url)
    again.fill("#invite input", "Fremmed")
    again.click("#invite button")
    again.wait_for_selector("#toast.err")
    settings(ours)
    ours.click("#passkeys .line:has-text('Marie') [data-action=passkey-del]")
    ours.wait_for_selector("text=er fjernet")
    theirs.reload()
    theirs.wait_for_selector("[data-action=passkey-login]")
    assert ours.errors == [] and theirs.errors == []


def test_coeliac_disease_is_under_gluten_and_old_choices_stand(site, phone):
    """One person from before it was moved, for each way it could be saved."""
    base, data = site
    people = [
        Member(name="Kun", celiac=True), Member(name="Begge", celiac=True, allergies=["gluten"]),
        Member(name="Allergi", allergies=["gluten", "mælk"]), Member(name="Ingen"),
    ]  # fmt: skip
    Storage(data).save_profile(Profile(members=people))
    old = Storage(data).load_profile()
    page = phone()
    answers = []
    page.remove_listener("dialog", page.answer)
    page.on("dialog", lambda d: d.accept() if answers.pop(0) else d.dismiss())
    page.add_init_script("localStorage.setItem('madplan.kode', 't')")
    page.goto(base)
    open_settings(page)
    texts = page.locator("[data-allergy-text]").all_inner_texts()
    assert texts == ["gluten (cøliaki)", "gluten (cøliaki)", "gluten, mælk", "ingen"]
    for summary in page.locator(".allergies summary").all():
        summary.click()

    def shown(i):
        box = page.locator(f"[data-allergy-pick='{i}']")
        gluten = box.locator("[data-a=gluten]").get_attribute("aria-pressed") == "true"
        return gluten, *(
            box.locator(f"[data-what={w}]").is_checked() if gluten else None
            for w in ("celiac", "traces")
        )

    assert [shown(i) for i in range(4)] == [
        (True, True, False), (True, True, True), (True, False, True), (False, None, None)
    ]  # fmt: skip
    assert Storage(data).load_profile() == old  # looking changes nothing

    def saved(i):
        page.evaluate("saving")
        m = Storage(data).load_profile().members[i]
        return m.celiac, m.allergies

    first = page.locator("[data-allergy-pick='0']")
    answers.append(False)
    first.locator("[data-a=gluten]").click()  # asked first, and they said no
    assert shown(0) == (True, True, False) and saved(0) == (True, []) and answers == []
    first.locator("[data-what=celiac]").uncheck()  # gluten stays, and is never checked less
    assert shown(0) == (True, False, True) and saved(0) == (False, ["gluten"])
    first.locator("[data-what=celiac]").check()
    assert saved(0) == (True, ["gluten"])  # traces are only let through when they say so
    answers.append(True)
    first.locator("[data-a=gluten]").click()
    assert shown(0) == (False, None, None) and saved(0) == (False, [])
    assert page.locator("[data-how=ordinary]").is_disabled()  # the others
    assert page.locator("[data-a=gluten][data-how=avoids]").count() == 0
    assert page.errors == []


def test_a_baby_needs_no_birth_date_and_the_app_asks_later(site, phone):
    base, data = site
    long_ago = date.today() - timedelta(days=200)
    people = [Member(name="Anna"), Member(name="Bo", age_group="baby", age_checked=long_ago)]
    Storage(data).save_profile(Profile(members=people))
    page = phone()
    page.add_init_script("localStorage.setItem('madplan.kode', 't')")
    page.goto(base)
    open_settings(page)
    assert page.locator("input[type=date]").count() == 0
    page.click(".choices label:has([name=age-0][value=baby])")
    page.evaluate("saveProfile()")
    assert Storage(data).load_profile().members[0].age_checked == date.today()
    page.click(".choices label:has([name=age-0][value=voksen])")
    page.evaluate("saveProfile()")
    page.click("[data-tab=uge]")
    page.click("[data-action=new-plan]")
    page.click("[data-action=make-plan]")
    page.wait_for_selector("#baby-ask", timeout=60000)
    page.click("[data-action=baby-still]", timeout=60000)
    assert page.locator("#baby-ask").count() == 0
    page.evaluate("saving")
    assert Storage(data).load_profile().members[1].age_group == "baby"
    page.evaluate("state.profile.members[1].age_checked = '2026-01-01'; renderWeek()")
    page.click("[data-action=baby-older]")
    page.evaluate("saving")
    bo = Storage(data).load_profile().members[1]
    assert (bo.age_group, bo.age_checked) == ("småbarn", None)
    assert page.errors == []


def test_ordinary_goods_are_an_answer_and_gluten_takes_it_back(site, phone):
    base, data = site
    Storage(data).save_profile(Profile(members=[Member(name="Anna"), Member(name="Bo")]))
    page = phone()
    answers = [False, True]
    page.remove_listener("dialog", page.answer)
    page.on("dialog", lambda d: d.accept() if answers.pop(0) else d.dismiss())
    page.add_init_script("localStorage.setItem('madplan.kode', 't')")
    page.goto(base)
    open_settings(page)

    def saved():
        page.evaluate("saving")
        return Storage(data).load_profile().ordinary_goods

    def pressed():
        return page.get_attribute("[data-how=ordinary]", "aria-pressed") == "true"

    assert not pressed()
    page.click("[data-how=ordinary]")  # asked first, and they said no
    assert not pressed() and not saved()
    page.click("[data-how=ordinary]")
    assert pressed() and saved() and answers == []
    page.click("[data-tab=uge]")
    page.click("[data-action=new-plan]")
    page.click("[data-action=make-plan]")
    page.wait_for_selector(".week-head", timeout=60000)
    assert "almindelige varer" in page.inner_text(".week-head")
    open_settings(page)
    page.locator(".allergies summary").first.click()
    page.click("[data-allergy-pick='0'] [data-a=gluten]")
    assert not pressed() and page.is_disabled("[data-how=ordinary]") and not saved()
    page.click("[data-tab=uge]")
    page.wait_for_selector(".week-head :text('glutenfrit')")
    open_settings(page)
    page.locator(".allergies summary").first.click()
    page.click("[data-allergy-pick='0'] [data-a=gluten]")  # off again: they must answer anew
    assert not pressed() and page.is_enabled("[data-how=ordinary]") and not saved()
    assert page.errors == []
