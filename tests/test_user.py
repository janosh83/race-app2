"""
Test cases for app/routes/user.py endpoints.

Tests the user endpoints:
- GET /api/user/ - Get all users (admin only)
- POST /api/user/ - Create a new user (admin only)
- PUT /api/user/<id>/ - Update a user (admin only)
- DELETE /api/user/<id>/ - Delete a user (admin only)
- GET /api/user/signed-races/ - Get races the current user is signed to
"""

import uuid
import pytest
from sqlalchemy.exc import IntegrityError
from app import db
from app.utils import utc_now
from app.models import Race, Team, User, RaceCategory, Registration, RegistrationEmailLog, RefreshSession
from datetime import datetime, timedelta


@pytest.fixture
def add_test_data(test_app):
    """Create test data including users, teams, races, and registrations."""
    with test_app.app_context():
        now = utc_now()
        some_time_earlier = now - timedelta(minutes=10)
        some_time_later = now + timedelta(minutes=10)

        # Create race categories
        category1 = RaceCategory(name="Bikes", description="For cyclists")
        category2 = RaceCategory(name="Cars", description="For drivers")
        db.session.add_all([category1, category2])
        db.session.commit()

        # Create races
        race1 = Race(
            name="Spring Race",
            description="24 hours exploring",
            finish_description="Spring finish",
            finish_latitude=49.1234,
            finish_longitude=16.9876,
            bivak_1_name="Camp One",
            bivak_1_latitude=49.2234,
            bivak_1_longitude=17.0876,
            start_showing_checkpoints_at=some_time_earlier,
            end_showing_checkpoints_at=some_time_later,
            start_logging_at=some_time_earlier,
            end_logging_at=some_time_later
        )
        race2 = Race(
            name="Summer Challenge",
            description="Weekend adventure",
            start_showing_checkpoints_at=some_time_earlier + timedelta(days=30),
            end_showing_checkpoints_at=some_time_later + timedelta(days=30),
            start_logging_at=some_time_earlier + timedelta(days=30),
            end_logging_at=some_time_later + timedelta(days=30)
        )
        race3 = Race(
            name="Winter Rally",
            description="Cold weather challenge",
            start_showing_checkpoints_at=some_time_earlier + timedelta(days=60),
            end_showing_checkpoints_at=some_time_later + timedelta(days=60),
            start_logging_at=some_time_earlier + timedelta(days=60),
            end_logging_at=some_time_later + timedelta(days=60)
        )

        db.session.add_all([race1, race2, race3])
        db.session.commit()

        # Create users
        user1 = User(name="User One", email="user1@example.com", is_administrator=False)
        user1.set_password("password")

        user2 = User(name="User Two", email="user2@example.com", is_administrator=False)
        user2.set_password("password")

        user3 = User(name="User Three", email="user3@example.com", is_administrator=False)
        user3.set_password("password")

        db.session.add_all([user1, user2, user3])
        db.session.commit()

        # Create teams
        team1 = Team(name="Team Alpha")
        team1.members.append(user1)  # user1 in team1

        team2 = Team(name="Team Beta")
        team2.members.append(user1)  # user1 also in team2
        team2.members.append(user2)  # user2 in team2

        team3 = Team(name="Team Gamma")
        team3.members.append(user2)  # user2 also in team3

        team4 = Team(name="Team Omega")
        # team4 has no members (user3 is not in any team)

        db.session.add_all([team1, team2, team3, team4])
        db.session.commit()

        # Create registrations
        # Team1 signed for race1 with category1
        reg1 = Registration(race_id=race1.id, team_id=team1.id, race_category_id=category1.id, payment_confirmed=True)

        # Team2 signed for race2 with category2
        reg2 = Registration(race_id=race2.id, team_id=team2.id, race_category_id=category2.id, payment_confirmed=True)

        # Team3 signed for race1 with category2
        reg3 = Registration(race_id=race1.id, team_id=team3.id, race_category_id=category2.id, payment_confirmed=True)

        # Team4 signed for race3 with category1 (no members in this team)
        reg4 = Registration(race_id=race3.id, team_id=team4.id, race_category_id=category1.id, payment_confirmed=True)

        db.session.add_all([reg1, reg2, reg3, reg4])
        db.session.commit()


