import base64
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp()
PASSWORD = "correct horse battery"
os.environ.update(
    DATABASE_URL=f"sqlite:///{_tmp}/test.db", UPLOAD_DIR=f"{_tmp}/uploads", ADMIN_PASSWORD=PASSWORD, SECRET_KEY="test-key"
)
for name in ("GROQ_API_KEY", "SUPABASE_URL", "SUPABASE_KEY", "CODE_RUNNER_URL", "ADMIN_USERNAME"):
    os.environ.pop(name, None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

import grader  # noqa: E402
import main  # noqa: E402
import security  # noqa: E402

client = TestClient(main.app)
JPEG = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff" + b"0" * 50).decode()
PUBLIC = {
    ("POST", "/auth/login"), ("GET", "/media/{folder}/{name}"), ("GET", "/candidates/{candidate_id}"),
    ("POST", "/candidates/{candidate_id}/start"), ("POST", "/candidates/{candidate_id}/submit-answer"),
    ("POST", "/candidates/{candidate_id}/log-event"), ("POST", "/candidates/{candidate_id}/complete"),
    ("POST", "/candidates/{candidate_id}/upload-audio"),
}


@pytest.fixture(autouse=True)
def reset_login_limit():
    security._failures.clear()


@pytest.fixture
def admin():
    token = client.post("/auth/login", json={"username": "admin", "password": PASSWORD}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def candidate(admin):
    body = {"name": "Ada", "email": f"{os.urandom(4).hex()}@example.com", "domain": "Backend"}
    return client.post("/candidates/", json=body, headers=admin).json()


def start(candidate):
    return client.post(f"/candidates/{candidate['sec_id']}/start").json()


def question(exam, kind):
    return next(q for q in exam["questions"] if q["type"] == kind)


def test_every_other_route_needs_an_admin():
    checked = 0
    for path, methods in client.get("/openapi.json").json()["paths"].items():
        for method in map(str.upper, methods):
            if (method, path) in PUBLIC:
                continue
            url = path.format(candidate_id="1", answer_id="1", question_id="1", key="max_strikes")
            assert client.request(method, url, json={}).status_code == 401, (method, path)
            checked += 1
    assert checked >= 20


def test_login_rejects_bad_passwords_and_limits_attempts():
    for guess in ["password123", "", "é"] + ["x"] * 7:
        assert client.post("/auth/login", json={"username": "admin", "password": guess}).status_code == 401
    assert client.post("/auth/login", json={"username": "admin", "password": PASSWORD}).status_code == 429


@pytest.mark.parametrize("password", ["", "short"])
def test_admin_stays_locked_without_a_strong_password(monkeypatch, admin, password):
    monkeypatch.setenv("ADMIN_PASSWORD", password)
    assert client.post("/auth/login", json={"username": "admin", "password": password}).status_code == 503
    assert client.get("/candidates/", headers=admin).status_code == 401


def test_forged_and_expired_sessions_fail(monkeypatch, admin):
    token = admin["Authorization"].split()[1]
    payload, signature = token.split(".")
    forged = base64.urlsafe_b64encode(json.dumps({"sub": "admin", "exp": 9999999999}).encode()).decode().rstrip("=")
    for bad in (f"{forged}.{signature}", payload, "", "a.b", f"{payload}.{security._sign('media', payload)}"):
        assert client.get("/candidates/", headers={"Authorization": f"Bearer {bad}"}).status_code == 401
    now = security.time.time()
    monkeypatch.setattr(security.time, "time", lambda: now + security.SESSION_SECONDS + 1)
    assert client.get("/candidates/", headers=admin).status_code == 401


def test_candidate_sees_only_their_own_basics(candidate):
    assert client.get(f"/candidates/{candidate['id']}").status_code == 404
    data = client.get(f"/candidates/{candidate['sec_id']}").json()
    assert set(data) == {"id", "sec_id", "name", "status", "domain"}


def test_answers_do_not_reveal_the_result(candidate, admin):
    exam = start(candidate)
    q = question(exam, "mcq")
    assert "correct_answer" not in q and "test_cases" not in q
    url = f"/candidates/{candidate['sec_id']}/submit-answer"
    assert client.post(url, json={"question_id": q["id"], "mcq_answer": q["choices"][0]}).json() == {"status": "saved"}
    assert client.post(f"/candidates/{candidate['sec_id']}/complete").json() == {"status": "completed"}
    assert client.post(url, json={"question_id": q["id"], "mcq_answer": "x"}).status_code == 409


def test_submitted_code_never_runs_and_waits_for_review(candidate, admin, tmp_path):
    q = question(start(candidate), "coding")
    proof = tmp_path / "ran"
    code = f"open({str(proof)!r}, 'w').write('x')\ndef sum_evens(lst): return sum(x for x in lst if x % 2 == 0)"
    client.post(f"/candidates/{candidate['sec_id']}/submit-answer", json={"question_id": q["id"], "coding_submission": code})
    assert not proof.exists()
    client.post(f"/candidates/{candidate['sec_id']}/complete")
    report = client.get(f"/candidates/{candidate['id']}/report", headers=admin).json()
    answer = report["answers"][0]
    assert answer["is_correct"] is None and report["candidate"]["technical_score"] == 0
    url = f"/candidates/{candidate['id']}/answers/{answer['id']}/grade"
    assert client.post(url, json={"is_correct": True}, headers=admin).json()["technical_score"] > 0


def test_reload_keeps_events_answers_and_clock(candidate, admin):
    q = question(start(candidate), "mcq")
    base = f"/candidates/{candidate['sec_id']}"
    client.post(f"{base}/submit-answer", json={"question_id": q["id"], "mcq_answer": q["choices"][1]})
    client.post(f"{base}/log-event", json={"event_type": "tab_switch"})
    with main.SessionLocal() as db:
        db.get(main.Candidate, candidate["id"]).started_at = datetime.utcnow() - timedelta(seconds=100)
        db.commit()
    again = start(candidate)
    assert again["saved_answers"] == {str(q["id"]): q["choices"][1]}
    assert again["overall_time_limit"] <= 1100
    report = client.get(f"/candidates/{candidate['id']}/report", headers=admin).json()
    assert len(report["events"]) == 1 and report["candidate"]["trust_score"] == 85


def test_late_answers_and_blocked_candidates_are_refused(candidate, admin):
    q = question(start(candidate), "mcq")
    url, body = f"/candidates/{candidate['sec_id']}/submit-answer", {"question_id": q["id"], "mcq_answer": "x"}
    with main.SessionLocal() as db:
        db.get(main.Candidate, candidate["id"]).started_at = datetime.utcnow() - timedelta(hours=2)
        db.commit()
    assert client.post(url, json=body).status_code == 403
    client.post(f"/candidates/{candidate['id']}/toggle-block", headers=admin)
    assert client.post(f"/candidates/{candidate['sec_id']}/start").status_code == 403
    assert client.post(f"/candidates/{candidate['sec_id']}/log-event", json={"event_type": "x"}).status_code == 403


def test_media_needs_a_valid_signature(candidate, admin):
    start(candidate)
    base = f"/candidates/{candidate['sec_id']}"
    client.post(f"{base}/log-event", json={"event_type": "face_absent", "evidence_snapshot": JPEG})
    client.post(f"{base}/log-event", json={"event_type": "face_absent", "evidence_snapshot": "data:image/svg+xml,PHN2Zz4="})
    audio = b"\x1a\x45\xdf\xa3" + b"1" * 20
    client.post(f"{base}/complete")
    assert client.post(f"{base}/upload-audio", files={"file": ("a.webm", audio)}).status_code == 200
    assert client.post(f"{base}/upload-audio", files={"file": ("a.webm", b"<html>")}).status_code == 415

    events = client.get(f"/candidates/{candidate['id']}/report", headers=admin).json()["events"]
    links = [e["evidence_snapshot_path"] for e in events]
    assert links[1] is None
    image = client.get(links[0])
    assert image.status_code == 200 and image.headers["content-type"] == "image/jpeg"
    sound = client.get(f"/candidates/{candidate['id']}/audio", headers=admin).json()["audio_url"]
    assert client.get(sound).content == audio

    path, query = links[0].split("?")
    assert client.get(path).status_code == 422
    assert client.get(sound.split("?")[0] + "?" + query).status_code == 403
    assert client.get(links[0][:-3] + "abc").status_code == 403
    assert client.get(f"/static/uploads/candidate_{candidate['id']}.webm").status_code == 404
    client.delete(f"/candidates/{candidate['id']}", headers=admin)
    assert client.get(links[0]).status_code == 404 and client.get(sound).status_code == 404


def test_old_media_paths_still_resolve():
    key = main.media.key_from_stored
    assert key("/static/uploads/snapshots/event_a1.jpg") == "snapshots/event_a1.jpg"
    assert key("/static/uploads/candidate_3.webm") == "audio/candidate_3.webm"
    assert key("https://x.supabase.co/storage/v1/object/public/proctor-uploads/snapshots/event_a1.jpg") == "snapshots/event_a1.jpg"
    for bad in ("snapshots/../../main.py", "/etc/passwd", "https://evil.test/x.jpg", "", None):
        assert key(bad) is None


def test_clear_all_checks_the_password(candidate, admin):
    assert client.post("/settings/clear-all", json={"password": "wrong"}, headers=admin).status_code == 403
    assert client.get("/candidates/", headers=admin).json()
    assert client.post("/settings/clear-all", json={"password": PASSWORD}, headers=admin).status_code == 200
    assert client.get("/candidates/", headers=admin).json() == []


@pytest.mark.parametrize("body,expected", [("return s[::-1]", True), ("return s", False), ("print('noise'); return s[::-1]", True), ("raise ValueError", False)])
def test_isolated_runner_grading(monkeypatch, tmp_path, body, expected):
    """Runs our own harness in a subprocess, standing in for a Piston server."""
    import subprocess

    def fake_post(url, json, timeout):
        assert all("olleh" not in f["content"] for f in json["files"]), "expected results must not be sent"
        for f in json["files"]:
            (tmp_path / f["name"]).write_text(f["content"])
        out = subprocess.run([sys.executable, "main.py"], cwd=tmp_path, capture_output=True, text=True).stdout
        return grader.httpx.Response(200, json={"run": {"stdout": out}}, request=grader.httpx.Request("POST", url))

    monkeypatch.setenv("CODE_RUNNER_URL", "http://runner.test")
    monkeypatch.setattr(grader.httpx, "post", fake_post)
    cases = json.dumps([{"args": ["hello"], "expected": "olleh"}])
    assert grader.grade_code(f"def rev(s):\n    {body}", "def rev(s):\n    pass", cases) is expected
