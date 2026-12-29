import pytest
from sqlalchemy.exc import IntegrityError
from app import create_app, db
from app.utils import utc_now
from app.models import Race, Checkpoint, CheckpointLog, User, RaceTranslation, Team, Registration, RegistrationEmailLog, RegistrationPaymentAttempt, RaceCategory, RaceCategoryTranslation
from app.constants import SUPPORTED_LANGUAGES, DEFAULT_LANGUAGE
from datetime import timedelta

@pytest.fixture
def test_app():
    app = create_app("app.config.TestConfig")
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()

@pytest.fixture
def test_client(test_app):
    return test_app.test_client()

@pytest.fixture
def add_test_data(test_app):
    # insert test data
    with test_app.app_context():
        now = utc_now()
        some_time_earlier = now - timedelta(minutes=10)
        some_time_later = now + timedelta(minutes=10)
        race1 = Race(name="Jarní jízda", description="24 hodin objevování Česka", start_showing_checkpoints_at=some_time_earlier,
                     end_showing_checkpoints_at=some_time_later, start_logging_at=some_time_earlier, end_logging_at=some_time_later)

        check1 = Checkpoint(title="Praha", latitude=50.0755381, longitude=14.4378005, description="Hlavní město České republiky", numOfPoints = 1)
        check2 = Checkpoint(title="Brno", latitude=49.1950602, longitude=16.6068371, description="Město na jihu Moravy", numOfPoints = 1)
        check1.race_id = 1
        check2.race_id = 1

        # Add Czech translation for race1
        race1_cs = RaceTranslation(race_id=1, language="cs", name="Jarní jízda CZ", description="24 hodin objevování Česka CZ")

        db.session.add_all([race1, check1, check2, race1_cs])
        db.session.commit()


def _admin_token(test_client, email="admin@example.com", password="pass"):
    with test_client.application.app_context():
        admin = User.query.filter_by(email=email).first()
        if not admin:
            admin = User(name="admin", email=email, is_administrator=True)
            admin.set_password(password)
            db.session.add(admin)
        else:
            admin.is_administrator = True
            admin.set_password(password)
        db.session.commit()

    response = test_client.post("/auth/login/", json={"email": email, "password": password})
    assert response.status_code == 200
    return response.json["access_token"]

def test_get_all_races(test_client, add_test_data):
    """Test endpoint GET /api/race """
    response = test_client.get("/api/race/")
    assert response.status_code == 200
    assert response.json[0]["id"] == 1
    assert response.json[0]["name"] == "Jarní jízda"
    assert response.json[0]["description"] == "24 hodin objevování Česka"
    assert response.json[0]["supported_languages"] == SUPPORTED_LANGUAGES
    assert response.json[0]["default_language"] == DEFAULT_LANGUAGE
    assert response.json[0]["finish_description"] is None
    assert response.json[0]["finish_latitude"] is None
    assert response.json[0]["bivak_1_name"] is None
    # testing more races is done below as part of test_create_race

    # Test with Czech language translation
    response = test_client.get("/api/race/?lang=cs")
    assert response.status_code == 200
    assert response.json[0]["id"] == 1
    assert response.json[0]["name"] == "Jarní jízda CZ"
    assert response.json[0]["description"] == "24 hodin objevování Česka CZ"


def test_get_all_races_empty_list(test_client):
    """Empty race lists should return an empty array without errors."""
    response = test_client.get("/api/race/")
    assert response.status_code == 200
    assert response.json == []


def test_get_single_race(test_client, add_test_data):
    """Test endpoint GET /api/race/race_id """
    response = test_client.get("/api/race/1/") # race exist
    assert response.status_code == 200
    assert response.json["id"] == 1
    assert response.json["name"] == "Jarní jízda"
    assert response.json["description"] == "24 hodin objevování Česka"
    assert response.json["supported_languages"] == SUPPORTED_LANGUAGES
    assert response.json["default_language"] == DEFAULT_LANGUAGE
    assert response.json["finish_description"] is None
    assert response.json["finish_latitude"] is None
    assert response.json["bivak_2_longitude"] is None

    # Test with Czech language translation
    response = test_client.get("/api/race/1/?lang=cs")
    assert response.status_code == 200
    assert response.json["name"] == "Jarní jízda CZ"
    assert response.json["description"] == "24 hodin objevování Česka CZ"

    response = test_client.get("/api/race/2/") # non existing race
    assert response.status_code == 404


def test_get_race_time_constraints_are_exposed(test_client, add_test_data):
    """Race time windows should be returned in the public API payload."""
    response = test_client.get("/api/race/1/")
    assert response.status_code == 200
    assert 'start_showing_checkpoints_at' in response.json
    assert 'end_showing_checkpoints_at' in response.json
    assert 'start_logging_at' in response.json
    assert 'end_logging_at' in response.json
    assert response.json["start_showing_checkpoints_at"].endswith('GMT')
    assert response.json["end_showing_checkpoints_at"].endswith('GMT')
    assert response.json["start_logging_at"].endswith('GMT')
    assert response.json["end_logging_at"].endswith('GMT')