# GET /api/user/signed-races/ endpoint tests

def test_get_signed_races_success(test_client, add_test_data):
    """Test getting signed races for user with multiple registrations."""
    # Login as user1 who is in team1 (race1) and team2 (race2)
    response = test_client.post("/auth/login/", json={"email": "user1@example.com", "password": "password"})
    headers = {"Authorization": f"Bearer {response.json['access_token']}"}

    response = test_client.get("/api/user/signed-races/", headers=headers)
    assert response.status_code == 200
    assert "signed_races" in response.json

    signed_races = response.json["signed_races"]
    assert len(signed_races) == 2

    # Check race details are present
    race_ids = [race["race_id"] for race in signed_races]
    assert 1 in race_ids  # Spring Race
    assert 2 in race_ids  # Summer Challenge

    # Verify structure of returned data
    for race in signed_races:
        assert "race_id" in race
        assert "team_id" in race
        assert "race_name" in race
        assert "race_category" in race
        assert "race_description" in race
        assert "finish_description" in race
        assert "finish_latitude" in race
        assert "finish_longitude" in race
        assert "bivak_1_name" in race
        assert "start_showing_checkpoints" in race
        assert "end_showing_checkpoints" in race
        assert "start_logging" in race
        assert "end_logging" in race


def test_get_signed_races_includes_team_name_and_members(test_client, add_test_data):
    """Each signed race carries its team's name and members (names only)."""
    response = test_client.post("/auth/login/", json={"email": "user1@example.com", "password": "password"})
    headers = {"Authorization": f"Bearer {response.json['access_token']}"}

    signed_races = test_client.get("/api/user/signed-races/", headers=headers).json["signed_races"]
    by_race = {race["race_id"]: race for race in signed_races}

    assert by_race[1]["team_name"] == "Team Alpha"
    assert by_race[1]["team_members"] == [{"id": 1, "name": "User One"}]
    assert by_race[2]["team_name"] == "Team Beta"
    assert by_race[2]["team_members"] == [{"id": 1, "name": "User One"}, {"id": 2, "name": "User Two"}]
    # No e-mail addresses of teammates.
    assert all(set(member) == {"id", "name"} for race in signed_races for member in race["team_members"])


def test_get_signed_races_includes_contact(test_client, test_app, add_test_data, monkeypatch):
    """The race's own contact, or the deployment's when the race has none."""
    monkeypatch.setitem(test_app.config, "SUPPORT_EMAIL", "support@example.com")
    race = db.session.get(Race, 1)
    race.contact_email = "spring@example.com"
    race.contact_note = "Call the organiser."
    db.session.commit()

    response = test_client.post("/auth/login/", json={"email": "user1@example.com", "password": "password"})
    by_race = {race["race_id"]: race for race in response.json["signed_races"]}

    assert (by_race[1]["contact_email"], by_race[1]["contact_note"]) == ("spring@example.com", "Call the organiser.")
    assert (by_race[2]["contact_email"], by_race[2]["contact_note"]) == ("support@example.com", None)


def test_login_signed_races_include_team(test_client, add_test_data):
    """Login returns the same signed-races shape, team included."""
    response = test_client.post("/auth/login/", json={"email": "user2@example.com", "password": "password"})
    by_race = {race["race_id"]: race for race in response.json["signed_races"]}

    assert by_race[1]["team_name"] == "Team Gamma"
    assert by_race[1]["race_category"] == "Cars"
    assert [m["name"] for m in by_race[2]["team_members"]] == ["User One", "User Two"]


