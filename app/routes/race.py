import logging
from datetime import timedelta
from flask import Blueprint, jsonify, request
from marshmallow import ValidationError

from app import db
from app.models import Race, CheckpointLog, TaskLog, RaceTranslation
from app.routes.race_api.checkpoints import checkpoints_bp
from app.routes.race_api.tasks import tasks_bp
from app.routes.race_api.race_categories import race_categories_bp
from app.routes.race_api.visits import race_visits_bp
from app.routes.race_api.results import race_results_bp
from app.routes.race_api.statistics import race_statistics_bp
from app.routes.race_api.team_paths import race_team_paths_bp
from app.routes.race_api.positions import race_positions_bp
from app.routes.race_api.registration import race_registration_bp
from app.routes.race_api.team_payment import team_payment_bp
from app.routes.admin import admin_required
from app.utils import (
  RACE_PLACE_NAME_FIELDS,
  parse_datetime,
  translated_place_names,
  utc_now,
)
from app.schemas import RaceCreateSchema, RaceUpdateSchema
from app.schemas import RaceTranslationCreateSchema, RaceTranslationUpdateSchema
from app.constants import SUPPORTED_LANGUAGES, DEFAULT_LANGUAGE

logger = logging.getLogger(__name__)

RACE_LOCATION_FIELDS = (
  "finish_description",
  "finish_latitude",
  "finish_longitude",
  "bivak_1_name",
  "bivak_1_latitude",
  "bivak_1_longitude",
  "bivak_2_name",
  "bivak_2_latitude",
  "bivak_2_longitude",
)


def serialize_race(race, name=None, description=None, race_greeting=None, places=None):
  """`places`: translated finish/bivak names (from translated_place_names)."""
  places = places or {}
  return {
    "id": race.id,
    "name": name if name is not None else race.name,
    "description": description if description is not None else race.description,
    "race_greeting": race_greeting if race_greeting is not None else race.race_greeting,
    "contact_email": race.contact_email,
    "contact_note": race.contact_note,
    "finish_description": places.get("finish_description", race.finish_description),
    "finish_latitude": race.finish_latitude,
    "finish_longitude": race.finish_longitude,
    "bivak_1_name": places.get("bivak_1_name", race.bivak_1_name),
    "bivak_1_latitude": race.bivak_1_latitude,
    "bivak_1_longitude": race.bivak_1_longitude,
    "bivak_2_name": places.get("bivak_2_name", race.bivak_2_name),
    "bivak_2_latitude": race.bivak_2_latitude,
    "bivak_2_longitude": race.bivak_2_longitude,
    "start_showing_checkpoints_at": race.start_showing_checkpoints_at,
    "end_showing_checkpoints_at": race.end_showing_checkpoints_at,
    "start_logging_at": race.start_logging_at,
    "end_logging_at": race.end_logging_at,
    "time_constraint_mode": race.time_constraint_mode,
    "start_showing_offset_seconds": race.start_showing_offset_seconds,
    "end_showing_offset_seconds": race.end_showing_offset_seconds,
    "start_logging_offset_seconds": race.start_logging_offset_seconds,
    "end_logging_offset_seconds": race.end_logging_offset_seconds,
    "registration_slug": race.registration_slug,
    "registration_enabled": race.registration_enabled,
    "min_team_size": race.min_team_size,
    "max_team_size": race.max_team_size,
    "allow_team_registration": race.allow_team_registration,
    "allow_individual_registration": race.allow_individual_registration,
    "registration_currency": race.registration_currency,
    "registration_pricing_strategy": race.registration_pricing_strategy,
    "registration_team_amount_cents": race.registration_team_amount_cents,
    "registration_individual_amount_cents": race.registration_individual_amount_cents,
    "registration_driver_amount_cents": race.registration_driver_amount_cents,
    "registration_codriver_amount_cents": race.registration_codriver_amount_cents,
    "supported_languages": race.supported_languages,
    "default_language": race.default_language,
  }


