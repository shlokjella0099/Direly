
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.app.main import app


client = TestClient(app)


def test_create_project_success():
    created_at = datetime.now(timezone.utc)
    mock_db_client = MagicMock()
    mock_db = MagicMock()
    mock_projects = mock_db["projects"]
    mock_projects.find_one.return_value = None

    with (
        patch("backend.app.main.get_client", return_value=mock_db_client),
        patch("backend.app.main.get_db", return_value=mock_db),
        patch("backend.app.main.datetime") as mock_datetime,
    ):
        mock_datetime.now.return_value = created_at
        response = client.post(
            "/api/projects",
            json={
                "projectId": "demo-project",
                "name": "Demo Project",
                "description": "A test project",
            },
        )

    assert response.status_code == 201
    body = response.json()["project"]
    assert body["_id"] == "demo-project"
    assert body["name"] == "Demo Project"
    assert body["description"] == "A test project"
    assert body["createdAt"] == created_at.isoformat()
    mock_projects.insert_one.assert_called_once()


def test_create_project_duplicate_id_returns_conflict():
    mock_db_client = MagicMock()
    mock_db = MagicMock()
    mock_projects = mock_db["projects"]
    mock_projects.find_one.return_value = {"_id": "existing"}

    with (
        patch("backend.app.main.get_client", return_value=mock_db_client),
        patch("backend.app.main.get_db", return_value=mock_db),
    ):
        response = client.post(
            "/api/projects",
            json={"projectId": "existing", "name": "Existing Project"},
        )

    assert response.status_code == 409
    mock_projects.insert_one.assert_not_called()
    


def test_create_project_rejects_blank_name():
    mock_db_client = MagicMock()
    mock_db = MagicMock()

    with (
        patch("backend.app.main.get_client", return_value=mock_db_client),
        patch("backend.app.main.get_db", return_value=mock_db),
    ):
        response = client.post(
            "/api/projects",
            json={"projectId": "demo-project", "name": "   "},
        )

    assert response.status_code == 422
    mock_db["projects"].insert_one.assert_not_called()


def test_list_projects_returns_json_safe_documents():
    created_at = datetime.now(timezone.utc)
    mock_db_client = MagicMock()
    mock_db = MagicMock()
    mock_projects = mock_db["projects"]
    mock_projects.find.return_value.sort.return_value.limit.return_value = [
        {
            "_id": "demo-project",
            "name": "Demo Project",
            "description": "",
            "createdAt": created_at,
        }
    ]

    with (
        patch("backend.app.main.get_client", return_value=mock_db_client),
        patch("backend.app.main.get_db", return_value=mock_db),
    ):
        response = client.get("/api/projects?limit=10")

    assert response.status_code == 200
    assert response.json()["projects"][0]["_id"] == "demo-project"
    assert response.json()["projects"][0]["createdAt"] == created_at.isoformat()
    mock_projects.find.assert_called_once_with({})
    mock_projects.find.return_value.sort.assert_called_once_with("createdAt", -1)
    mock_projects.find.return_value.sort.return_value.limit.assert_called_once_with(10)