def test_get_signed_races_specific_details(test_client, add_test_data):
    """Test that returned race details match expected values."""
    # Login as user1
    response = test_client.post("/auth/login/", json={"email": "user1@example.com", "password": "password"})
    headers = {"Authorization": f"Bearer {response.json['access_token']}"}

    response = test_client.get("/api/user/signed-races/", headers=headers)
    assert response.status_code == 200

    signed_races = response.json["signed_races"]

    # Find Spring Race
    spring_race = next((r for r in signed_races if r["race_id"] == 1), None)
    assert spring_race is not None
    assert spring_race["race_name"] == "Spring Race"
    assert spring_race["race_description"] == "24 hours exploring"
    assert spring_race["race_category"] == "Bikes"
    assert spring_race["team_id"] == 1
    assert spring_race["finish_description"] == "Spring finish"
    assert spring_race["finish_latitude"] == pytest.approx(49.1234)
    assert spring_race["finish_longitude"] == pytest.approx(16.9876)
    assert spring_race["bivak_1_name"] == "Camp One"

    # Find Summer Challenge
    summer_race = next((r for r in signed_races if r["race_id"] == 2), None)
    assert summer_race is not None
    assert summer_race["race_name"] == "Summer Challenge"
    assert summer_race["race_description"] == "Weekend adventure"
    assert summer_race["race_category"] == "Cars"
    assert summer_race["team_id"] == 2
    assert summer_race["finish_latitude"] is None


def test_get_signed_races_user_in_multiple_teams_same_race(test_client, add_test_data):
    """Test user who is in multiple teams signed for different races."""
    # Login as user2 who is in team2 (race2) and team3 (race1)
    response = test_client.post("/auth/login/", json={"email": "user2@example.com", "password": "password"})
    headers = {"Authorization": f"Bearer {response.json['access_token']}"}

    response = test_client.get("/api/user/signed-races/", headers=headers)
    assert response.status_code == 200

    signed_races = response.json["signed_races"]
    assert len(signed_races) == 2

    race_ids = [race["race_id"] for race in signed_races]
    assert 1 in race_ids  # Spring Race (via team3)
    assert 2 in race_ids  # Summer Challenge (via team2)


def test_get_signed_races_no_registrations(test_client, add_test_data):
    """Test user who is not in any team returns empty list."""
    # Login as user3 who is not in any team
    response = test_client.post("/auth/login/", json={"email": "user3@example.com", "password": "password"})
    headers = {"Authorization": f"Bearer {response.json['access_token']}"}

    response = test_client.get("/api/user/signed-races/", headers=headers)
    assert response.status_code == 200
    assert "signed_races" in response.json
    assert len(response.json["signed_races"]) == 0


def test_get_signed_races_unauthorized(test_client, add_test_data):
    """Test getting signed races without JWT returns 401."""
    response = test_client.get("/api/user/signed-races/")
    assert response.status_code == 401


def test_get_signed_races_invalid_token(test_client, add_test_data):
    """Test getting signed races with invalid JWT returns 422."""
    headers = {"Authorization": "Bearer invalid_token_here"}
    response = test_client.get("/api/user/signed-races/", headers=headers)
    assert response.status_code == 422


def test_get_signed_races_admin_user(test_client, add_test_data, admin_auth_headers):
    """Test that admin users can also get their signed races."""
    # The admin_auth_headers fixture creates an admin user
    # This admin is not in any team, so should return empty list
    response = test_client.get("/api/user/signed-races/", headers=admin_auth_headers)
    assert response.status_code == 200
    assert "signed_races" in response.json
    # Admin created by fixture is not in any team
    assert len(response.json["signed_races"]) == 0