def serialize_race_translation(translation):
  return {
    "id": translation.id,
    "language": translation.language,
    "name": translation.name,
    "description": translation.description,
    "race_greeting": translation.race_greeting,
    "contact_note": translation.contact_note,
    "finish_description": translation.finish_description,
    "bivak_1_name": translation.bivak_1_name,
    "bivak_2_name": translation.bivak_2_name,
  }


def validate_race_location_state(data, race=None):
    for latitude_key, longitude_key, name in (
        ("finish_latitude", "finish_longitude", "finish"),
        ("bivak_1_latitude", "bivak_1_longitude", "bivak_1"),
        ("bivak_2_latitude", "bivak_2_longitude", "bivak_2"),
    ):
        latitude = data.get(latitude_key)
        longitude = data.get(longitude_key)
        if race is not None:
            if latitude_key not in data:
                latitude = getattr(race, latitude_key)
            if longitude_key not in data:
                longitude = getattr(race, longitude_key)
        if (latitude is None) != (longitude is None):
            raise ValidationError({latitude_key: [f"{name} latitude and longitude must both be provided or both be omitted"]})

race_bp = Blueprint("race", __name__)
race_bp.register_blueprint(checkpoints_bp, url_prefix='/<int:race_id>/checkpoints')
race_bp.register_blueprint(tasks_bp, url_prefix='/<int:race_id>/tasks')
race_bp.register_blueprint(race_categories_bp, url_prefix='/<int:race_id>/categories')
race_bp.register_blueprint(race_visits_bp, url_prefix='/<int:race_id>')
race_bp.register_blueprint(race_results_bp, url_prefix='/<int:race_id>')
race_bp.register_blueprint(race_statistics_bp, url_prefix='/<int:race_id>')
race_bp.register_blueprint(race_team_paths_bp, url_prefix='/<int:race_id>')
race_bp.register_blueprint(race_positions_bp, url_prefix='/<int:race_id>')
race_bp.register_blueprint(race_registration_bp, url_prefix='/registration')
race_bp.register_blueprint(team_payment_bp, url_prefix='/<int:race_id>')

# tested by test_races.py -> test_get_all_races
@race_bp.route("/", methods=["GET"])
def get_all_races():
    """
    Get all races.
    ---
    tags:
      - Races
    parameters:
      - in: query
        name: lang
        schema:
          type: string
        required: false
        description: Optional language code for translated fields
    responses:
      200:
        description: A list of all races
        content:
          application/json:
            schema:
              type: array
              items:
                $ref: '#/components/schemas/RaceObject'
    """
    races = Race.query.all()
    language = request.args.get("lang")

    result = []
    for race in races:
        name = race.name
        description = race.description
        race_greeting = race.race_greeting
        places = None

        if language:
            if language in (race.supported_languages or []):
                translation = RaceTranslation.query.filter_by(
                    race_id=race.id,
                    language=language,
                ).first()
                if translation:
                    name = translation.name
                    description = translation.description
                    if translation.race_greeting is not None:
                        race_greeting = translation.race_greeting
                    places = translated_place_names(race, translation)
            else:
                logger.warning("Race %s requested with unsupported language %s, using default", race.id, language)

        result.append(serialize_race(race, name=name, description=description, race_greeting=race_greeting, places=places))

    return jsonify(result)

# tested by test_races.py -> test_get_single_race
@race_bp.route("/<int:race_id>/", methods=["GET"])
def get_single_race(race_id):
    """
    Get a single race.
    ---
    tags:
      - Races
    parameters:
      - in: path
        name: race_id
        schema:
          type: integer
        required: true
        description: ID of the race
      - in: query
        name: lang
        schema:
          type: string
        required: false
        description: Optional language code for translated fields
    responses:
      200:
        description: Details of a specific race.
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/RaceObject'
      404:
        description: Race not found
    """
    race = Race.query.filter_by(id=race_id).first_or_404()
    language = request.args.get("lang")
    name = race.name
    description = race.description
    race_greeting = race.race_greeting
    places = None
    if language:
        if language not in (race.supported_languages or []):
            logger.warning("Race %s requested with unsupported language %s, using default", race_id, language)
        else:
            translation = RaceTranslation.query.filter_by(
                race_id=race_id,
                language=language,
            ).first()
            if translation:
                name = translation.name
                description = translation.description
                if translation.race_greeting is not None:
                    race_greeting = translation.race_greeting
                places = translated_place_names(race, translation)
    return jsonify(serialize_race(race, name=name, description=description, race_greeting=race_greeting, places=places)), 200

