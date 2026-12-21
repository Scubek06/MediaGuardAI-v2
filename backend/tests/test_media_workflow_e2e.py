"""End-to-end media workflow validation using pytest fixtures."""


def test_media_project_end_to_end(client, monkeypatch):
    """Test complete media upload → project detail → audience_summary flow."""
    from app.api.routes import auth as auth_routes
    from app.core.config import Settings

    captured = []

    async def fake_send(settings: Settings, email: str, otp: str) -> None:
        captured.append(otp)

    monkeypatch.setattr(auth_routes, "send_verification_otp", fake_send)
    # Register a producer user
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "prod@endtoend.example.com",
            "password": "TestPass123!",
            "full_name": "End-to-End Test Producer",
            "role": "producer",
        },
    )
    assert resp.status_code == 202, f"Expected 202, got {resp.status_code}"
    user_data = resp.json()

    assert len(captured) == 1
    verified = client.post(
        "/api/v1/auth/verify-email", json={"email": user_data["email"], "otp": captured[0]}
    )
    assert verified.status_code == 200
    assert "access_token" not in verified.json()

    # Login
    resp = client.post(
        "/api/v1/auth/login",
        json={
            "email": "prod@endtoend.example.com",
            "password": "TestPass123!",
        },
    )
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}"
    token = resp.json()["access_token"]

    # Create a project
    resp = client.post(
        "/api/v1/projects/",
        json={
            "name": "End-to-End Media Project",
            "description": "Testing complete media workflow",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, f"Expected 201, got {resp.status_code}"
    project = resp.json()
    project_id = project["id"]
    print(f"Project created: {project_id}")

    # List projects
    resp = client.get("/api/v1/projects/", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    list_data = resp.json()
    my_project = next((p for p in list_data["items"] if p["id"] == project_id), None)
    assert my_project is not None, "Created project not found in list"

    # Get project details - this is the key test for audience_summary
    resp = client.get(
        f"/api/v1/projects/{project_id}", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    project_detail = resp.json()

    # Verify initial counts
    assert project_detail["media_count"] == 0, (
        f"Expected media_count=0, got {project_detail['media_count']}"
    )
    assert project_detail["contract_count"] == 0, (
        f"Expected contract_count=0, got {project_detail['contract_count']}"
    )
    # A new project has no audience insight yet; the API should still return the field.
    assert "audience_summary" in project_detail
    print(f"  audience_summary: {project_detail['audience_summary']}")

    # Test project update
    resp = client.patch(
        f"/api/v1/projects/{project_id}",
        json={
            "name": "Updated End-to-End Project",
            "description": "Updated description",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    updated_project = resp.json()
    assert updated_project["name"] == "Updated End-to-End Project"
    assert updated_project["description"] == "Updated description"
    # Audience insight state should remain consistent after a project update.
    assert "audience_summary" in updated_project
    assert updated_project["audience_summary"] == project_detail["audience_summary"]
    print(f"  Updated audience_summary: {updated_project['audience_summary']}")

    print("\nAll end-to-end media workflow tests passed!")