def test_get_signed_races_timing_fields_format(test_client, add_test_data):
    """Test that timing fields are returned in proper format."""
    # Login as user1
    response = test_client.post("/auth/login/", json={"email": "user1@example.com", "password": "password"})
    headers = {"Authorization": f"Bearer {response.json['access_token']}"}

    response = test_client.get("/api/user/signed-races/", headers=headers)
    assert response.status_code == 200

    signed_races = response.json["signed_races"]
    assert len(signed_races) > 0

    # Check that timing fields are present and not None
    for race in signed_races:
        assert race["start_showing_checkpoints"] is not None
        assert race["end_showing_checkpoints"] is not None
        assert race["start_logging"] is not None
        assert race["end_logging"] is not None
        # These should be datetime strings in ISO format
        assert isinstance(race["start_showing_checkpoints"], str)
        assert isinstance(race["end_showing_checkpoints"], str)
        assert isinstance(race["start_logging"], str)
        assert isinstance(race["end_logging"], str)


def test_get_signed_races_returns_correct_team_id(test_client, add_test_data):
    """Test that the correct team_id is returned for each race."""
    # Login as user1 who is in team1 for race1 and team2 for race2
    response = test_client.post("/auth/login/", json={"email": "user1@example.com", "password": "password"})
    headers = {"Authorization": f"Bearer {response.json['access_token']}"}

    response = test_client.get("/api/user/signed-races/", headers=headers)
    assert response.status_code == 200

    signed_races = response.json["signed_races"]

    # Find races and verify team IDs
    for race in signed_races:
        if race["race_id"] == 1:  # Spring Race
            assert race["team_id"] == 1  # Should be team1
        elif race["race_id"] == 2:  # Summer Challenge
            assert race["team_id"] == 2  # Should be team2

# GET /api/user/ endpoint tests

def test_get_users_success(test_client, add_test_data, admin_auth_headers):
    """Test getting all users as admin."""
    response = test_client.get("/api/user/", headers=admin_auth_headers)
    assert response.status_code == 200
    assert isinstance(response.json, list)
    # Should have at least user1, user2, user3 + admin user from fixture
    assert len(response.json) >= 3

    # Verify user structure
    for user in response.json:
        assert "id" in user
        assert "name" in user
        assert "email" in user
        assert "is_administrator" in user
        assert "preferred_language" in user


def test_get_users_contains_expected_users(test_client, add_test_data, admin_auth_headers):
    """Test that the user list contains expected users."""
    response = test_client.get("/api/user/", headers=admin_auth_headers)
    assert response.status_code == 200

    users = response.json
    emails = [user["email"] for user in users]

    assert "user1@example.com" in emails
    assert "user2@example.com" in emails
    assert "user3@example.com" in emails


def test_get_users_paginated_success(test_client, add_test_data, admin_auth_headers):
    """Test getting paginated users returns data and metadata."""
    response = test_client.get("/api/user/?page=1&per_page=2", headers=admin_auth_headers)
    assert response.status_code == 200
    assert "data" in response.json
    assert "meta" in response.json
    assert isinstance(response.json["data"], list)
    assert len(response.json["data"]) <= 2
    assert response.json["meta"]["page"] == 1
    assert response.json["meta"]["per_page"] == 2
    assert response.json["meta"]["total"] >= 3


def test_get_users_paginated_invalid_params(test_client, add_test_data, admin_auth_headers):
    """Invalid pagination params should return 400."""
    response = test_client.get("/api/user/?page=abc&per_page=10", headers=admin_auth_headers)
    assert response.status_code == 400
    assert "errors" in response.json
    assert "page" in response.json["errors"]


def test_get_users_paginated_out_of_range(test_client, add_test_data, admin_auth_headers):
    """Out-of-range pagination params should return 400 with field errors."""
    response = test_client.get("/api/user/?page=0&per_page=101", headers=admin_auth_headers)
    assert response.status_code == 400
    assert "errors" in response.json
    assert "page" in response.json["errors"]
    assert "per_page" in response.json["errors"]


def test_get_users_unauthorized(test_client, add_test_data):
    """Test getting users without authentication returns 401."""
    response = test_client.get("/api/user/")
    assert response.status_code == 401


def test_get_users_forbidden(test_client, add_test_data, regular_user_auth_headers):
    """Test getting users as non-admin returns 403."""
    response = test_client.get("/api/user/", headers=regular_user_auth_headers)
    assert response.status_code == 403