# add race
# tested by test_races.py -> test_create_race
@race_bp.route('/', methods=['POST'])
@admin_required()
def create_race():
    """
    Create race, requires admin privileges.
    ---
    tags:
      - Races
    requestBody:
      required: true
      content:
        application/json:
          schema:
            type: object
            properties:
              name:
                type: string
                description: The name of the race
                example: "City Adventure"
              description:
                type: string
                description: A description of the race
                example: "A fun city-wide race."
    security:
      - BearerAuth: []
    responses:
      201:
        description: Created race
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/RaceObject'
    """
    raw_data = request.get_json(silent=True) or {}
    data = RaceCreateSchema().load(raw_data)

    mode = data.get('time_constraint_mode', 'fixed')
    start_showing_checkpoints_at = parse_datetime(data['start_showing_checkpoints_at']) if data.get('start_showing_checkpoints_at') else None
    end_showing_checkpoints_at = parse_datetime(data['end_showing_checkpoints_at']) if data.get('end_showing_checkpoints_at') else None
    start_logging_at = parse_datetime(data['start_logging_at']) if data.get('start_logging_at') else None
    end_logging_at = parse_datetime(data['end_logging_at']) if data.get('end_logging_at') else None

    if mode == 'fixed':
        if not all([start_showing_checkpoints_at, end_showing_checkpoints_at, start_logging_at, end_logging_at]):
            raise ValidationError({"time_constraint_mode": ["Fixed mode requires all four absolute window timestamps"]})
    else:
        now = utc_now()
        start_show_offset = data.get('start_showing_offset_seconds')
        end_show_offset = data.get('end_showing_offset_seconds')
        start_log_offset = data.get('start_logging_offset_seconds')
        end_log_offset = data.get('end_logging_offset_seconds')

        if start_showing_checkpoints_at is None:
            start_showing_checkpoints_at = now + timedelta(seconds=int(start_show_offset or 0))
        if end_showing_checkpoints_at is None:
            end_showing_checkpoints_at = now + timedelta(seconds=int(end_show_offset or start_show_offset or 0))
        if start_logging_at is None:
            start_logging_at = now + timedelta(seconds=int(start_log_offset or 0))
        if end_logging_at is None:
            end_logging_at = now + timedelta(seconds=int(end_log_offset or start_log_offset or 0))

    validate_race_location_state(data)
    # Currency and prices left out of the request take the Race model defaults.
    pricing = {
        field: data[field]
        for field in (
            "registration_currency",
            "registration_team_amount_cents",
            "registration_individual_amount_cents",
            "registration_driver_amount_cents",
            "registration_codriver_amount_cents",
        )
        if field in data
    }
    new_race = Race(name=data['name'],
                    description=data['description'],
                    race_greeting=data.get('race_greeting'),
                    contact_email=data.get('contact_email') or None,
                    contact_note=data.get('contact_note') or None,
                    finish_description=data.get('finish_description'),
                    finish_latitude=data.get('finish_latitude'),
                    finish_longitude=data.get('finish_longitude'),
                    bivak_1_name=data.get('bivak_1_name'),
                    bivak_1_latitude=data.get('bivak_1_latitude'),
                    bivak_1_longitude=data.get('bivak_1_longitude'),
                    bivak_2_name=data.get('bivak_2_name'),
                    bivak_2_latitude=data.get('bivak_2_latitude'),
                    bivak_2_longitude=data.get('bivak_2_longitude'),
                    start_showing_checkpoints_at=start_showing_checkpoints_at,
                    end_showing_checkpoints_at=end_showing_checkpoints_at,
                    start_logging_at=start_logging_at,
                    end_logging_at=end_logging_at,
                    time_constraint_mode=mode,
                    start_showing_offset_seconds=data.get('start_showing_offset_seconds'),
                    end_showing_offset_seconds=data.get('end_showing_offset_seconds'),
                    start_logging_offset_seconds=data.get('start_logging_offset_seconds'),
                    end_logging_offset_seconds=data.get('end_logging_offset_seconds'),
                    registration_slug=data.get("registration_slug"),
                    registration_enabled=data.get("registration_enabled", False),
                    min_team_size=data.get("min_team_size", 1),
                    max_team_size=data.get("max_team_size", 2),
                    allow_team_registration=data.get("allow_team_registration", True),
                    allow_individual_registration=data.get("allow_individual_registration", False),
                    registration_pricing_strategy=data.get("registration_pricing_strategy", "team_flat"),
                    supported_languages=data.get("supported_languages", list(SUPPORTED_LANGUAGES)),
                    default_language=data.get("default_language", DEFAULT_LANGUAGE),
                    **pricing)
    db.session.add(new_race)
    db.session.commit()
    logger.info("New race created: %s (ID: %s)", new_race.name, new_race.id)
    return jsonify(serialize_race(new_race)), 201

