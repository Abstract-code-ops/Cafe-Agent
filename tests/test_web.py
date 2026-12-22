import base64
import json

import pytest
from fastapi.testclient import TestClient

from cafe_agent import web
from cafe_agent.events import Event, write_jsonl


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CALL_LOG_DIR", str(tmp_path))
    monkeypatch.delenv("SHOW_SAVED_CALLS", raising=False)
    monkeypatch.delenv("ALLOW_DELETE", raising=False)
    return TestClient(web.app)


def save_call(folder, name="20261222T101500_85cc8612fd9b_S01-noise-loud", audio=True):
    log = folder / f"{name}.jsonl"
    write_jsonl([
        Event(0, 300, "call.start", {"call_id": "85cc8612fd9b", "label": "S01 noise=loud"}),
        Event(1, 2000, "stt.final", {"text": "a large americano"}),
        Event(2, 3000, "cart.snapshot", {"version": 1, "phase": "ordering", "total_cents": 425,
                                         "lines": [{"line_id": "L1", "name": "Americano"}]}),
        Event(3, 3100, "metric.update", {"scorecard": {"overall": "pass", "score": 100.0, "metrics": []}}),
        Event(4, 9000, "call.end", {"reason": "order_complete"}),
        Event(5, 9100, "audio.saved", {"file": f"{name}.ogg", "offset_ms": 250}),
    ], log)
    if audio:
        log.with_suffix(".ogg").write_bytes(b"OggS")
    return log


def test_lists_saved_calls_newest_first(client, tmp_path):
    save_call(tmp_path)
    save_call(tmp_path, "20261222T090000_aaaaaa111111", audio=False)
    (tmp_path / "notes.jsonl").write_text("")  # not a call log
    calls = client.get("/api/calls").json()
    assert [c["id"] for c in calls] == ["85cc8612fd9b", "aaaaaa111111"]
    c = calls[0]
    assert c["label"] == "S01 noise=loud" and c["started"] == "2026-12-22T10:15:00"
    assert (c["seconds"], c["end_reason"], c["overall"], c["items"], c["total_cents"], c["has_audio"]) == \
        (9, "order_complete", "pass", 1, 425, True)
    assert calls[1]["has_audio"] is False
    assert c["first_words"] == "a large americano"


def test_one_call_with_events_and_audio(client, tmp_path):
    save_call(tmp_path)
    d = client.get("/api/calls/85cc86").json()  # a prefix of the id is enough
    assert len(d["events"]) == 6 and d["audio_offset_ms"] == 250
    assert d["audio_url"] == "/api/calls/85cc86/audio"
    r = client.get(d["audio_url"])
    assert r.status_code == 200 and r.content == b"OggS" and r.headers["content-type"] == "audio/ogg"


def test_bad_or_unknown_ids(client, tmp_path):
    save_call(tmp_path)
    assert client.get("/api/calls/..%2F..%2Fetc").status_code in (400, 404)
    assert "root:" not in client.get("/api/calls/../../etc/passwd").text  # resolves to /etc/passwd: never served
    assert client.get("/api/nope").status_code == 404
    assert client.get("/api/calls/ZZZ").status_code == 400
    assert client.get("/api/calls/abcdef").status_code == 404


def test_saved_calls_can_be_hidden(client, tmp_path, monkeypatch):
    save_call(tmp_path)
    monkeypatch.setenv("SHOW_SAVED_CALLS", "0")
    assert client.get("/api/calls").json() == []
    assert client.get("/api/calls/85cc86").status_code == 404


def _claims(token):
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def test_token_for_a_fresh_room(client, monkeypatch):
    monkeypatch.setenv("LIVEKIT_URL", "wss://demo.livekit.cloud")
    monkeypatch.setenv("LIVEKIT_API_KEY", "key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "s" * 32)
    monkeypatch.setenv("CALL_MAX_SECONDS", "90")
    monkeypatch.delenv("AGENT_NAME", raising=False)
    a, b = client.post("/api/token").json(), client.post("/api/token").json()
    assert a["room"] != b["room"] and a["room"].startswith("cafe-")
    assert a["url"] == "wss://demo.livekit.cloud" and a["max_seconds"] == 90
    grant = _claims(a["token"])["video"]
    assert grant["room"] == a["room"] and grant["roomJoin"] is True and grant["canPublish"] is True

    monkeypatch.setenv("AGENT_NAME", "cafe")
    claims = _claims(client.post("/api/token").json()["token"])
    assert claims["roomConfig"]["agents"][0]["agentName"] == "cafe"


def test_token_needs_livekit_keys(client, monkeypatch):
    for k in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"):
        monkeypatch.setenv(k, "")
    r = client.post("/api/token")
    assert r.status_code == 503 and "LIVEKIT_URL" in r.json()["detail"]


def test_menu(client):
    m = client.get("/api/menu").json()
    names = {i["name"]: i for i in m["items"]}
    assert names["Latte"]["sizes"][0] == {"name": "small", "price_cents": 425}
    assert names["Latte"]["milk"] and "iced" in names["Latte"]["temperatures"]
    assert names["Butter Croissant"]["category"] == "food" and names["Butter Croissant"]["price_cents"] == 350
    assert any(x["name"] == "oat milk" and x["price_cents"] == 60 for x in m["milks"])
    assert m["default_milk"] == "whole milk"


def test_delete_moves_a_call_and_its_files_and_restore_brings_them_back(client, tmp_path):
    log = save_call(tmp_path)
    other = save_call(tmp_path, name="20261222T090000_aaaa11112222")
    stem = log.name[: -len(".jsonl")]
    for ext in (".txt", ".stt.json", ".stt.log"):
        (tmp_path / f"{stem}{ext}").write_text("x")

    r = client.delete("/api/calls/85cc86")
    assert r.status_code == 200
    assert sorted(r.json()["moved"]) == sorted(f"{stem}{e}" for e in (".jsonl", ".ogg", ".txt", ".stt.json", ".stt.log"))
    assert not log.exists() and (tmp_path / "deleted" / log.name).exists()
    assert other.exists() and other.with_suffix(".ogg").exists()  # the other call is untouched
    assert [c["id"] for c in client.get("/api/calls").json()] == ["aaaa11112222"]
    assert client.get("/api/calls/85cc86").status_code == 404

    assert client.post("/api/calls/85cc86/restore").status_code == 200
    assert log.exists() and log.with_suffix(".ogg").exists() and (tmp_path / f"{stem}.stt.json").exists()
    assert client.post("/api/calls/85cc86/restore").status_code == 404


def test_delete_can_be_turned_off(client, tmp_path, monkeypatch):
    log = save_call(tmp_path)
    assert client.get("/api/config").json() == {"show_saved_calls": True, "can_delete": True}
    monkeypatch.setenv("ALLOW_DELETE", "0")
    assert client.get("/api/config").json()["can_delete"] is False
    assert client.delete("/api/calls/85cc86").status_code == 403
    assert log.exists()
    monkeypatch.setenv("ALLOW_DELETE", "1")
    monkeypatch.setenv("SHOW_SAVED_CALLS", "0")
    assert client.delete("/api/calls/85cc86").status_code == 403
    assert client.delete("/api/calls/zz..").status_code in (400, 403, 404)