def test_create_race(test_client, add_test_data):
    """Test endpoint POST /api/race """
    access_token = _admin_token(test_client, email="test@example.com", password="test")

    now = utc_now()
    some_time_later = now + timedelta(minutes=10)
    # create the race
    response = test_client.post("/api/race/", json={
        "name": "Hill Bill Rally",
        "description": "Roadtrip po Balkáně.",
        "finish_description": "Finish arch by the lake",
        "finish_latitude": 48.1234,
        "finish_longitude": 17.5678,
        "bivak_1_name": "Forest Camp",
        "bivak_1_latitude": 48.2234,
        "bivak_1_longitude": 17.6678,
        "bivak_2_name": "River Camp",
        "bivak_2_latitude": 48.3234,
        "bivak_2_longitude": 17.7678,
        "start_showing_checkpoints_at": now.isoformat(),
        "end_showing_checkpoints_at": some_time_later.isoformat(),
        "start_logging_at": now.isoformat(),
        "end_logging_at": some_time_later.isoformat()}, headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 201
    data = response.get_json()
    assert response.json["id"] == 2
    assert response.json["name"] == "Hill Bill Rally"
    assert response.json["description"] == "Roadtrip po Balkáně."
    assert response.json["finish_description"] == "Finish arch by the lake"
    assert response.json["finish_latitude"] == pytest.approx(48.1234)
    assert response.json["finish_longitude"] == pytest.approx(17.5678)
    assert response.json["bivak_1_name"] == "Forest Camp"
    assert response.json["bivak_2_name"] == "River Camp"
    assert response.json["supported_languages"] == SUPPORTED_LANGUAGES
    assert response.json["default_language"] == DEFAULT_LANGUAGE

    response = test_client.get("/api/race/") # get all races to see added race
    assert response.status_code == 200
    assert response.json[0]["id"] == 1
    assert response.json[1]["id"] == 2
    assert response.json[0]["name"] == "Jarní jízda"
    assert response.json[1]["name"] == "Hill Bill Rally"
    assert response.json[0]["description"] == "24 hodin objevování Česka"
    assert response.json[1]["description"] == "Roadtrip po Balkáně."


    response = test_client.delete("/api/race/1/", headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 400  # Cannot delete race with checkpoints

    response = test_client.get("/api/race/") # get all races to see both races still exist
    assert response.status_code == 200
    assert len(response.json) == 2


def test_create_race_requires_admin(test_client):
    """Test that creating a race requires admin privileges."""
    # register non-admin user
    test_client.post("/auth/register/", json={"name": "user", "email": "user@example.com", "password": "pass"})
    response = test_client.post("/auth/login/", json={"email": "user@example.com", "password": "pass"})
    access_token = response.json["access_token"]

    now = utc_now()
    later = now + timedelta(hours=1)

    # try to create race as non-admin
    response = test_client.post("/api/race/", json={
        "name": "Test Race",
        "description": "Should fail",
        "start_showing_checkpoints_at": now.isoformat(),
        "end_showing_checkpoints_at": later.isoformat(),
        "start_logging_at": now.isoformat(),
        "end_logging_at": later.isoformat()
    }, headers={"Authorization": f"Bearer {access_token}"})

    assert response.status_code == 403


def test_update_race(test_client, add_test_data):
    """Test endpoint PUT /api/race/<race_id>"""
    access_token = _admin_token(test_client)

    # update race name only
    response = test_client.put("/api/race/1/", json={"name": "Updated Name"},
                              headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 200
    assert response.json["name"] == "Updated Name"
    assert response.json["description"] == "24 hodin objevování Česka"  # unchanged

    # update description only
    response = test_client.put("/api/race/1/", json={"description": "New description"},
                              headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 200
    assert response.json["name"] == "Updated Name"  # still updated
    assert response.json["description"] == "New description"

    # update multiple fields
    now = utc_now()
    new_time = now + timedelta(days=1)
    response = test_client.put("/api/race/1/", json={
        "name": "Final Name",
        "description": "Final Description",
        "start_logging_at": new_time.isoformat()
    }, headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 200
    assert response.json["name"] == "Final Name"
    assert response.json["description"] == "Final Description"

    response = test_client.put("/api/race/1/", json={
        "supported_languages": ["en", "cs"],
        "default_language": "cs"
    }, headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 200
    assert response.json["supported_languages"] == ["en", "cs"]
    assert response.json["default_language"] == "cs"

    response = test_client.put("/api/race/1/", json={
        "finish_description": "Finish at the town square",
        "finish_latitude": 49.1234,
        "finish_longitude": 16.9876,
        "bivak_1_name": "Night Camp",
        "bivak_1_latitude": 49.2234,
        "bivak_1_longitude": 17.0876,
    }, headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 200
    assert response.json["finish_description"] == "Finish at the town square"
    assert response.json["finish_latitude"] == pytest.approx(49.1234)
    assert response.json["finish_longitude"] == pytest.approx(16.9876)
    assert response.json["bivak_1_name"] == "Night Camp"
    assert response.json["bivak_1_latitude"] == pytest.approx(49.2234)
    assert response.json["bivak_1_longitude"] == pytest.approx(17.0876)


def test_create_race_rejects_incomplete_marker_coordinates(test_client, add_test_data):
    access_token = _admin_token(test_client, email="marker@example.com", password="test")

    now = utc_now()
    later = now + timedelta(minutes=10)
    response = test_client.post("/api/race/", json={
        "name": "Broken Marker Race",
        "description": "Should fail",
        "finish_latitude": 48.1234,
        "start_showing_checkpoints_at": now.isoformat(),
        "end_showing_checkpoints_at": later.isoformat(),
        "start_logging_at": now.isoformat(),
        "end_logging_at": later.isoformat()
    }, headers={"Authorization": f"Bearer {access_token}"})

    assert response.status_code == 400
    assert "finish_latitude" in response.json["errors"]


def test_update_race_rejects_single_coordinate_update(test_client, add_test_data):
    access_token = _admin_token(test_client, email="partial-marker@example.com", password="test")

    response = test_client.put("/api/race/1/", json={
        "finish_latitude": 50.0,
        "finish_longitude": 14.0,
    }, headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 200

    response = test_client.put("/api/race/1/", json={
        "finish_latitude": 50.5,
    }, headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 400
    assert "finish_latitude" in response.json["errors"]


def test_update_race_not_found(test_client):
    """Test updating non-existent race returns 404."""
    access_token = _admin_token(test_client)

    response = test_client.put("/api/race/999/", json={"name": "Test"},
                              headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 404


def test_update_race_requires_admin(test_client, add_test_data):
    """Test that updating a race requires admin privileges."""
    # non-admin user
    test_client.post("/auth/register/", json={"name": "user", "email": "user@example.com", "password": "pass"})
    response = test_client.post("/auth/login/", json={"email": "user@example.com", "password": "pass"})
    access_token = response.json["access_token"]

    response = test_client.put("/api/race/1/", json={"name": "Hacked"},
                              headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 403


def test_delete_race_success(test_client):
    """Test deleting a race without any dependencies."""
    access_token = _admin_token(test_client)

    now = utc_now()
    later = now + timedelta(hours=1)

    response = test_client.post("/api/race/", json={
        "name": "Deletable Race",
        "description": "Will be deleted",
        "start_showing_checkpoints_at": now.isoformat(),
        "end_showing_checkpoints_at": later.isoformat(),
        "start_logging_at": now.isoformat(),
        "end_logging_at": later.isoformat()
    }, headers={"Authorization": f"Bearer {access_token}"})
    race_id = response.json["id"]

    # delete it
    response = test_client.delete(f"/api/race/{race_id}/", headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 200

    # verify it's gone
    response = test_client.get(f"/api/race/{race_id}/")
    assert response.status_code == 404


def test_delete_race_with_checkpoints(test_client, add_test_data):
    """Test that race with checkpoints cannot be deleted."""
    access_token = _admin_token(test_client)

    # race 1 has checkpoints from fixture
    response = test_client.delete("/api/race/1/", headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 400
    assert "checkpoints" in response.json["message"]


def test_delete_race_not_found(test_client):
    """Test deleting non-existent race returns 404."""
    access_token = _admin_token(test_client)

    response = test_client.delete("/api/race/999/", headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 404


def test_delete_race_requires_admin(test_client, add_test_data):
    """Test that deleting a race requires admin privileges."""
    test_client.post("/auth/register/", json={"name": "user", "email": "user@example.com", "password": "pass"})
    response = test_client.post("/auth/login/", json={"email": "user@example.com", "password": "pass"})
    access_token = response.json["access_token"]

    response = test_client.delete("/api/race/1/", headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 403


def test_get_races_empty(test_client):
    """Test getting races when database is empty."""
    response = test_client.get("/api/race/")
    assert response.status_code == 200
    assert response.json == []


def test_delete_race_with_tasks(test_client, test_app):
    """Test that race with tasks cannot be deleted."""
    from app.models import Task

    with test_app.app_context():
        access_token = _admin_token(test_client)

        # create a race
        now = utc_now()
        later = now + timedelta(hours=1)
        response = test_client.post("/api/race/", json={
            "name": "Race with Tasks",
            "description": "Has tasks",
            "start_showing_checkpoints_at": now.isoformat(),
            "end_showing_checkpoints_at": later.isoformat(),
            "start_logging_at": now.isoformat(),
            "end_logging_at": later.isoformat()
        }, headers={"Authorization": f"Bearer {access_token}"})
        race_id = response.json["id"]

        # add a task to the race
        task = Task(title="Test Task", description="Task desc", numOfPoints=10, race_id=race_id)
        db.session.add(task)
        db.session.commit()

        # try to delete race with tasks
        response = test_client.delete(f"/api/race/{race_id}/", headers={"Authorization": f"Bearer {access_token}"})
        assert response.status_code == 400
        assert "tasks" in response.json["message"]


def test_delete_race_with_registrations(test_client, test_app):
    """Test that race with registrations cannot be deleted."""
    from app.models import Team, RaceCategory, Registration

    with test_app.app_context():
        access_token = _admin_token(test_client)

        # create a race
        now = utc_now()
        later = now + timedelta(hours=1)
        response = test_client.post("/api/race/", json={
            "name": "Race with Registrations",
            "description": "Has registrations",
            "start_showing_checkpoints_at": now.isoformat(),
            "end_showing_checkpoints_at": later.isoformat(),
            "start_logging_at": now.isoformat(),
            "end_logging_at": later.isoformat()
        }, headers={"Authorization": f"Bearer {access_token}"})
        race_id = response.json["id"]

        # add team, category and registration
        team = Team(name="Test Team")
        category = RaceCategory(name="Test Category")
        db.session.add(team)
        db.session.add(category)
        db.session.commit()

        registration = Registration(race_id=race_id, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.commit()

        # try to delete race with registrations
        response = test_client.delete(f"/api/race/{race_id}/", headers={"Authorization": f"Bearer {access_token}"})
        assert response.status_code == 400
        assert "registrations" in response.json["message"]


def test_delete_race_with_checkpoint_logs(test_client, test_app):
    """Test that race with checkpoint logs cannot be deleted."""
    from app.models import Team, User, Checkpoint

    with test_app.app_context():
        access_token = _admin_token(test_client)

        # create a race
        now = utc_now()
        later = now + timedelta(hours=1)
        response = test_client.post("/api/race/", json={
            "name": "Race with Logs",
            "description": "Has logs",
            "start_showing_checkpoints_at": now.isoformat(),
            "end_showing_checkpoints_at": later.isoformat(),
            "start_logging_at": now.isoformat(),
            "end_logging_at": later.isoformat()
        }, headers={"Authorization": f"Bearer {access_token}"})
        race_id = response.json["id"]

        # add checkpoint and log
        checkpoint = Checkpoint(title="CP1", latitude=50.0, longitude=14.0, numOfPoints=1, race_id=race_id)
        team = Team(name="Team")
        user = User.query.filter_by(email="admin@example.com").first()
        db.session.add(checkpoint)
        db.session.add(team)
        db.session.commit()

        log = CheckpointLog(checkpoint_id=checkpoint.id, team_id=team.id, race_id=race_id)
        db.session.add(log)
        db.session.commit()

        # first remove the checkpoint relationship
        db.session.delete(checkpoint)
        db.session.commit()

        # try to delete race with logs
        response = test_client.delete(f"/api/race/{race_id}/", headers={"Authorization": f"Bearer {access_token}"})
        assert response.status_code == 400
        assert "visits" in response.json["message"]


def test_delete_race_with_task_logs(test_client, test_app):
    """Test that race with task logs cannot be deleted."""
    from app.models import Team, User, Task, TaskLog

    with test_app.app_context():
        access_token = _admin_token(test_client)

        # create a race
        now = utc_now()
        later = now + timedelta(hours=1)
        response = test_client.post("/api/race/", json={
            "name": "Race with Task Logs",
            "description": "Has task logs",
            "start_showing_checkpoints_at": now.isoformat(),
            "end_showing_checkpoints_at": later.isoformat(),
            "start_logging_at": now.isoformat(),
            "end_logging_at": later.isoformat()
        }, headers={"Authorization": f"Bearer {access_token}"})
        race_id = response.json["id"]

        # add task and log
        task = Task(title="Task", description="Desc", numOfPoints=10, race_id=race_id)
        team = Team(name="Team")
        user = User.query.filter_by(email="admin@example.com").first()
        db.session.add(task)
        db.session.add(team)
        db.session.commit()

        task_log = TaskLog(task_id=task.id, team_id=team.id, race_id=race_id)
        db.session.add(task_log)
        db.session.commit()

        # first remove the task relationship
        db.session.delete(task)
        db.session.commit()

        # try to delete race with task logs
        response = test_client.delete(f"/api/race/{race_id}/", headers={"Authorization": f"Bearer {access_token}"})
        assert response.status_code == 400
        assert "task completions" in response.json["message"]


def test_race_translation_crud(test_client, add_test_data, admin_auth_headers):
    """Test creating, updating, and deleting a race translation."""
    # Use 'de' (German) which is supported globally but not already in fixture
    create_resp = test_client.post(
        "/api/race/1/translations/",
        json={
            "language": "de",
            "name": "Frühjahrsfahrt",
            "description": "24 Stunden Erkundung",
            "race_greeting": "Willkommen {user_name}!",
        },
        headers=admin_auth_headers,
    )
    assert create_resp.status_code == 201
    assert create_resp.json["language"] == "de"
    assert create_resp.json["name"] == "Frühjahrsfahrt"
    assert create_resp.json["race_greeting"] == "Willkommen {user_name}!"

    # Get translated race
    get_translated = test_client.get("/api/race/1/?lang=de", headers=admin_auth_headers)
    assert get_translated.status_code == 200
    assert get_translated.json["name"] == "Frühjahrsfahrt"
    assert get_translated.json["description"] == "24 Stunden Erkundung"
    assert get_translated.json["race_greeting"] == "Willkommen {user_name}!"

    # Update translation
    update_resp = test_client.put(
        "/api/race/1/translations/de/",
        json={
            "name": "Aktualisierte Fahrt",
            "description": "Aktualisierte Beschreibung",
            "race_greeting": "Hallo {user_name}, willkommen!",
        },
        headers=admin_auth_headers,
    )
    assert update_resp.status_code == 200
    assert update_resp.json["name"] == "Aktualisierte Fahrt"
    assert update_resp.json["race_greeting"] == "Hallo {user_name}, willkommen!"

    # Get updated translation
    get_updated = test_client.get("/api/race/1/?lang=de", headers=admin_auth_headers)
    assert get_updated.status_code == 200
    assert get_updated.json["name"] == "Aktualisierte Fahrt"
    assert get_updated.json["description"] == "Aktualisierte Beschreibung"
    assert get_updated.json["race_greeting"] == "Hallo {user_name}, willkommen!"

    # Delete translation
    delete_resp = test_client.delete("/api/race/1/translations/de/", headers=admin_auth_headers)
    assert delete_resp.status_code == 200

    # List translations (should not have 'de' anymore)
    list_resp = test_client.get("/api/race/1/translations/", headers=admin_auth_headers)
    assert list_resp.status_code == 200
    assert all(item["language"] != "de" for item in list_resp.json)


def test_race_contact_fields(test_client, add_test_data, admin_auth_headers):
    """Contact email and note are saved on the race; the note can be translated."""
    update_resp = test_client.put(
        "/api/race/1/",
        json={"contact_email": "crew@example.com", "contact_note": "Ask in the team chat."},
        headers=admin_auth_headers,
    )
    assert update_resp.status_code == 200
    race = test_client.get("/api/race/1/", headers=admin_auth_headers).json
    assert race["contact_email"] == "crew@example.com"
    assert race["contact_note"] == "Ask in the team chat."

    invalid = test_client.put("/api/race/1/", json={"contact_email": "not-an-email"}, headers=admin_auth_headers)
    assert invalid.status_code == 400

    translation = test_client.post(
        "/api/race/1/translations/",
        json={"language": "de", "name": "Fahrt", "contact_note": "Fragen Sie im Team-Chat."},
        headers=admin_auth_headers,
    )
    assert translation.status_code == 201
    assert translation.json["contact_note"] == "Fragen Sie im Team-Chat."

    # An empty translated note means "use the race's own note".
    cleared = test_client.put(
        "/api/race/1/translations/de/", json={"contact_note": ""}, headers=admin_auth_headers,
    )
    assert cleared.json["contact_note"] is None

    removed = test_client.put(
        "/api/race/1/", json={"contact_email": None, "contact_note": ""}, headers=admin_auth_headers,
    )
    assert removed.status_code == 200
    race = test_client.get("/api/race/1/", headers=admin_auth_headers).json
    assert race["contact_email"] is None and race["contact_note"] is None


def test_race_translation_place_names(test_client, add_test_data, admin_auth_headers):
    """A race translation can name the finish and bivaks; the translated race
    uses them, and an emptied name falls back to the race's own."""
    create_resp = test_client.post(
        "/api/race/1/translations/",
        json={"language": "de", "name": "Frühjahrsfahrt", "finish_description": "Ziel am See", "bivak_1_name": "Lager"},
        headers=admin_auth_headers,
    )
    assert create_resp.status_code == 201
    assert create_resp.json["finish_description"] == "Ziel am See"
    assert create_resp.json["bivak_1_name"] == "Lager"
    assert create_resp.json["bivak_2_name"] is None

    original = test_client.get("/api/race/1/", headers=admin_auth_headers).json
    translated = test_client.get("/api/race/1/?lang=de", headers=admin_auth_headers).json
    assert translated["finish_description"] == "Ziel am See"
    assert translated["bivak_1_name"] == "Lager"
    assert translated["bivak_2_name"] == original["bivak_2_name"]

    in_list = next(r for r in test_client.get("/api/race/?lang=de").json if r["id"] == 1)
    assert in_list["finish_description"] == "Ziel am See"

    update_resp = test_client.put(
        "/api/race/1/translations/de/", json={"finish_description": ""}, headers=admin_auth_headers,
    )
    assert update_resp.status_code == 200
    assert update_resp.json["finish_description"] is None
    assert update_resp.json["bivak_1_name"] == "Lager"
    assert test_client.get("/api/race/1/?lang=de", headers=admin_auth_headers).json["finish_description"] == original["finish_description"]

    listed = test_client.get("/api/race/1/translations/", headers=admin_auth_headers).json
    assert next(item for item in listed if item["language"] == "de")["bivak_1_name"] == "Lager"


def test_race_translation_unsupported_language(test_client, add_test_data, admin_auth_headers):
    """Test that unsupported language returns 400 error from schema validation."""
    # "xx" is not in SUPPORTED_LANGUAGES, so schema validation catches it
    create_resp = test_client.post(
        "/api/race/1/translations/",
        json={"language": "xx", "name": "Test", "description": "Test"},
        headers=admin_auth_headers,
    )
    assert create_resp.status_code == 400
    # Schema validation error message
    assert "Must be one of" in create_resp.json["errors"]["language"][0]


def test_race_translation_duplicate(test_client, add_test_data, admin_auth_headers):
    """Test that duplicate language translation returns 409 error."""
    # Create first translation using 'de'
    test_client.post(
        "/api/race/1/translations/",
        json={"language": "de", "name": "Test", "description": "Test"},
        headers=admin_auth_headers,
    )

    # Try to create duplicate with same language
    create_resp = test_client.post(
        "/api/race/1/translations/",
        json={"language": "de", "name": "Another", "description": "Another"},
        headers=admin_auth_headers,
    )
    assert create_resp.status_code == 409
    assert "already exists" in create_resp.json["message"]


def test_get_race_by_registration_slug_success(test_client, add_test_data, test_app):
    """Public race registration endpoint returns race settings when enabled."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "jarni-jizda-2026"
        race.registration_enabled = True
        race.min_team_size = 2
        race.max_team_size = 5
        race.allow_team_registration = True
        race.allow_individual_registration = False
        db.session.commit()

    response = test_client.get("/api/race/registration/jarni-jizda-2026/")
    assert response.status_code == 200
    assert response.json["id"] == 1
    assert response.json["name"] == "Jarní jízda"
    assert response.json["registration_slug"] == "jarni-jizda-2026"
    assert response.json["registration_enabled"] is True
    assert response.json["min_team_size"] == 2
    assert response.json["max_team_size"] == 5
    assert response.json["allow_team_registration"] is True
    assert response.json["allow_individual_registration"] is False
    assert isinstance(response.json["categories"], list)
    assert response.json["payment_test_mode"] is True

    test_app.config["STRIPE_MODE"] = "live"
    response = test_client.get("/api/race/registration/jarni-jizda-2026/")
    assert response.json["payment_test_mode"] is False


def test_get_race_by_registration_slug_translates_categories(test_client, add_test_data, test_app):
    """Public registration endpoint returns translated race/category fields for requested language."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "jarni-jizda-2026-categories"
        race.registration_enabled = True

        race_translation_de = RaceTranslation(
            race_id=race.id,
            language="de",
            name="Frühjahrsfahrt DE",
            description="24 Stunden Erkundung DE",
            race_greeting="Hallo {user_name}, willkommen im Rennen!",
        )
        db.session.add(race_translation_de)

        category = RaceCategory(name="Open", description="Default open category")
        category_de = RaceCategoryTranslation(
            language="de",
            name="Offen",
            description="Standard offene Kategorie",
        )
        category.translations.append(category_de)
        db.session.add(category)
        db.session.flush()
        race.categories.append(category)
        db.session.commit()

    response = test_client.get("/api/race/registration/jarni-jizda-2026-categories/?lang=de")

    assert response.status_code == 200
    assert response.json["name"] == "Frühjahrsfahrt DE"
    assert response.json["race_greeting"] == "Hallo {user_name}, willkommen im Rennen!"
    assert len(response.json["categories"]) == 1
    assert response.json["categories"][0]["name"] == "Offen"
    assert response.json["categories"][0]["description"] == "Standard offene Kategorie"


def test_get_race_by_registration_slug_disabled_returns_404(test_client, add_test_data, test_app):
    """Public race registration endpoint returns 404 when registration is disabled."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "disabled-race"
        race.registration_enabled = False
        db.session.commit()

    response = test_client.get("/api/race/registration/disabled-race/")
    assert response.status_code == 404
    assert "Registration is not enabled" in response.json["message"]


def test_get_race_by_registration_slug_not_found(test_client, add_test_data):
    """Public race registration endpoint returns 404 for unknown slug."""
    response = test_client.get("/api/race/registration/non-existent-slug/")
    assert response.status_code == 404


def test_create_checkout_by_registration_slug_success(test_client, add_test_data, test_app, monkeypatch):
    """Checkout session endpoint returns a checkout URL when stripe service succeeds."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "jarni-jizda-2026"
        race.registration_enabled = True
        race.allow_team_registration = True
        race.allow_individual_registration = False
        race.min_team_size = 1
        race.max_team_size = 5
        race.registration_currency = "usd"
        race.registration_team_amount_cents = 77700

        category = RaceCategory(name="Open")
        team = Team(name="Road Runners")
        db.session.add_all([category, team])
        db.session.flush()
        race.categories.append(category)
        registration = Registration(race_id=race.id, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.commit()
        team_id = team.id

    called = {}

    def fake_checkout(**kwargs):
        called.update(kwargs)
        return {
            "session_id": "cs_test_123",
            "checkout_url": "https://checkout.stripe.com/c/pay/cs_test_123",
        }

    monkeypatch.setattr("app.routes.race_api.registration.create_registration_checkout_session", fake_checkout)

    response = test_client.post(
        "/api/race/registration/jarni-jizda-2026/checkout/",
        json={
            "team_name": "Road Runners",
            "team_id": team_id,
            "mode": "team",
            "members_count": 2,
            "customer_name": "Road Captain",
            "customer_email": "captain@example.com",
            "success_url": "http://localhost:5173/register/jarni-jizda-2026?checkout=success",
            "cancel_url": "http://localhost:5173/register/jarni-jizda-2026?checkout=cancel",
        },
    )
    assert response.status_code == 201
    assert response.json["session_id"] == "cs_test_123"
    assert response.json["checkout_url"].startswith("https://checkout.stripe.com")
    assert called["currency"] == "usd"
    assert called["amount_cents"] == 77700
    assert called["customer_email"] == "captain@example.com"
    assert called["customer_name"] == "Road Captain"


def test_create_checkout_by_registration_slug_mode_not_allowed(test_client, add_test_data, test_app):
    """Checkout endpoint validates race registration mode configuration."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "team-only-race"
        race.registration_enabled = True
        race.allow_team_registration = True
        race.allow_individual_registration = False

        category = RaceCategory(name="Teams")
        team = Team(name="Solo Runner")
        db.session.add_all([category, team])
        db.session.flush()
        race.categories.append(category)
        registration = Registration(race_id=race.id, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.commit()
        team_id = team.id

    response = test_client.post(
        "/api/race/registration/team-only-race/checkout/",
        json={
            "team_name": "Solo Runner",
            "team_id": team_id,
            "mode": "individual",
            "members_count": 1,
        },
    )
    assert response.status_code == 400
    assert "Individual registration is not enabled" in response.json["message"]


def test_create_checkout_by_registration_slug_individual_role_pricing(test_client, add_test_data, test_app, monkeypatch):
    """Checkout uses selected individual role price when race allows individual registration."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "individual-role-race"
        race.registration_enabled = True
        race.allow_team_registration = False
        race.allow_individual_registration = True
        race.min_team_size = 1
        race.max_team_size = 1
        race.registration_driver_amount_cents = 42000
        race.registration_codriver_amount_cents = 17000

        category = RaceCategory(name="Open")
        team = Team(name="Role Team")
        db.session.add_all([category, team])
        db.session.flush()
        registration = Registration(race_id=race.id, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.commit()
        team_id = team.id

    called = {}

    def fake_checkout(**kwargs):
        called.update(kwargs)
        return {
            "session_id": "cs_test_role_123",
            "checkout_url": "https://checkout.stripe.com/c/pay/cs_test_role_123",
        }

    monkeypatch.setattr("app.routes.race_api.registration.create_registration_checkout_session", fake_checkout)

    response = test_client.post(
        "/api/race/registration/individual-role-race/checkout/",
        json={
            "team_name": "Role Team",
            "team_id": team_id,
            "mode": "individual",
            "members_count": 1,
            "individual_role": "codriver",
        },
    )

    assert response.status_code == 201
    assert called["amount_cents"] == 17000


def test_create_checkout_by_registration_slug_missing_stripe_config(test_client, add_test_data, test_app, monkeypatch):
    """Checkout endpoint returns 503 when stripe is not configured."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "stripe-missing"
        race.registration_enabled = True
        race.allow_team_registration = True
        race.allow_individual_registration = False

        category = RaceCategory(name="Teams")
        team = Team(name="Config Missing Team")
        db.session.add_all([category, team])
        db.session.flush()
        race.categories.append(category)
        registration = Registration(race_id=race.id, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.commit()
        team_id = team.id

    def fake_checkout(**kwargs):
        raise ValueError("Stripe is not configured")

    monkeypatch.setattr("app.routes.race_api.registration.create_registration_checkout_session", fake_checkout)

    response = test_client.post(
        "/api/race/registration/stripe-missing/checkout/",
        json={
            "team_name": "Config Missing Team",
            "team_id": team_id,
            "mode": "team",
            "members_count": 2,
        },
    )
    assert response.status_code == 503
    assert "Payment provider is not configured" in response.json["message"]


def test_create_checkout_by_registration_slug_invalid_members_count_returns_400(test_client, add_test_data, test_app):
    """Checkout endpoint rejects non-integer members_count with deterministic 400."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "invalid-members-count"
        race.registration_enabled = True
        race.allow_team_registration = True
        race.allow_individual_registration = False

        category = RaceCategory(name="Teams")
        team = Team(name="Bad Members Count Team")
        db.session.add_all([category, team])
        db.session.flush()
        race.categories.append(category)
        registration = Registration(race_id=race.id, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.commit()
        team_id = team.id

    response = test_client.post(
        "/api/race/registration/invalid-members-count/checkout/",
        json={
            "team_name": "Bad Members Count Team",
            "team_id": team_id,
            "mode": "team",
            "members_count": "abc",
        },
    )

    assert response.status_code == 400
    assert response.json == {"message": "members_count must be an integer."}


def test_stripe_registration_webhook_marks_payment_confirmed(test_client, add_test_data, test_app, monkeypatch):
    """Stripe webhook marks registration as paid and sets session id."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "webhook-race"
        race.registration_enabled = True
        race.race_greeting = "Ahoj {user_name},"
        race.contact_email = "crew@example.com"
        race.contact_note = "Ptej se ve skupině."
        race.supported_languages = ["cs", "en", "de"]
        race.translations.append(
            RaceTranslation(
                language="de",
                name="Frühjahrsfahrt DE",
                description="Beschreibung DE",
                race_greeting="Hallo {user_name},",
                contact_note="Fragen Sie in der Gruppe.",
            )
        )

        category = RaceCategory(name="Webhook")
        category.translations.append(
            RaceCategoryTranslation(
                language="de",
                name="Webhook DE",
                description="Kategorie DE",
            )
        )
        team = Team(name="Webhook Team")
        user = User(name="Webhook User", email="webhook@example.com")
        user.set_password("pass")
        user.preferred_language = "de"
        team.members.append(user)
        db.session.add_all([category, team, user])
        db.session.flush()
        race.categories.append(category)
        registration = Registration(race_id=race.id, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.commit()

        race_id = race.id
        team_id = team.id

    fake_event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_webhook_123",
                "amount_total": 12345,
                "currency": "czk",
                "metadata": {
                    "instance": test_app.config["INSTANCE_ID"],
                    "race_id": str(race_id),
                    "team_id": str(team_id),
                },
            }
        },
    }

    send_calls = {"count": 0}
    captured_kwargs = []

    def fake_send_email(**kwargs):
        send_calls["count"] += 1
        captured_kwargs.append(kwargs)
        return True

    monkeypatch.setattr("app.routes.race_api.registration.construct_stripe_event", lambda **kwargs: fake_event)
    monkeypatch.setattr("app.routes.race_api.registration.get_checkout_receipt_url", lambda **kwargs: "https://pay.stripe.com/receipts/test")
    monkeypatch.setattr("app.routes.race_api.registration.EmailService.send_registration_confirmation_email", fake_send_email)

    response = test_client.post(
        "/api/race/registration/stripe/webhook/",
        data=b"{}",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert response.status_code == 200
    with test_app.app_context():
        updated = Registration.query.filter_by(race_id=race_id, team_id=team_id).first()
        assert updated.payment_confirmed is True
        assert updated.stripe_session_id == "cs_webhook_123"
        team = Team.query.filter_by(id=team_id).first()
        assert send_calls["count"] == len(team.members)
        email_logs = RegistrationEmailLog.query.filter_by(
            registration_id=updated.id,
            template_type='registration_confirmation',
        ).all()
        assert len(email_logs) == len(team.members)
        assert all(log.status == 'sent' for log in email_logs)

    assert captured_kwargs
    first_call = captured_kwargs[0]
    assert first_call["payment_amount_cents"] == 12345
    assert first_call["payment_currency"] == "czk"
    assert first_call["payment_reference"] == "cs_webhook_123"
    assert first_call["payment_confirmed_at"] is not None
    assert first_call["payment_receipt_url"] == "https://pay.stripe.com/receipts/test"
    assert first_call["language"] == "de"
    assert first_call["race_name"] == "Frühjahrsfahrt DE"
    assert first_call["race_category"] == "Webhook DE"
    assert first_call["race_greeting"] == "Hallo {user_name},"
    assert first_call["contact_email"] == "crew@example.com"
    assert first_call["contact_note"] == "Fragen Sie in der Gruppe."


def test_stripe_registration_webhook_uses_race_default_language_when_user_preference_missing(
    test_client,
    add_test_data,
    test_app,
    monkeypatch,
):
    """Webhook member emails should use race.default_language if member preferred language is missing."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "webhook-race-default-language"
        race.registration_enabled = True
        race.default_language = "cs"
        race.supported_languages = ["cs", "en", "de"]

        category = RaceCategory(name="Webhook Language")
        team = Team(name="Webhook Language Team")
        user = User(name="Webhook Language User", email="webhook-language@example.com")
        user.set_password("pass")
        team.members.append(user)
        db.session.add_all([category, team, user])
        db.session.flush()
        race.categories.append(category)
        registration = Registration(race_id=race.id, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.commit()

        race_id = race.id
        team_id = team.id

    fake_event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_webhook_lang_123",
                "amount_total": 1111,
                "currency": "czk",
                "metadata": {
                    "instance": test_app.config["INSTANCE_ID"],
                    "race_id": str(race_id),
                    "team_id": str(team_id),
                },
            }
        },
    }

    captured_kwargs = []

    def fake_send_email(**kwargs):
        captured_kwargs.append(kwargs)
        return True

    monkeypatch.setattr("app.routes.race_api.registration.construct_stripe_event", lambda **kwargs: fake_event)
    monkeypatch.setattr("app.routes.race_api.registration.get_checkout_receipt_url", lambda **kwargs: "https://pay.stripe.com/receipts/test")
    monkeypatch.setattr("app.routes.race_api.registration.EmailService.send_registration_confirmation_email", fake_send_email)

    response = test_client.post(
        "/api/race/registration/stripe/webhook/",
        data=b"{}",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert response.status_code == 200
    assert captured_kwargs
    assert captured_kwargs[0]["language"] == "cs"


def test_stripe_registration_webhook_sends_admin_notification_when_configured(test_client, add_test_data, test_app, monkeypatch):
    """Webhook sends admin notification emails when admin recipients are configured."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "webhook-admin-notify"
        race.registration_enabled = True
        race.default_language = "cs"

        category = RaceCategory(name="Webhook Admin")
        team = Team(name="Webhook Admin Team")
        user = User(name="Webhook Admin User", email="webhook-admin-user@example.com")
        user.set_password("pass")
        team.members.append(user)
        db.session.add_all([category, team, user])
        db.session.flush()
        race.categories.append(category)
        registration = Registration(race_id=race.id, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.commit()

        race_id = race.id
        team_id = team.id

    fake_event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_webhook_admin_123",
                "amount_total": 5000,
                "currency": "czk",
                "metadata": {
                    "instance": test_app.config["INSTANCE_ID"],
                    "race_id": str(race_id),
                    "team_id": str(team_id),
                },
            }
        },
    }

    admin_calls = []

    def fake_send_member_email(**kwargs):
        return True

    def fake_send_admin_email(**kwargs):
        admin_calls.append(kwargs)
        return True

    monkeypatch.setattr("app.routes.race_api.registration.construct_stripe_event", lambda **kwargs: fake_event)
    monkeypatch.setattr("app.routes.race_api.registration.get_checkout_receipt_url", lambda **kwargs: "https://pay.stripe.com/receipts/test")
    monkeypatch.setattr("app.routes.race_api.registration.EmailService.send_registration_confirmation_email", fake_send_member_email)
    monkeypatch.setattr("app.routes.race_api.registration.EmailService.send_admin_registration_completed_email", fake_send_admin_email)

    with test_app.app_context():
        test_app.config["REGISTRATION_ADMIN_EMAILS"] = ["admin1@example.com", "admin2@example.com"]

    response = test_client.post(
        "/api/race/registration/stripe/webhook/",
        data=b"{}",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert response.status_code == 200
    assert len(admin_calls) == 2
    assert admin_calls[0]["admin_email"] == "admin1@example.com"
    assert admin_calls[1]["admin_email"] == "admin2@example.com"
    assert admin_calls[0]["race_id"] == race_id
    assert admin_calls[0]["team_id"] == team_id
    assert admin_calls[0]["language"] == "cs"
    assert admin_calls[0]["payment_type"] == "driver"
    assert admin_calls[0]["team_members"] == [
        {"name": "Webhook Admin User", "email": "webhook-admin-user@example.com"},
    ]

    with test_app.app_context():
        registration = Registration.query.filter_by(race_id=race_id, team_id=team_id).first()
        admin_logs = RegistrationEmailLog.query.filter_by(
            registration_id=registration.id,
            template_type='admin_registration_completed',
        ).all()
        assert len(admin_logs) == 2
        assert all(log.status == 'sent' for log in admin_logs)


def test_brevo_webhook_requires_configuration(test_client, add_test_data):
    test_client.application.config['BREVO_WEBHOOK_SECRET'] = ''
    response = test_client.post('/api/race/registration/brevo/webhook/', json={"event": "delivered"})
    assert response.status_code == 503
    assert response.json["message"] == "Webhook is not configured."


def test_brevo_webhook_updates_email_log_status(test_client, add_test_data, test_app):
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "brevo-race"
        race.registration_enabled = True

        category = RaceCategory(name="Brevo")
        team = Team(name="Brevo Team")
        user = User(name="Brevo User", email="brevo-user@example.com")
        user.set_password("pass")
        team.members.append(user)
        db.session.add_all([category, team, user])
        db.session.flush()
        race.categories.append(category)

        registration = Registration(race_id=race.id, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.flush()

        db.session.add(
            RegistrationEmailLog(
                registration_id=registration.id,
                user_id=user.id,
                email_address=user.email,
                template_type='registration_confirmation',
                provider='smtp',
                provider_message_id='brevo-message-1',
                status='sent',
                attempt_count=1,
                last_attempted_at=utc_now(),
            )
        )
        test_app.config['BREVO_WEBHOOK_SECRET'] = 'brevo-secret'
        test_app.config['BREVO_WEBHOOK_SECRET_HEADER'] = 'X-Brevo-Webhook-Secret'
        db.session.commit()
        registration_id = registration.id

    response = test_client.post(
        '/api/race/registration/brevo/webhook/',
        json={
            'event': 'delivered',
            'email': 'brevo-user@example.com',
            'message-id': 'brevo-message-1',
            'date': utc_now().isoformat(),
        },
        headers={'X-Brevo-Webhook-Secret': 'brevo-secret'},
    )
    assert response.status_code == 200
    assert response.json['updated'] == 1

    with test_app.app_context():
        log = RegistrationEmailLog.query.filter_by(registration_id=registration_id).first()
        assert log.status == 'delivered'
        assert log.provider == 'brevo'
        assert log.delivered_at is not None


def test_brevo_webhook_rejects_invalid_event_payload(test_client, add_test_data, test_app):
    with test_app.app_context():
        test_app.config['BREVO_WEBHOOK_SECRET'] = 'brevo-secret'
        test_app.config['BREVO_WEBHOOK_SECRET_HEADER'] = 'X-Brevo-Webhook-Secret'

    response = test_client.post(
        '/api/race/registration/brevo/webhook/',
        json={
            'event': 'delivered',
        },
        headers={'X-Brevo-Webhook-Secret': 'brevo-secret'},
    )
    assert response.status_code == 400
    assert response.json['message'] == 'Invalid payload.'
    assert 'errors' in response.json


def test_get_registration_payment_status_by_slug(test_client, add_test_data, test_app):
    """Public payment-status endpoint returns confirmation state for registration."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "status-race"
        race.registration_enabled = True

        category = RaceCategory(name="Status Category")
        team = Team(name="Status Team")
        db.session.add_all([category, team])
        db.session.flush()
        race.categories.append(category)

        registration = Registration(
            race_id=race.id,
            team_id=team.id,
            race_category_id=category.id,
            payment_confirmed=True,
            payment_confirmed_at=utc_now(),
        )
        db.session.add(registration)
        db.session.commit()
        team_id = team.id

    response = test_client.get(f"/api/race/registration/status-race/payment-status/?team_id={team_id}")

    assert response.status_code == 200
    assert response.json["team_id"] == team_id
    assert response.json["payment_confirmed"] is True
    assert response.json["payment_confirmed_at"] is not None


def test_get_registration_payment_status_by_slug_requires_team_id(test_client, add_test_data, test_app):
    """Payment-status endpoint rejects requests without team_id."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "status-race-missing-team"
        race.registration_enabled = True
        db.session.commit()

    response = test_client.get("/api/race/registration/status-race-missing-team/payment-status/")

    assert response.status_code == 400
    assert response.json["message"] == "team_id is required."


def test_stripe_registration_webhook_requires_configuration(test_client, add_test_data, monkeypatch):
    """Webhook endpoint returns 503 when stripe webhook is not configured."""
    monkeypatch.setattr(
        "app.routes.race_api.registration.construct_stripe_event",
        lambda **kwargs: (_ for _ in ()).throw(ValueError("Stripe webhook is not configured")),
    )

    response = test_client.post(
        "/api/race/registration/stripe/webhook/",
        data=b"{}",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert response.status_code == 503
    assert "Webhook is not configured" in response.json["message"]


def test_stripe_registration_webhook_rejects_invalid_signature(test_client, add_test_data, monkeypatch):
    """Webhook endpoint returns 400 when signature validation fails."""
    monkeypatch.setattr(
        "app.routes.race_api.registration.construct_stripe_event",
        lambda **kwargs: (_ for _ in ()).throw(TypeError("Signature verification failed")),
    )

    response = test_client.post(
        "/api/race/registration/stripe/webhook/",
        data=b"{}",
        headers={"Stripe-Signature": "invalid-signature"},
    )

    assert response.status_code == 400
    assert "Invalid webhook signature" in response.json["message"]


def test_stripe_registration_webhook_missing_metadata_is_ignored(test_client, add_test_data, monkeypatch):
    """Webhook should acknowledge checkout events without registration metadata as ignored."""
    monkeypatch.setattr(
        "app.routes.race_api.registration.construct_stripe_event",
        lambda **kwargs: {
            "type": "checkout.session.completed",
            "data": {"object": {"id": "cs_missing_meta", "metadata": {}}},
        },
    )

    response = test_client.post(
        "/api/race/registration/stripe/webhook/",
        data=b"{}",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert response.status_code == 200
    assert response.json["message"] == "Event ignored"


def test_stripe_registration_webhook_accepts_stripe_object_event(test_client, add_test_data, test_app, monkeypatch):
    """Webhook should accept Stripe SDK-like objects exposing only _data payload."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "webhook-stripe-object"
        race.registration_enabled = True

        category = RaceCategory(name="Webhook Stripe Object")
        team = Team(name="Stripe Object Team")
        user = User(name="Stripe Object User", email="stripe-object@example.com")
        user.set_password("pass")
        team.members.append(user)
        db.session.add_all([category, team, user])
        db.session.flush()
        race.categories.append(category)
        registration = Registration(race_id=race.id, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.commit()
        race_id = race.id
        team_id = team.id

    event_payload = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_stripe_object_1",
                "metadata": {
                    "instance": test_app.config["INSTANCE_ID"],
                    "race_id": str(race_id),
                    "team_id": str(team_id),
                },
            }
        },
    }

    class StripeLikeEvent:
        def __init__(self, data):
            self._data = data

    send_calls = {"count": 0}

    def fake_send_email(**kwargs):
        send_calls["count"] += 1
        return True

    monkeypatch.setattr(
        "app.routes.race_api.registration.construct_stripe_event",
        lambda **kwargs: StripeLikeEvent(event_payload),
    )
    monkeypatch.setattr("app.routes.race_api.registration.EmailService.send_registration_confirmation_email", fake_send_email)

    response = test_client.post(
        "/api/race/registration/stripe/webhook/",
        data=b"{}",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert response.status_code == 200
    assert send_calls["count"] == 1

    with test_app.app_context():
        updated = Registration.query.filter_by(race_id=race_id, team_id=team_id).first()
        assert updated.payment_confirmed is True
        assert updated.stripe_session_id == "cs_stripe_object_1"


def test_stripe_registration_webhook_duplicate_event_is_idempotent(test_client, add_test_data, test_app, monkeypatch):
    """Duplicate checkout.session.completed events should not resend emails."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "webhook-idempotent"
        race.registration_enabled = True

        category = RaceCategory(name="Webhook Idempotent")
        team = Team(name="Idempotent Team")
        user = User(name="Idempotent User", email="idempotent@example.com")
        user.set_password("pass")
        team.members.append(user)
        db.session.add_all([category, team, user])
        db.session.flush()
        race.categories.append(category)
        registration = Registration(race_id=race.id, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.commit()
        race_id = race.id
        team_id = team.id

    fake_event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_idempotent_1",
                "metadata": {
                    "instance": test_app.config["INSTANCE_ID"],
                    "race_id": str(race_id),
                    "team_id": str(team_id),
                },
            }
        },
    }

    send_calls = {"count": 0}

    def fake_send_email(**kwargs):
        send_calls["count"] += 1
        return True

    monkeypatch.setattr("app.routes.race_api.registration.construct_stripe_event", lambda **kwargs: fake_event)
    monkeypatch.setattr("app.routes.race_api.registration.EmailService.send_registration_confirmation_email", fake_send_email)

    first = test_client.post(
        "/api/race/registration/stripe/webhook/",
        data=b"{}",
        headers={"Stripe-Signature": "test-signature"},
    )
    second = test_client.post(
        "/api/race/registration/stripe/webhook/",
        data=b"{}",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json["message"] == "Payment already confirmed."

    with test_app.app_context():
        updated = Registration.query.filter_by(race_id=race_id, team_id=team_id).first()
        assert updated.payment_confirmed is True
        assert updated.stripe_session_id == "cs_idempotent_1"

    assert send_calls["count"] == 1


def test_stripe_registration_webhook_duplicate_with_different_session_is_idempotent(test_client, add_test_data, test_app, monkeypatch):
    """Already confirmed registrations ignore completed events with a different session id."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "webhook-idempotent-different"
        race.registration_enabled = True

        category = RaceCategory(name="Webhook Idempotent Different")
        team = Team(name="Idempotent Different Team")
        user = User(name="Idempotent Different User", email="idempotent-different@example.com")
        user.set_password("pass")
        team.members.append(user)
        db.session.add_all([category, team, user])
        db.session.flush()
        race.categories.append(category)
        registration = Registration(race_id=race.id, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.commit()
        race_id = race.id
        team_id = team.id

    first_event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_idempotent_diff_1",
                "metadata": {
                    "instance": test_app.config["INSTANCE_ID"],
                    "race_id": str(race_id),
                    "team_id": str(team_id),
                },
            }
        },
    }
    second_event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_idempotent_diff_2",
                "metadata": {
                    "instance": test_app.config["INSTANCE_ID"],
                    "race_id": str(race_id),
                    "team_id": str(team_id),
                },
            }
        },
    }

    events = [first_event, second_event]
    send_calls = {"count": 0}

    def fake_construct_event(**kwargs):
        return events.pop(0)

    def fake_send_email(**kwargs):
        send_calls["count"] += 1
        return True

    monkeypatch.setattr("app.routes.race_api.registration.construct_stripe_event", fake_construct_event)
    monkeypatch.setattr("app.routes.race_api.registration.EmailService.send_registration_confirmation_email", fake_send_email)

    first = test_client.post(
        "/api/race/registration/stripe/webhook/",
        data=b"{}",
        headers={"Stripe-Signature": "test-signature"},
    )
    second = test_client.post(
        "/api/race/registration/stripe/webhook/",
        data=b"{}",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json["message"] == "Payment already confirmed."


def test_stripe_registration_webhook_commit_integrity_error_is_idempotent(test_client, add_test_data, test_app, monkeypatch):
    """Webhook returns 200 instead of 500 when commit hits an integrity race."""
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        race.registration_slug = "webhook-commit-race"
        race.registration_enabled = True

        category = RaceCategory(name="Webhook Commit Race")
        team = Team(name="Commit Race Team")
        user = User(name="Commit Race User", email="commit-race@example.com")
        user.set_password("pass")
        team.members.append(user)
        db.session.add_all([category, team, user])
        db.session.flush()
        race.categories.append(category)
        registration = Registration(race_id=race.id, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.commit()
        race_id = race.id
        team_id = team.id

    fake_event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_commit_race_1",
                "metadata": {
                    "instance": test_app.config["INSTANCE_ID"],
                    "race_id": str(race_id),
                    "team_id": str(team_id),
                },
            }
        },
    }

    monkeypatch.setattr("app.routes.race_api.registration.construct_stripe_event", lambda **kwargs: fake_event)
    monkeypatch.setattr("app.routes.race_api.registration.EmailService.send_registration_confirmation_email", lambda **kwargs: True)
    monkeypatch.setattr("app.routes.race_api.registration.get_checkout_receipt_url", lambda **kwargs: None)

    original_commit = db.session.commit

    def fail_once_then_restore():
        monkeypatch.setattr(db.session, "commit", original_commit)
        raise IntegrityError("INSERT", {}, Exception("duplicate key"))

    monkeypatch.setattr(db.session, "commit", fail_once_then_restore)

    response = test_client.post(
        "/api/race/registration/stripe/webhook/",
        data=b"{}",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert response.status_code == 200
    assert response.json["message"] in {"Payment already confirmed.", "Event ignored"}

    with test_app.app_context():
        updated = Registration.query.filter_by(race_id=race_id, team_id=team_id).first()
        assert updated is not None






@pytest.mark.parametrize("mode, test_mode", [("test", True), ("live", False)])
def test_stripe_mode_endpoint_reports_configured_mode(test_client, test_app, mode, test_mode):
    """The public mode endpoint drives the test-mode banner."""
    test_app.config["STRIPE_MODE"] = mode

    response = test_client.get("/api/race/registration/stripe/mode/")

    assert response.status_code == 200
    assert response.json == {"mode": mode, "test_mode": test_mode}


@pytest.mark.parametrize("mode, livemode", [("live", False), ("test", True)])
def test_stripe_registration_webhook_rejects_event_of_other_mode(test_client, add_test_data, test_app, monkeypatch, caplog, mode, livemode):
    """An event from the other Stripe mode is refused without touching registrations."""
    test_app.config["STRIPE_MODE"] = mode
    with test_app.app_context():
        race = Race.query.filter_by(id=1).first()
        team = Team(name="Mode Team")
        category = RaceCategory(name="Mode")
        db.session.add_all([team, category])
        db.session.flush()
        race.categories.append(category)
        db.session.add(Registration(race_id=race.id, team_id=team.id, race_category_id=category.id))
        db.session.commit()
        team_id = team.id

    monkeypatch.setattr(
        "app.routes.race_api.registration.construct_stripe_event",
        lambda **kwargs: {
            "id": "evt_other_mode",
            "type": "checkout.session.completed",
            "livemode": livemode,
            "data": {"object": {"id": "cs_other_mode", "metadata": {"race_id": "1", "team_id": str(team_id)}}},
        },
    )

    response = test_client.post(
        "/api/race/registration/stripe/webhook/",
        data=b"{}",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert response.status_code == 400
    assert "does not match the configured Stripe mode" in response.json["message"]
    assert f"STRIPE_{mode.upper()}_WEBHOOK_SECRET" in caplog.text
    with test_app.app_context():
        registration = Registration.query.filter_by(race_id=1, team_id=team_id).first()
        assert registration.payment_confirmed is False
        assert registration.stripe_session_id is None


def _add_registration_with_checkout(test_app):
    """A registration with a pending Checkout session created by this app."""
    with test_app.app_context():
        category = RaceCategory(name="Shared account")
        team = Team(name="Shared account team")
        db.session.add_all([category, team])
        db.session.flush()
        registration = Registration(race_id=1, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.flush()
        db.session.add(RegistrationPaymentAttempt(
            registration_id=registration.id, stripe_session_id="cs_own", payment_type="team", status="pending",
        ))
        db.session.commit()
        return team.id


def _post_checkout_completed(test_client, monkeypatch, session_id, metadata):
    monkeypatch.setattr(
        "app.routes.race_api.registration.construct_stripe_event",
        lambda **kwargs: {
            "type": "checkout.session.completed",
            "data": {"object": {"id": session_id, "metadata": metadata}},
        },
    )
    return test_client.post(
        "/api/race/registration/stripe/webhook/", data=b"{}", headers={"Stripe-Signature": "test-signature"},
    )


@pytest.mark.parametrize("marker", [{"instance": "https://other.example.com"}, {}])
def test_stripe_webhook_ignores_payment_of_other_instance(test_client, add_test_data, test_app, monkeypatch, marker):
    """Same race and team ids, but the session was created by another deployment."""
    team_id = _add_registration_with_checkout(test_app)

    response = _post_checkout_completed(
        test_client, monkeypatch, "cs_foreign", {"race_id": "1", "team_id": str(team_id), **marker},
    )

    assert response.status_code == 200
    assert response.json["message"] == "Event ignored"
    with test_app.app_context():
        assert Registration.query.filter_by(race_id=1, team_id=team_id).first().payment_confirmed is False
        assert RegistrationPaymentAttempt.query.filter_by(stripe_session_id="cs_foreign").first() is None


def test_stripe_webhook_confirms_own_session_without_instance_marker(test_client, add_test_data, test_app, monkeypatch):
    """Sessions created before the marker existed are known by their id."""
    team_id = _add_registration_with_checkout(test_app)

    response = _post_checkout_completed(
        test_client, monkeypatch, "cs_own", {"race_id": "1", "team_id": str(team_id), "payment_type": "team"},
    )

    assert response.json["message"] == "Payment confirmed."
    with test_app.app_context():
        assert Registration.query.filter_by(race_id=1, team_id=team_id).first().payment_confirmed is True


def test_stripe_webhook_reports_own_payment_without_registration(test_client, add_test_data, test_app, monkeypatch):
    response = _post_checkout_completed(
        test_client, monkeypatch, "cs_deleted",
        {"race_id": "1", "team_id": "99999", "instance": test_app.config["INSTANCE_ID"]},
    )
    assert response.status_code == 404


def test_checkout_session_is_marked_with_instance(monkeypatch):
    import stripe
    from types import SimpleNamespace
    from app.services.stripe_service import create_registration_checkout_session

    created = {}

    def fake_create(**kwargs):
        created.update(kwargs)
        return SimpleNamespace(id="cs_1", url="https://checkout.example.com")

    monkeypatch.setattr(stripe.checkout.Session, "create", fake_create)
    create_registration_checkout_session(
        secret_key="rk_test_1", success_url="s", cancel_url="c", currency="czk", amount_cents=100,
        race_name="Race", registration_slug="race", team_name="Team", mode="team", members_count=1,
        race_id=1, team_id=2, instance_id="https://one.example.com",
    )
    assert created["metadata"]["instance"] == "https://one.example.com"


def test_brevo_events_match_the_email_they_belong_to(test_client, add_test_data, test_app, monkeypatch):
    """Matched by our header through several events; other emails to the address are skipped."""
    from app.services.email_service import EmailService
    from app.services.email_tracking_service import queue_registration_email, send_queued_email

    sent = []
    monkeypatch.setattr("app.services.email_service.mail.send", sent.append)
    test_app.config["BREVO_WEBHOOK_SECRET"] = "brevo-secret"
    team_id = _add_registration_with_checkout(test_app)
    with test_app.app_context():
        registration = Registration.query.filter_by(race_id=1, team_id=team_id).first()
        log = queue_registration_email(registration, None, "racer@example.com", "registration_confirmation")
        db.session.commit()
        send_queued_email(log, lambda tracking_id: EmailService._send_email_result(
            "Subject", "racer@example.com", "Text", tracking_id=tracking_id))
    tracking_id = sent[0].extra_headers["X-Mailin-custom"]

    def post(event, **extra):
        response = test_client.post(
            "/api/race/registration/brevo/webhook/",
            json={"event": event, "email": "racer@example.com", "message-id": "<1@smtp-relay>", **extra},
            headers={"X-Brevo-Webhook-Secret": "brevo-secret"},
        )
        with test_app.app_context():
            return response.json["updated"], RegistrationEmailLog.query.one().status

    assert post("hard_bounce", **{"X-Mailin-custom": "email-of-other-instance"}) == (0, "sent")
    assert post("hard_bounce") == (0, "sent")
    assert post("delivered", **{"X-Mailin-custom": tracking_id}) == (1, "delivered")
    assert post("opened", **{"X-Mailin-custom": tracking_id}) == (1, "opened")