# tested by test_races.py -> test_update_race
@race_bp.route('/<int:race_id>/', methods=['PUT'])
@admin_required()
def update_race(race_id):
    """
    Update a race (admin only).
    Accepts partial payload; only provided fields are updated.
    ---
    tags:
      - Races
    security:
      - bearerAuth: []
    parameters:
      - in: path
        name: race_id
        schema:
          type: integer
        required: true
        description: ID of the race
    requestBody:
      required: true
      content:
        application/json:
          schema:
            type: object
            properties:
              name:
                type: string
              description:
                type: string
              race_greeting:
                type: string
              contact_email:
                type: string
                description: Shown in the registration email
              contact_note:
                type: string
                description: Extra contact line in the registration email
              start_showing_checkpoints_at:
                type: string
                format: date-time
              end_showing_checkpoints_at:
                type: string
                format: date-time
              start_logging_at:
                type: string
                format: date-time
              end_logging_at:
                type: string
                format: date-time
              registration_slug:
                type: string
              registration_enabled:
                type: boolean
              min_team_size:
                type: integer
              max_team_size:
                type: integer
              allow_team_registration:
                type: boolean
              allow_individual_registration:
                type: boolean
              registration_currency:
                type: string
              registration_pricing_strategy:
                type: string
              registration_team_amount_cents:
                type: integer
              registration_individual_amount_cents:
                type: integer
              registration_driver_amount_cents:
                type: integer
              registration_codriver_amount_cents:
                type: integer
              supported_languages:
                type: array
                items:
                  type: string
              default_language:
                type: string
    responses:
      200:
        description: Race updated successfully
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/RaceObject'
      400:
        description: Validation failed
      401:
        description: Unauthorized
      403:
        description: Forbidden - admin access required
      404:
        description: Race not found
    """
    raw_data = request.get_json(silent=True) or {}
    data = RaceUpdateSchema().load(raw_data, partial=True)
    race = Race.query.filter_by(id=race_id).first_or_404()

    if "supported_languages" in data or "default_language" in data:
        supported = data.get("supported_languages", race.supported_languages or list(SUPPORTED_LANGUAGES))
        default = data.get("default_language", race.default_language or DEFAULT_LANGUAGE)
        if default not in supported:
            raise ValidationError({"default_language": ["default_language must be in supported_languages"]})

    min_team_size = data.get("min_team_size", race.min_team_size)
    max_team_size = data.get("max_team_size", race.max_team_size)
    if min_team_size > max_team_size:
        raise ValidationError({"min_team_size": ["min_team_size must be <= max_team_size"]})

    allow_team_registration = data.get("allow_team_registration", race.allow_team_registration)
    allow_individual_registration = data.get("allow_individual_registration", race.allow_individual_registration)
    if allow_team_registration == allow_individual_registration:
        raise ValidationError({"allow_team_registration": ["Exactly one registration mode must be enabled"]})

    registration_enabled = data.get("registration_enabled", race.registration_enabled)
    registration_slug = data.get("registration_slug", race.registration_slug)
    if registration_enabled and not registration_slug:
        raise ValidationError({"registration_slug": ["registration_slug is required when registration_enabled is true"]})

    validate_race_location_state(data, race=race)

    # simple scalar fields
    if 'name' in data:
        race.name = data.get('name')
    if 'description' in data:
        race.description = data.get('description')
    if 'race_greeting' in data:
        race.race_greeting = data.get('race_greeting')
    for field in ('contact_email', 'contact_note'):
        if field in data:
            setattr(race, field, data.get(field) or None)
    for field in RACE_LOCATION_FIELDS:
        if field in data:
            setattr(race, field, data.get(field))
    if 'supported_languages' in data:
        race.supported_languages = data.get('supported_languages')
    if 'default_language' in data:
        race.default_language = data.get('default_language')
    if 'registration_slug' in data:
        race.registration_slug = data.get('registration_slug')
    if 'registration_enabled' in data:
        race.registration_enabled = data.get('registration_enabled')
    if 'min_team_size' in data:
        race.min_team_size = data.get('min_team_size')
    if 'max_team_size' in data:
        race.max_team_size = data.get('max_team_size')
    if 'allow_team_registration' in data:
        race.allow_team_registration = data.get('allow_team_registration')
    if 'allow_individual_registration' in data:
        race.allow_individual_registration = data.get('allow_individual_registration')
    if 'registration_currency' in data:
        race.registration_currency = data.get('registration_currency')
    if 'registration_pricing_strategy' in data:
        race.registration_pricing_strategy = data.get('registration_pricing_strategy')
    if 'registration_team_amount_cents' in data:
        race.registration_team_amount_cents = data.get('registration_team_amount_cents')
    if 'registration_individual_amount_cents' in data:
        race.registration_individual_amount_cents = data.get('registration_individual_amount_cents')
    if 'registration_driver_amount_cents' in data:
        race.registration_driver_amount_cents = data.get('registration_driver_amount_cents')
    if 'registration_codriver_amount_cents' in data:
        race.registration_codriver_amount_cents = data.get('registration_codriver_amount_cents')
    if 'time_constraint_mode' in data:
        race.time_constraint_mode = data.get('time_constraint_mode')
    if 'start_showing_offset_seconds' in data:
        race.start_showing_offset_seconds = data.get('start_showing_offset_seconds')
    if 'end_showing_offset_seconds' in data:
        race.end_showing_offset_seconds = data.get('end_showing_offset_seconds')
    if 'start_logging_offset_seconds' in data:
        race.start_logging_offset_seconds = data.get('start_logging_offset_seconds')
    if 'end_logging_offset_seconds' in data:
        race.end_logging_offset_seconds = data.get('end_logging_offset_seconds')

    # datetime fields (accept several possible keys but prefer explicit *_at keys)
    if 'start_showing_checkpoints_at' in data:
        race.start_showing_checkpoints_at = parse_datetime(data.get('start_showing_checkpoints_at'))
    elif 'start_showing_checkpoints' in data:
        race.start_showing_checkpoints_at = parse_datetime(data.get('start_showing_checkpoints'))

    if 'end_showing_checkpoints_at' in data:
        race.end_showing_checkpoints_at = parse_datetime(data.get('end_showing_checkpoints_at'))
    elif 'end_showing_checkpoints' in data:
        race.end_showing_checkpoints_at = parse_datetime(data.get('end_showing_checkpoints'))

    if 'start_logging_at' in data:
        race.start_logging_at = parse_datetime(data.get('start_logging_at'))
    elif 'start_logging' in data:
        race.start_logging_at = parse_datetime(data.get('start_logging'))

    if 'end_logging_at' in data:
        race.end_logging_at = parse_datetime(data.get('end_logging_at'))
    elif 'end_logging' in data:
        race.end_logging_at = parse_datetime(data.get('end_logging'))

    db.session.add(race)
    db.session.commit()
    logger.info("Race %s updated: %s", race_id, race.name)
    return jsonify(serialize_race(race)), 200