# POST /api/user/ endpoint tests

def test_create_user_success(test_client, admin_auth_headers):
    """Test creating a new user as admin."""
    new_user = {
        "name": "New User",
        "email": "newuser@example.com",
        "password": "newpassword123",
        "is_administrator": False
    }

    response = test_client.post("/api/user/", json=new_user, headers=admin_auth_headers)
    assert response.status_code == 201
    assert response.json["name"] == "New User"
    assert response.json["email"] == "newuser@example.com"
    assert response.json["is_administrator"] is False
    assert "id" in response.json
    assert "preferred_language" in response.json


def test_create_user_with_admin_flag(test_client, admin_auth_headers):
    """Test creating a new admin user."""
    new_user = {
        "name": "Admin User",
        "email": "adminuser@example.com",
        "password": "adminpass123",
        "is_administrator": True
    }

    response = test_client.post("/api/user/", json=new_user, headers=admin_auth_headers)
    assert response.status_code == 201
    assert response.json["is_administrator"] is True


def test_create_user_minimal_fields(test_client, admin_auth_headers):
    """Test creating user with only required fields."""
    new_user = {
        "email": "minimal@example.com",
        "password": "password123"
    }

    response = test_client.post("/api/user/", json=new_user, headers=admin_auth_headers)
    assert response.status_code == 201
    assert response.json["email"] == "minimal@example.com"
    assert response.json["name"] == ""  # Empty name when not provided


def test_create_user_missing_email(test_client, admin_auth_headers):
    """Test creating user without email returns 400."""
    new_user = {
        "name": "No Email User",
        "password": "password123"
    }

    response = test_client.post("/api/user/", json=new_user, headers=admin_auth_headers)
    assert response.status_code == 400
    assert "email" in response.json.get("msg", "").lower() or "email" in str(response.json).lower()


def test_create_user_missing_password(test_client, admin_auth_headers):
    """Test creating user without password returns 400."""
    new_user = {
        "name": "No Password User",
        "email": "nopass@example.com"
    }

    response = test_client.post("/api/user/", json=new_user, headers=admin_auth_headers)
    assert response.status_code == 400


def test_create_user_duplicate_email(test_client, add_test_data, admin_auth_headers):
    """Test creating user with existing email returns 409."""
    new_user = {
        "name": "Duplicate",
        "email": "user1@example.com",  # Already exists in fixture
        "password": "password123"
    }

    response = test_client.post("/api/user/", json=new_user, headers=admin_auth_headers)
    assert response.status_code == 409
    assert "already exists" in response.json.get("msg", "").lower()


def test_create_user_commit_conflict_returns_409(test_client, admin_auth_headers, monkeypatch):
    """Create user returns deterministic 409 when commit hits unique-email race."""
    original_commit = db.session.commit

    def fail_once_then_restore():
        monkeypatch.setattr(db.session, "commit", original_commit)
        raise IntegrityError("INSERT", {}, Exception("duplicate key"))

    monkeypatch.setattr(db.session, "commit", fail_once_then_restore)

    response = test_client.post(
        "/api/user/",
        json={
            "name": "Race Conflict",
            "email": "race-conflict@example.com",
            "password": "password123",
        },
        headers=admin_auth_headers,
    )

    assert response.status_code == 409
    assert response.json == {"msg": "User with this email already exists"}


def test_create_user_unauthorized(test_client):
    """Test creating user without authentication returns 401."""
    new_user = {
        "name": "New User",
        "email": "newuser@example.com",
        "password": "password123"
    }

    response = test_client.post("/api/user/", json=new_user)
    assert response.status_code == 401


def test_create_user_forbidden(test_client, add_test_data, regular_user_auth_headers):
    """Test creating user as non-admin returns 403."""
    new_user = {
        "name": "New User",
        "email": "newuser@example.com",
        "password": "password123"
    }

    response = test_client.post("/api/user/", json=new_user, headers=regular_user_auth_headers)
    assert response.status_code == 403


