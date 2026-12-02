"""! @file
@brief Quick pairing (pairing.py): a small QR, the phone's half sent over the network,
the same four words on both screens, both sides confirm; the phone's key ends up pinned
on its device row and the phone gets its pairing code sealed to that key."""
import json

import pytest

from modules.family_share import crypto as fc
from modules.family_share import pairing
from modules.family_share import peer_client as pc

# the vector the app's unit test pins too (android .../SasTest.kt): both sides must
# compute the same four words from the same session and keys
VECTOR = ("abcdefghijklmnop", bytes(range(32)), bytes(range(32, 64)), ["gift", "lock", "fish", "hammer"])


def test_words_vector_and_lists():
    s, spub, dpub, want = VECTOR
    assert pairing.words(s, spub, dpub) == want
    assert len(set(pairing.WORDS)) == 64 and len(pairing.PICTURES) == 64
    assert pairing.words(s, spub, bytes(range(1, 33))) != want         # another key, other words


def test_link_is_short_and_sparse():
    sid = pairing.new_session_id()
    assert len(sid) == 26 and sid.isalnum() and sid == sid.lower()
    text = pairing.link(sid, ["http://192.168.1.20:8000/", "https://photos.example.com", "http://192.168.1.20:8000"])
    assert text == f"cimfamily://pair?s={sid}&u=http://192.168.1.20:8000&u=https://photos.example.com"
    assert len(text) < 120          # vs ~400+ for a whole pairing code


def test_sessions_first_claim_wins_and_expire():
    now = [1000.0]
    ss = pairing.Sessions(ttl=60, clock=lambda: now[0])
    sid = ss.start(peer_id=7, user_id=1)
    a, b = {"pub": "A", "name": "a", "id": "", "key": "k"}, {"pub": "B", "name": "b", "id": "", "key": "k"}
    assert ss.claim(sid, a)[1] is None
    assert ss.claim(sid, a)[1] is None                  # the same phone asking again
    assert ss.claim(sid, b) == (None, "taken")
    assert ss.phone_says(sid, "B", True) is None        # only the claimant speaks for the phone
    now[0] += 61
    assert ss.get(sid) is None and ss.claim(sid, a) == (None, "expired")
    sid2 = ss.start(7, 1)
    ss.start(7, 1)                                       # a new QR for the row ends the old one
    assert ss.get(sid2) is None


@pytest.fixture
def device(client, app):
    host = app.module_host
    keep = host.config.get("family_share_my_url")
    host.config["family_share_my_url"] = "https://photos.example.com"
    r = client.post("/api/family_share/devices/save", json={"name": "quickphone", "folder": "phone/quick"}).get_json()
    assert r["ok"], r
    yield r["id"]
    client.post("/api/family_share/devices/delete", json={"id": r["id"]})
    host.config["family_share_my_url"] = keep


def _claim(client, sid, priv, name="Pixel 9"):
    return client.post("/api/family_share/inbound/pair_claim",
                       json={"s": sid, "pub": fc.public_key(priv), "name": name, "id": "phone-id-1", "key": "phone-secret"})