# delete race
# tested by test_races.py -> test_create_race
@race_bp.route('/<int:race_id>/', methods=['DELETE'])
@admin_required()
def delete_race(race_id):
    """
    Delete a race by its ID.
    Only possible if the race has no checkpoints, teams, or visits associated.
    ---
    tags:
      - Races
    parameters:
      - in: path
        name: race_id
        schema:
          type: integer
        required: true
        description: ID of the race to delete
    security:
      - BearerAuth: []
    responses:
      200:
        description: Race deleted successfully
        content:
          application/json:
            schema:
              type: object
              properties:
                message:
                  type: string
                  example: Race deleted successfully
      400:
        description: Cannot delete the race due to existing checkpoints, teams, or visits
        content:
          application/json:
            schema:
              type: object
              properties:
                message:
                  type: string
                  example: Cannot delete the race, it has checkpoints associated with it.
      404:
        description: Race not found
        content:
          application/json:
            schema:
              type: object
              properties:
                message:
                  type: string
                  example: Race not found
    """
    race = Race.query.filter_by(id=race_id).first_or_404()
    if race:
        if race.checkpoints:
            logger.error("Cannot delete race %s: has %s checkpoints", race_id, len(race.checkpoints))
            return jsonify({"message": "Cannot delete the race, it has checkpoints associated with it."}), 400
        if race.registrations:
            logger.error("Cannot delete race %s: has %s registrations", race_id, len(race.registrations))
            return jsonify({"message": "Cannot delete the race, it has registrations associated with it."}), 400
        if race.tasks:
            logger.error("Cannot delete race %s: has %s tasks", race_id, len(race.tasks))
            return jsonify({"message": "Cannot delete the race, it has tasks associated with it."}), 400

        checkpoint_logs = CheckpointLog.query.filter_by(race_id=race_id).all()
        if checkpoint_logs:
            logger.error("Cannot delete race %s: has %s checkpoint visits", race_id, len(checkpoint_logs))
            return jsonify({"message": "Cannot delete the race, it has visits associated with it."}), 400

        task_logs = TaskLog.query.filter_by(race_id=race_id).all()
        if task_logs:
            logger.error("Cannot delete race %s: has %s task completions", race_id, len(task_logs))
            return jsonify({"message": "Cannot delete the race, it has task completions associated with it."}), 400

        db.session.delete(race)
        db.session.commit()
        logger.info("Race %s (%s) deleted successfully", race_id, race.name)
        return jsonify({"message": "Race deleted successfully"}), 200


