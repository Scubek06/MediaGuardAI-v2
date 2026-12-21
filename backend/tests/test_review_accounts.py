from typing import Any

from app.api.routes import auth


def test_review_access_and_recovery(client: Any, monkeypatch: Any) -> None:
    sent = []

    async def mail(settings, email, code, **kwargs):
        sent.append(code)

    monkeypatch.setattr(auth, "send_verification_otp", mail)

    def account(email):
        data = dict(email=email, password="password123")
        assert client.post(
            "/api/auth/register", json={**data, "full_name": "Example User"}
        ).is_success
        assert client.post(
            "/api/auth/verify-email", json=dict(email=email, otp=sent[-1])
        ).is_success
        login = client.post("/api/auth/login", json=data).json()
        return {"Authorization": "Bearer " + login["access_token"]}

    email = "review@example.com"
    owner = account("owner@example.com")
    other = account(email)
    project = (
        "/api/projects/"
        + client.post("/api/projects", headers=owner, json={"name": "Sample"}).json()["id"]
    )
    share = project + "/shares"
    inbox = "/api/shared-summaries"
    assert client.get(inbox, headers=other).json() == []
    uid = client.post(share, headers=owner, json=dict(email=email)).json()["id"]
    item = client.get(inbox, headers=other).json()[0]
    assert item["name"] == "Sample" and "description" not in item
    assert client.get(project, headers=other).status_code == 403
    assert client.get(share, headers=other).status_code == 403
    note = inbox + "/" + item["id"]
    assert client.put(note, headers=other, json={"note": "Check music"}).is_success
    assert client.get(share, headers=owner).json()[0]["note"] == "Check music"
    assert client.delete(share + "/" + uid, headers=owner).is_success
    assert client.put(note, headers=other, json={"note": "x"}).status_code == 404
    assert client.get(inbox, headers=other).json() == []
    assert (
        client.patch("/api/auth/me", headers=other, json={"full_name": " Alex "}).json()[
            "full_name"
        ]
        == "Alex"
    )
    forgot = "/api/auth/forgot-password"
    assert (
        client.post(forgot, json=dict(email=email)).json()
        == client.post(forgot, json=dict(email="missing@example.com")).json()
    )
    client.post(forgot, json=dict(email=email))
    assert len(sent) == 3
    reset = "/api/auth/reset-password"
    data = dict(email=email, password="newPassword1", otp=sent[-1])
    assert not client.post(
        reset, json={**data, "otp": str((int(sent[-1]) + 1) % 1000000).zfill(6)}
    ).is_success
    assert client.post(reset, json=data).is_success
    assert not client.post(reset, json=data).is_success
    assert client.get("/api/auth/me", headers=other).status_code == 401
    assert client.post("/api/auth/login", json=data).is_success
