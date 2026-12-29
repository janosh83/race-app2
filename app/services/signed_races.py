"""The races a user is signed up for (paid registrations of their teams).

Shared by login and GET /user/signed-races so both return the same shape.
"""
from flask import current_app
from sqlalchemy.orm import selectinload

from app import db
from app.models import Race, RaceCategory, Registration, Team, User, team_members
from app.utils import (
    get_registration_time_windows, resolve_language, resolve_race_contact_note, translated_place_names,
)


def signed_races_for_user(user_id):
    """Return the user's paid registrations as dicts, with race timing, the
    team (name and members, names only) and the category. Finish and bivak
    names are in the user's language when the race has them translated."""
    rows = (
        db.session.query(
            Registration,
            Race.id.label("race_id"),
            Team.id.label("team_id"),
            Team.name.label("team_name"),
            Race.name.label("race_name"),
            Race.description.label("race_description"),
            RaceCategory.name.label("race_category"),
            Race.finish_description.label("finish_description"),
            Race.finish_latitude.label("finish_latitude"),
            Race.finish_longitude.label("finish_longitude"),
            Race.bivak_1_name.label("bivak_1_name"),
            Race.bivak_1_latitude.label("bivak_1_latitude"),
            Race.bivak_1_longitude.label("bivak_1_longitude"),
            Race.bivak_2_name.label("bivak_2_name"),
            Race.bivak_2_latitude.label("bivak_2_latitude"),
            Race.bivak_2_longitude.label("bivak_2_longitude"),
            Race.start_showing_checkpoints_at,
            Race.end_showing_checkpoints_at,
            Race.start_logging_at,
            Race.end_logging_at,
        )
        .join(Race, Registration.race_id == Race.id)
        .join(Team, Registration.team_id == Team.id)
        .join(RaceCategory, Registration.race_category_id == RaceCategory.id)
        .join(team_members, team_members.c.team_id == Team.id)
        .filter(team_members.c.user_id == int(user_id))
        .filter(Registration.payment_confirmed.is_(True))
        .all()
    )

    # All members of the user's teams in one query.
    team_ids = {row.team_id for row in rows}
    members_by_team = {team_id: [] for team_id in team_ids}
    if team_ids:
        member_rows = (
            db.session.query(team_members.c.team_id, User.id, User.name)
            .join(User, User.id == team_members.c.user_id)
            .filter(team_members.c.team_id.in_(team_ids))
            .order_by(User.name)
            .all()
        )
        for team_id, member_id, member_name in member_rows:
            members_by_team[team_id].append({"id": member_id, "name": member_name})

    # Translated place names, in the language race content uses for this user.
    user = db.session.get(User, int(user_id))
    race_ids = {row.race_id for row in rows}
    races = {
        race.id: race
        for race in Race.query.options(selectinload(Race.translations)).filter(Race.id.in_(race_ids)).all()
    } if race_ids else {}

    def place_names(row):
        race = races.get(row.race_id)
        if race is None:
            return translated_place_names(row)
        language = resolve_language(race, user)
        translation = next((tr for tr in race.translations if tr.language == language), None)
        return translated_place_names(row, translation)

    result = []
    for row in rows:
        places = place_names(row)
        race = races.get(row.race_id)
        # Per-registration windows; fixed-mode races fall back to the race's own.
        windows = get_registration_time_windows(row.Registration, race)
        result.append({
            "race_id": row.race_id,
            "team_id": row.team_id,
            "team_name": row.team_name,
            "team_members": members_by_team.get(row.team_id, []),
            "race_name": row.race_name,
            "race_category": row.race_category,
            "race_description": row.race_description,
            "finish_description": places["finish_description"],
            "finish_latitude": row.finish_latitude,
            "finish_longitude": row.finish_longitude,
            "bivak_1_name": places["bivak_1_name"],
            "bivak_1_latitude": row.bivak_1_latitude,
            "bivak_1_longitude": row.bivak_1_longitude,
            "bivak_2_name": places["bivak_2_name"],
            "bivak_2_latitude": row.bivak_2_latitude,
            "bivak_2_longitude": row.bivak_2_longitude,
            "start_showing_checkpoints": windows['start_showing_checkpoints_at'],
            "end_showing_checkpoints": windows['end_showing_checkpoints_at'],
            "start_logging": windows['start_logging_at'],
            "end_logging": windows['end_logging_at'],
            # Same contact as in the registration email.
            "contact_email": race.contact_email or current_app.config.get('SUPPORT_EMAIL') or None,
            "contact_note": resolve_race_contact_note(race, resolve_language(race, user)),
        })
    return result
