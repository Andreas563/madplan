/* The key to a household's store logins. Only for the other households, see src/madplan/vault.py.
   The key is random and only in memory here. The server has a copy for each phone, locked with that
   phone's passkey (the WebAuthn "prf" extension), which never leaves the phone. */
"use strict";

const Vault = (() => {
  const SALT = new TextEncoder().encode("madplan butikslogin v1");
  let key = null; // the household's key, base64url

  /** Ask the passkey (Face ID) for its secret. Nothing from this is sent to the server. */
  async function secret(passkeyIds) {
    let cred;
    try {
      cred = await navigator.credentials.get({ publicKey: {
        challenge: crypto.getRandomValues(new Uint8Array(32)), userVerification: "required",
        allowCredentials: passkeyIds.map((id) => ({ type: "public-key", id: b64ToBuf(id) })),
        extensions: { prf: { eval: { first: SALT } } },
      } });
    } catch (err) {
      throw new Error(passkeyError(err));
    }
    const first = cred.getClientExtensionResults().prf?.results?.first;
    if (!first) throw new Error("Denne telefon eller browser kan ikke låse butikslogin med passkey. Opdatér telefonen, eller handl ind fra listen.");
    const base = await crypto.subtle.importKey("raw", first, "HKDF", false, ["deriveKey"]);
    const lock = await crypto.subtle.deriveKey(
      { name: "HKDF", hash: "SHA-256", salt: SALT, info: new TextEncoder().encode("lås") },
      base, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
    return { id: cred.id, lock };
  }

  async function saveFor({ id, lock }, value) {
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const sealed = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, lock, b64ToBuf(value)));
    const both = new Uint8Array(iv.length + sealed.length);
    both.set(iv); both.set(sealed, iv.length);
    await api("/vault/key", { method: "PUT", body: { passkey_id: id, locked_key: bufToB64(both) } });
  }

  /** This phone's own passkey. Without it the phone may offer to use the partner's phone instead. */
  async function mine() {
    if (state.me?.passkey_id) return [state.me.passkey_id];
    return (await api("/auth/passkeys")).map((p) => p.id);
  }

  class NoKey extends Error {}

  /** Get the key, with Face ID the first time after the app was opened. ``create``: make one if the
      household has none yet. */
  async function unlock({ create = false } = {}) {
    if (key) return key;
    const [vault, ids] = await Promise.all([api("/vault"), mine()]);
    const some = Object.keys(vault.keys).length > 0;
    if (!some && !create) throw new NoKey("Log ind på en butik først.");
    const own = await secret(ids);
    const locked = vault.keys[own.id];
    if (locked) {
      const raw = new Uint8Array(b64ToBuf(locked));
      key = bufToB64(await crypto.subtle.decrypt({ name: "AES-GCM", iv: raw.slice(0, 12) }, own.lock, raw.slice(12)));
    } else if (some) {
      throw new NoKey("Denne telefon har ikke nøglen til jeres butikslogin.");
    } else {
      const fresh = bufToB64(crypto.getRandomValues(new Uint8Array(32)));
      await saveFor(own, fresh);
      key = fresh;
    }
    return key;
  }

  /** Let this phone use the key it got in an invitation link. */
  async function join(value) {
    await saveFor(await secret(await mine()), value);
    key = value;
  }

  return { unlock, join, NoKey, lock: () => (key = null), current: () => key };
})();