#
# Race Translations
#

@race_bp.route('/<int:race_id>/translations/', methods=['GET'])
@admin_required()
def get_race_translations(race_id):
    """
    Get all translations for a race (admin only).
    ---
    tags:
      - Races
    parameters:
      - in: path
        name: race_id
        schema:
          type: integer
        required: true
        description: ID of the race
    security:
      - BearerAuth: []
    responses:
      200:
        description: List of race translations
        content:
          application/json:
            schema:
              type: array
              items:
                type: object
                properties:
                  id:
                    type: integer
                  language:
                    type: string
                  name:
                    type: string
                  description:
                    type: string
                  race_greeting:
                    type: string
    """
    race = Race.query.filter_by(id=race_id).first_or_404()
    logger.info("Retrieved %s race translations for race %s", len(race.translations), race_id)
    return jsonify([serialize_race_translation(translation) for translation in race.translations]), 200


@race_bp.route('/<int:race_id>/translations/', methods=['POST'])
@admin_required()
def create_race_translation(race_id):
    """
    Create a translation for a race (admin only).
    ---
    tags:
      - Races
    parameters:
      - in: path
        name: race_id
        schema:
          type: integer
        required: true
        description: ID of the race
    security:
      - BearerAuth: []
    requestBody:
      required: true
      content:
        application/json:
          schema:
            type: object
            properties:
              language:
                type: string
              name:
                type: string
              description:
                type: string
              race_greeting:
                type: string
              contact_note:
                type: string
            required:
              - language
              - name
    responses:
      201:
        description: Translation created
      400:
        description: Language not supported by race
      409:
        description: Translation already exists
    """
    race = Race.query.filter_by(id=race_id).first_or_404()
    data = request.get_json(silent=True) or {}
    validated = RaceTranslationCreateSchema().load(data)
    if validated["language"] not in (race.supported_languages or []):
        logger.warning(
            "Race translation create rejected for race %s: language %s not supported",
            race_id,
            validated["language"]
        )
        return jsonify({"errors": {"language": ["Language not supported by race"]}}), 400

    existing = RaceTranslation.query.filter_by(
        race_id=race_id,
        language=validated["language"],
    ).first()
    if existing:
        logger.warning("Race translation already exists for race %s language %s", race_id, validated["language"])
        return jsonify({"message": "Translation already exists"}), 409

    translation = RaceTranslation(
        race_id=race_id,
        language=validated["language"],
        name=validated["name"],
        description=validated.get("description"),
        race_greeting=validated.get("race_greeting"),
        contact_note=validated.get("contact_note") or None,
        **{field: (validated.get(field) or None) for field in RACE_PLACE_NAME_FIELDS},
    )
    db.session.add(translation)
    db.session.commit()
    logger.info("Race translation created for race %s language %s", race_id, translation.language)
    return jsonify(serialize_race_translation(translation)), 201