# PUT /api/user/<id>/ endpoint tests

def test_update_user_success(test_client, add_test_data, admin_auth_headers):
    """Test updating a user as admin."""
    update_data = {
        "name": "Updated User One",
        "email": "updatedemail@example.com"
    }

    response = test_client.put("/api/user/1/", json=update_data, headers=admin_auth_headers)
    assert response.status_code == 200
    assert response.json["name"] == "Updated User One"
    assert response.json["email"] == "updatedemail@example.com"
    assert "preferred_language" in response.json


def test_update_user_password(test_client, add_test_data, admin_auth_headers):
    """Test updating user password."""
    update_data = {
        "password": "newpassword456"
    }

    response = test_client.put("/api/user/1/", json=update_data, headers=admin_auth_headers)
    assert response.status_code == 200
    assert "preferred_language" in response.json

    # Verify new password works
    login_response = test_client.post("/auth/login/", json={
        "email": response.json["email"],
        "password": "newpassword456"
    })
    assert login_response.status_code == 200


def _add_refresh_session(user_id):
    db.session.add(RefreshSession(id=str(uuid.uuid4()), user_id=user_id, current_jti=str(uuid.uuid4()), rotated_at=utc_now()))
    db.session.commit()


def test_update_user_password_revokes_refresh_sessions(test_client, add_test_data, admin_auth_headers):
    """Changing the password logs the user out on every device."""
    _add_refresh_session(1)
    _add_refresh_session(1)

    response = test_client.put("/api/user/1/", json={"password": "newpassword456"}, headers=admin_auth_headers)
    assert response.status_code == 200
    assert RefreshSession.query.filter_by(user_id=1).count() == 0


def test_update_user_without_password_keeps_refresh_sessions(test_client, add_test_data, admin_auth_headers):
    _add_refresh_session(1)

    response = test_client.put("/api/user/1/", json={"name": "Renamed"}, headers=admin_auth_headers)
    assert response.status_code == 200
    assert RefreshSession.query.filter_by(user_id=1).count() == 1


def test_update_user_admin_flag(test_client, add_test_data, admin_auth_headers):
    """Test updating user admin status."""
    update_data = {
        "is_administrator": True
    }

    response = test_client.put("/api/user/1/", json=update_data, headers=admin_auth_headers)
    assert response.status_code == 200
    assert response.json["is_administrator"] is True
    assert "preferred_language" in response.json


def test_update_user_partial_fields(test_client, add_test_data, admin_auth_headers):
    """Test updating only some fields."""
    # Get original data first
    get_response = test_client.get("/api/user/", headers=admin_auth_headers)
    original_user = next((u for u in get_response.json if u["id"] == 1), None)

    # Update only name
    update_data = {"name": "New Name"}
    response = test_client.put("/api/user/1/", json=update_data, headers=admin_auth_headers)

    assert response.status_code == 200
    assert response.json["name"] == "New Name"
    assert response.json["email"] == original_user["email"]  # Email unchanged
    assert "preferred_language" in response.json


def test_update_user_duplicate_email(test_client, add_test_data, admin_auth_headers):
    """Test updating user to existing email returns 409."""
    update_data = {
        "email": "user2@example.com"  # Already used by another user
    }

    response = test_client.put("/api/user/1/", json=update_data, headers=admin_auth_headers)
    assert response.status_code == 409
    assert "already taken" in response.json.get("msg", "").lower()


def test_update_user_commit_conflict_returns_409(test_client, add_test_data, admin_auth_headers, monkeypatch):
    """Update user returns deterministic 409 when commit hits unique-email race."""
    original_commit = db.session.commit

    def fail_once_then_restore():
        monkeypatch.setattr(db.session, "commit", original_commit)
        raise IntegrityError("UPDATE", {}, Exception("duplicate key"))

    monkeypatch.setattr(db.session, "commit", fail_once_then_restore)

    response = test_client.put(
        "/api/user/1/",
        json={"email": "new-unique@example.com"},
        headers=admin_auth_headers,
    )

    assert response.status_code == 409
    assert response.json == {"msg": "Email already taken"}