def test_quick_pairing_end_to_end(client, app, device):
    start = client.post("/api/family_share/devices/pair_start", json={"id": device}).get_json()
    assert start["ok"] and start["link"].startswith("cimfamily://pair?s=" + start["session"])
    assert "https://photos.example.com" in start["urls"]
    sid = start["session"]
    assert client.get(f"/api/family_share/devices/pair_status?s={sid}").get_json()["state"] == "waiting"
    priv = fc.generate_private_key()
    c = _claim(client, sid, priv).get_json()
    assert c["ok"] and c["pub"]
    server_pub = c["pub"]
    # someone else's claim on the same session is refused
    assert _claim(client, sid, fc.generate_private_key()).status_code == 409
    st = client.get(f"/api/family_share/devices/pair_status?s={sid}").get_json()
    want = pairing.words(sid, fc.b64d(server_pub), fc.b64d(fc.public_key(priv)))
    assert st["state"] == "claimed" and st["words"] == want and st["phone_name"] == "Pixel 9"
    assert len(st["pictures"]) == 4
    # the phone says the words match; nothing comes until the server side says so too
    res = client.post("/api/family_share/inbound/pair_result", json={"s": sid, "pub": fc.public_key(priv), "ok": True})
    assert res.get_json() == {"ok": True, "state": "claimed"}
    ok = client.post("/api/family_share/devices/pair_confirm", json={"s": sid, "ok": True}).get_json()
    assert ok["ok"] and ok["fingerprint"] == fc.fingerprint(fc.public_key(priv))
    row = app._db().execute("SELECT pub_key, key_out, instance_id FROM fs_peers WHERE id=?", (device,)).fetchone()
    assert tuple(row) == (fc.public_key(priv), "phone-secret", "phone-id-1")
    # the phone collects its pairing code, sealed to its own key
    r = client.post("/api/family_share/inbound/pair_result", json={"s": sid, "pub": fc.public_key(priv)})
    assert r.status_code == 200 and r.headers.get("X-Family-Env")
    body = json.loads(fc.Opener(priv, server_pub, json.loads(r.headers["X-Family-Env"])).open_bytes(r.get_data()))
    code = fc.parse_pairing_code(body["code"])
    assert body["state"] == "paired" and code["pub_key"] == server_pub and code["my_name"] == "quickphone"
    # the session is over; the phone now talks to the server with that code
    assert client.post("/api/family_share/inbound/pair_result",
                       json={"s": sid, "pub": fc.public_key(priv)}).status_code == 410
    ping = client.get("/api/family_share/inbound/ping",
                      headers={pc.HEADER_PEER: "quickphone", pc.HEADER_KEY: code["key_out"]}).get_json()
    assert ping["ok"] and ping["peer_fingerprint"] == fc.fingerprint(fc.public_key(priv))


def test_words_dont_match_means_no_pairing(client, app, device):
    sid = client.post("/api/family_share/devices/pair_start", json={"id": device}).get_json()["session"]
    priv = fc.generate_private_key()
    assert _claim(client, sid, priv).get_json()["ok"]
    assert client.post("/api/family_share/devices/pair_confirm", json={"s": sid, "ok": False}).get_json()["state"] == "rejected"
    r = client.post("/api/family_share/inbound/pair_result", json={"s": sid, "pub": fc.public_key(priv), "ok": True})
    assert r.get_json()["state"] == "rejected"
    assert not app._db().execute("SELECT pub_key FROM fs_peers WHERE id=?", (device,)).fetchone()[0]
    # the phone saying no ends it too
    sid = client.post("/api/family_share/devices/pair_start", json={"id": device}).get_json()["session"]
    assert _claim(client, sid, priv).get_json()["ok"]
    client.post("/api/family_share/inbound/pair_result", json={"s": sid, "pub": fc.public_key(priv), "ok": False})
    assert client.get(f"/api/family_share/devices/pair_status?s={sid}").get_json()["state"] == "rejected"


def test_claims_are_checked(client, device):
    sid = client.post("/api/family_share/devices/pair_start", json={"id": device}).get_json()["session"]
    bad = client.post("/api/family_share/inbound/pair_claim", json={"s": sid, "pub": "nope", "key": "k"})
    assert bad.status_code == 400
    assert _claim(client, "a" * 26, fc.generate_private_key()).status_code == 410


def test_the_apps_word_list_is_the_same():
    """The app (android .../reach.kt Sas.WORDS) must list the same words and pictures in
    the same order, or the two screens show different words for the same keys."""
    import os
    import re
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    kt = os.path.join(root, "android", "app", "src", "main", "java", "app", "cim", "family", "reach.kt")
    if not os.path.isfile(kt):
        pytest.skip("no android/ tree")
    src = open(kt, encoding="utf-8").read().split("val WORDS", 1)[1].split(")\n", 1)[0]
    pairs = re.findall(r'"([a-z]+)" to "([^"]+)"', src)
    assert [w for w, _ in pairs] == pairing.WORDS
    assert [p for _, p in pairs] == pairing.PICTURES