@race_bp.route('/<int:race_id>/translations/<string:language>/', methods=['PUT'])
@admin_required()
def update_race_translation(race_id, language):
    """
    Update a translation for a race (admin only).
    ---
    tags:
      - Races
    parameters:
      - in: path
        name: race_id
        schema:
          type: integer
        required: true
        description: ID of the race
      - in: path
        name: language
        schema:
          type: string
        required: true
        description: Translation language code
    security:
      - BearerAuth: []
    requestBody:
      required: true
      content:
        application/json:
          schema:
            type: object
            properties:
              name:
                type: string
              description:
                type: string
              race_greeting:
                type: string
              contact_note:
                type: string
    responses:
      200:
        description: Translation updated
      400:
        description: Language not supported by race
      404:
        description: Translation not found
    """
    race = Race.query.filter_by(id=race_id).first_or_404()
    if language not in (race.supported_languages or []):
        logger.warning(
            "Race translation update rejected for race %s: language %s not supported",
            race_id,
            language,
        )
        return jsonify({"errors": {"language": ["Language not supported by race"]}}), 400

    translation = RaceTranslation.query.filter_by(
        race_id=race_id,
        language=language,
    ).first()
    if not translation:
        logger.warning("Race translation not found for race %s language %s", race_id, language)
        return jsonify({"message": "Translation not found"}), 404

    data = request.get_json(silent=True) or {}
    validated = RaceTranslationUpdateSchema().load(data, partial=True)
    if "name" in validated:
        translation.name = validated["name"]
    if "description" in validated:
        translation.description = validated["description"]
    if "race_greeting" in validated:
        translation.race_greeting = validated["race_greeting"]
    if "contact_note" in validated:
        # Empty means "use the race's own note".
        translation.contact_note = validated["contact_note"] or None
    for field in RACE_PLACE_NAME_FIELDS:
        if field in validated:
            # Empty means "use the race's own name".
            setattr(translation, field, validated[field] or None)

    db.session.commit()
    logger.info("Race translation updated for race %s language %s", race_id, language)
    return jsonify(serialize_race_translation(translation)), 200


@race_bp.route('/<int:race_id>/translations/<string:language>/', methods=['DELETE'])
@admin_required()
def delete_race_translation(race_id, language):
    """
    Delete a translation for a race (admin only).
    ---
    tags:
      - Races
    parameters:
      - in: path
        name: race_id
        schema:
          type: integer
        required: true
        description: ID of the race
      - in: path
        name: language
        schema:
          type: string
        required: true
        description: Translation language code
    security:
      - BearerAuth: []
    responses:
      200:
        description: Translation deleted
      404:
        description: Translation not found
    """
    translation = RaceTranslation.query.filter_by(
        race_id=race_id,
        language=language,
    ).first_or_404()
    db.session.delete(translation)
    db.session.commit()
    logger.info("Race translation deleted for race %s language %s", race_id, language)
    return jsonify({"message": "Translation deleted."}), 200