def test_update_user_not_found(test_client, admin_auth_headers):
    """Test updating non-existent user returns 404."""
    update_data = {"name": "Updated"}

    response = test_client.put("/api/user/9999/", json=update_data, headers=admin_auth_headers)
    assert response.status_code == 404


def test_update_user_unauthorized(test_client, add_test_data):
    """Test updating user without authentication returns 401."""
    update_data = {"name": "Updated"}

    response = test_client.put("/api/user/1/", json=update_data)
    assert response.status_code == 401


def test_update_user_forbidden(test_client, add_test_data, regular_user_auth_headers):
    """Test updating another user as non-admin returns 403."""
    # regular_user_auth_headers creates its own user (not from add_test_data)
    # So it should fail trying to update user 1 from add_test_data
    update_data = {"name": "Updated"}

    response = test_client.put("/api/user/1/", json=update_data, headers=regular_user_auth_headers)
    assert response.status_code == 403


def test_update_user_self_allowed(test_client, add_test_data):
    """Test that a user can update themselves."""
    # Login as user1 from add_test_data
    login_response = test_client.post("/auth/login/", json={
        "email": "user1@example.com",
        "password": "password"
    })
    assert login_response.status_code == 200
    user1_headers = {"Authorization": f"Bearer {login_response.json['access_token']}"}

    update_data = {"name": "User One Updated"}

    # User 1 updating themselves should succeed
    response = test_client.put("/api/user/1/", json=update_data, headers=user1_headers)
    assert response.status_code == 200
    assert response.json["name"] == "User One Updated"
    assert "preferred_language" in response.json


def test_update_user_self_preferred_language(test_client, add_test_data):
    """Test that a user can update their preferred language."""
    # Login as user2 from add_test_data
    login_response = test_client.post("/auth/login/", json={
        "email": "user2@example.com",
        "password": "password"
    })
    assert login_response.status_code == 200
    user2_headers = {"Authorization": f"Bearer {login_response.json['access_token']}"}

    update_data = {"preferred_language": "cs"}

    # User 2 updating their language preference should succeed
    response = test_client.put("/api/user/2/", json=update_data, headers=user2_headers)
    assert response.status_code == 200
    assert response.json["preferred_language"] == "cs"


def test_update_user_self_cannot_change_admin(test_client, add_test_data):
    """Test that a non-admin user cannot change their admin status."""
    # Login as user3 from add_test_data
    login_response = test_client.post("/auth/login/", json={
        "email": "user3@example.com",
        "password": "password"
    })
    assert login_response.status_code == 200
    user3_headers = {"Authorization": f"Bearer {login_response.json['access_token']}"}

    update_data = {"is_administrator": True}

    # User 3 trying to make themselves admin should fail
    response = test_client.put("/api/user/3/", json=update_data, headers=user3_headers)
    assert response.status_code == 403


# DELETE /api/user/<id>/ endpoint tests

def test_get_users_sorted_by_name(test_client, add_test_data, admin_auth_headers):
    """Users come sorted by name, case-insensitively, also when paginated."""
    for name, email in [("zoe", "zoe@example.com"), ("Adam", "adam@example.com")]:
        response = test_client.post("/api/user/", json={"name": name, "email": email, "password": "x"}, headers=admin_auth_headers)
        assert response.status_code == 201

    names = [u["name"] for u in test_client.get("/api/user/", headers=admin_auth_headers).json]
    paged = [u["name"] for u in test_client.get("/api/user/?page=1&per_page=100", headers=admin_auth_headers).json["data"]]

    assert names == sorted(names, key=str.lower)
    assert paged == names


def test_delete_user_success(test_client, add_test_data, admin_auth_headers):
    """Test deleting a user as admin."""
    response = test_client.delete("/api/user/1/", headers=admin_auth_headers)
    assert response.status_code == 200
    assert "deleted successfully" in response.json.get("msg", "").lower()

    # Verify user is actually deleted
    get_response = test_client.get("/api/user/", headers=admin_auth_headers)
    user_ids = [u["id"] for u in get_response.json]
    assert 1 not in user_ids


def test_delete_user_cannot_delete_self(test_client, add_test_data, admin_auth_headers):
    """An admin can't delete their own account from the admin area."""
    admin = User.query.filter_by(email="admin@test.com").first()

    response = test_client.delete(f"/api/user/{admin.id}/", headers=admin_auth_headers)

    assert response.status_code == 400
    assert response.json["code"] == "cannot_delete_self"
    assert db.session.get(User, admin.id) is not None


def test_delete_user_keeps_registration_email_logs(test_client, add_test_data, admin_auth_headers):
    """Email logs of a deleted user stay, without the user link."""
    registration = Registration.query.first()
    log = RegistrationEmailLog(registration_id=registration.id, user_id=2, email_address="u2@example.com",
                               template_type="registration_confirmation")
    db.session.add(log)
    db.session.commit()
    log_id = log.id

    response = test_client.delete("/api/user/2/", headers=admin_auth_headers)

    assert response.status_code == 200
    kept = db.session.get(RegistrationEmailLog, log_id)
    assert kept is not None and kept.user_id is None and kept.email_address == "u2@example.com"


def test_delete_user_not_found(test_client, admin_auth_headers):
    """Test deleting non-existent user returns 404."""
    response = test_client.delete("/api/user/9999/", headers=admin_auth_headers)
    assert response.status_code == 404


def test_delete_user_unauthorized(test_client, add_test_data):
    """Test deleting user without authentication returns 401."""
    response = test_client.delete("/api/user/1/")
    assert response.status_code == 401


def test_delete_user_forbidden(test_client, add_test_data, regular_user_auth_headers):
    """Test deleting user as non-admin returns 403."""
    response = test_client.delete("/api/user/1/", headers=regular_user_auth_headers)
    assert response.status_code == 403


def test_delete_user_by_id(test_client, add_test_data, admin_auth_headers):
    """Test that correct user is deleted."""
    # Get original count
    get_response = test_client.get("/api/user/", headers=admin_auth_headers)
    original_count = len(get_response.json)

    # Delete user 2
    response = test_client.delete("/api/user/2/", headers=admin_auth_headers)
    assert response.status_code == 200

    # Verify count decreased and correct user removed
    get_response = test_client.get("/api/user/", headers=admin_auth_headers)
    new_count = len(get_response.json)
    assert new_count == original_count - 1

    user_ids = [u["id"] for u in get_response.json]
    assert 2 not in user_ids
    assert 1 in user_ids  # Other user still exists

def test_signed_races_place_names_in_users_language(test_client, add_test_data):
    """Finish and bivak names come from the race translation in the user's
    language; a place without a translated name keeps the race's own."""
    from app.models import RaceTranslation

    with test_client.application.app_context():
        db.session.add(RaceTranslation(race_id=1, language="cs", name="Jarní závod", bivak_1_name="Tábor jedna"))
        User.query.filter_by(email="user1@example.com").first().preferred_language = "cs"
        db.session.commit()

    def spring_race(email):
        login = test_client.post("/auth/login/", json={"email": email, "password": "password"})
        races = test_client.get(
            "/api/user/signed-races/", headers={"Authorization": f"Bearer {login.json['access_token']}"}
        ).json["signed_races"]
        return next(r for r in races if r["race_id"] == 1)

    czech = spring_race("user1@example.com")
    assert czech["bivak_1_name"] == "Tábor jedna"
    assert czech["finish_description"] == "Spring finish"

    other = spring_race("user2@example.com")
    assert other["bivak_1_name"] == "Camp One"
