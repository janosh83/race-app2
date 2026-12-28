from app import db
from app.constants import SUPPORTED_LANGUAGES, DEFAULT_LANGUAGE
from werkzeug.security import generate_password_hash, check_password_hash

team_members = db.Table(
    'team_members',
    db.Column('user_id', db.Integer, db.ForeignKey('user.id'), primary_key=True),
    db.Column('team_id', db.Integer, db.ForeignKey('team.id'), primary_key=True)
)

race_categories_in_race = db.Table(
    'race_racecategories',
    db.Column('race_id', db.Integer, db.ForeignKey('race.id'), primary_key=True),
    db.Column('race_category_id', db.Integer, db.ForeignKey('race_category.id'), primary_key=True)
)

class Race(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    finish_description = db.Column(db.String(255), nullable=True)
    finish_latitude = db.Column(db.Float, nullable=True)
    finish_longitude = db.Column(db.Float, nullable=True)
    bivak_1_name = db.Column(db.String(100), nullable=True)
    bivak_1_latitude = db.Column(db.Float, nullable=True)
    bivak_1_longitude = db.Column(db.Float, nullable=True)
    bivak_2_name = db.Column(db.String(100), nullable=True)
    bivak_2_latitude = db.Column(db.Float, nullable=True)
    bivak_2_longitude = db.Column(db.Float, nullable=True)
    supported_languages = db.Column(db.JSON, nullable=False, default=lambda: list(SUPPORTED_LANGUAGES))
    default_language = db.Column(db.String(5), nullable=False, default=DEFAULT_LANGUAGE)
    race_greeting = db.Column(db.String(255), nullable=True)
    # Shown in the registration email; empty contact_email falls back to SUPPORT_EMAIL.
    contact_email = db.Column(db.String(255), nullable=True)
    contact_note = db.Column(db.String(255), nullable=True)
    translations = db.relationship('RaceTranslation', backref='race', cascade="all, delete-orphan", lazy=True)
    checkpoints = db.relationship('Checkpoint', backref='race', cascade="all, delete-orphan", lazy=True)
    tasks = db.relationship('Task', backref='race', cascade="all, delete-orphan", lazy=True)
    registrations = db.relationship('Registration', backref='race', cascade="all, delete-orphan", lazy=True)
    positions = db.relationship('TeamPosition', cascade="all, delete-orphan", lazy=True)
    categories = db.relationship('RaceCategory', secondary=race_categories_in_race, back_populates='races')
    start_showing_checkpoints_at = db.Column(db.DateTime, nullable=False)
    end_showing_checkpoints_at = db.Column(db.DateTime, nullable=False)
    start_logging_at = db.Column(db.DateTime, nullable=False)
    end_logging_at = db.Column(db.DateTime, nullable=False)
    time_constraint_mode = db.Column(db.String(32), nullable=False, default='fixed')
    start_showing_offset_seconds = db.Column(db.Integer, nullable=True)
    end_showing_offset_seconds = db.Column(db.Integer, nullable=True)
    start_logging_offset_seconds = db.Column(db.Integer, nullable=True)
    end_logging_offset_seconds = db.Column(db.Integer, nullable=True)
    registration_slug = db.Column(db.String(120), unique=True, nullable=True)
    registration_enabled = db.Column(db.Boolean, nullable=False, default=False)
    min_team_size = db.Column(db.Integer, nullable=False, default=1)
    max_team_size = db.Column(db.Integer, nullable=False, default=2)
    allow_team_registration = db.Column(db.Boolean, nullable=False, default=True)
    allow_individual_registration = db.Column(db.Boolean, nullable=False, default=False)
    registration_currency = db.Column(db.String(3), nullable=False, default='czk')
    registration_pricing_strategy = db.Column(db.String(32), nullable=False, default='team_flat')
    # Prices in the currency's minor unit (cents, haléře), as Stripe charges them.
    registration_team_amount_cents = db.Column(db.Integer, nullable=False, default=5000)
    registration_individual_amount_cents = db.Column(db.Integer, nullable=False, default=2500)
    registration_driver_amount_cents = db.Column(db.Integer, nullable=False, default=2500)
    registration_codriver_amount_cents = db.Column(db.Integer, nullable=False, default=1500)


class RaceTranslation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    race_id = db.Column(db.Integer, db.ForeignKey('race.id'), nullable=False)
    language = db.Column(db.String(5), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    race_greeting = db.Column(db.String(255), nullable=True)
    # Empty means "use the race's own contact note".
    contact_note = db.Column(db.String(255), nullable=True)
    # Map place names; empty means "use the race's own name".
    finish_description = db.Column(db.String(255), nullable=True)
    bivak_1_name = db.Column(db.String(100), nullable=True)
    bivak_2_name = db.Column(db.String(100), nullable=True)

    __table_args__ = (
        db.UniqueConstraint('race_id', 'language', name='uq_race_translation_language'),
    )

class Registration(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    race_id = db.Column(db.Integer, db.ForeignKey('race.id'), nullable=False)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False)
    race_category_id = db.Column(db.Integer, db.ForeignKey('race_category.id'), nullable=False)
    start_showing_checkpoints_at = db.Column(db.DateTime, nullable=True)
    end_showing_checkpoints_at = db.Column(db.DateTime, nullable=True)
    start_logging_at = db.Column(db.DateTime, nullable=True)
    end_logging_at = db.Column(db.DateTime, nullable=True)
    email_sent = db.Column(db.Boolean, default=False, nullable=False)
    disqualified = db.Column(db.Boolean, default=False, nullable=False)
    payment_confirmed = db.Column(db.Boolean, default=False, nullable=False)
    payment_confirmed_at = db.Column(db.DateTime, nullable=True)
    stripe_session_id = db.Column(db.String(255), nullable=True, unique=True)
    payment_attempts = db.relationship('RegistrationPaymentAttempt', backref='registration', cascade="all, delete-orphan", lazy=True)
    email_logs = db.relationship('RegistrationEmailLog', backref='registration', cascade="all, delete-orphan", lazy=True)

    __table_args__ = (
        db.UniqueConstraint('race_id', 'team_id', name='uq_race_team'),
    )


class RegistrationPaymentAttempt(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    registration_id = db.Column(db.Integer, db.ForeignKey('registration.id'), nullable=False)
    stripe_session_id = db.Column(db.String(255), nullable=False, unique=True)
    payment_type = db.Column(db.String(16), nullable=False)  # team|driver|codriver
    status = db.Column(db.String(16), nullable=False, default='pending')  # pending|confirmed|failed
    amount_cents = db.Column(db.Integer, nullable=True)
    currency = db.Column(db.String(3), nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)
    confirmed_at = db.Column(db.DateTime, nullable=True)


class RegistrationEmailLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    registration_id = db.Column(db.Integer, db.ForeignKey('registration.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    email_address = db.Column(db.String(128), nullable=False)
    template_type = db.Column(db.String(64), nullable=False)
    provider = db.Column(db.String(32), nullable=False, default='smtp')
    provider_message_id = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(32), nullable=False, default='pending')
    error_message = db.Column(db.Text, nullable=True)
    attempt_count = db.Column(db.Integer, nullable=False, default=1)
    first_attempted_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)
    last_attempted_at = db.Column(db.DateTime, nullable=True)
    delivered_at = db.Column(db.DateTime, nullable=True)
    opened_at = db.Column(db.DateTime, nullable=True)
    bounced_at = db.Column(db.DateTime, nullable=True)
    blocked_at = db.Column(db.DateTime, nullable=True)
    provider_event_payload = db.Column(db.JSON, nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)
    updated_at = db.Column(db.DateTime, server_default=db.func.now(), onupdate=db.func.now(), nullable=False)

    __table_args__ = (
        db.Index('ix_registration_email_log_registration_id', 'registration_id'),
        db.Index('ix_registration_email_log_status', 'status'),
        db.Index('ix_registration_email_log_email_address', 'email_address'),
        db.Index('ix_registration_email_log_provider_message_id', 'provider_message_id'),
    )

class RaceCategory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)
    description = db.Column(db.Text)
    translations = db.relationship('RaceCategoryTranslation', backref='race_category', cascade="all, delete-orphan", lazy=True)
    races = db.relationship('Race', secondary=race_categories_in_race, back_populates='categories')


class RaceCategoryTranslation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    race_category_id = db.Column(db.Integer, db.ForeignKey('race_category.id'), nullable=False)
    language = db.Column(db.String(5), nullable=False)
    name = db.Column(db.String(50), nullable=False)
    description = db.Column(db.Text)

    __table_args__ = (
        db.UniqueConstraint('race_category_id', 'language', name='uq_race_category_translation_language'),
    )

class Checkpoint(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    numOfPoints = db.Column(db.Integer, default=1)
    race_id = db.Column(db.Integer, db.ForeignKey('race.id'), nullable=False)
    translations = db.relationship('CheckpointTranslation', backref='checkpoint', cascade="all, delete-orphan", lazy=True)
    favourites = db.relationship('FavouriteCheckpoint', backref='checkpoint', cascade="all, delete-orphan", lazy=True)

class Task(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    numOfPoints = db.Column(db.Integer, default=1)
    race_id = db.Column(db.Integer, db.ForeignKey('race.id'), nullable=False)
    translations = db.relationship('TaskTranslation', backref='task', cascade="all, delete-orphan", lazy=True)


class CheckpointTranslation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    checkpoint_id = db.Column(db.Integer, db.ForeignKey('checkpoint.id'), nullable=False)
    language = db.Column(db.String(5), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)

    __table_args__ = (
        db.UniqueConstraint('checkpoint_id', 'language', name='uq_checkpoint_translation_language'),
    )


class TaskTranslation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('task.id'), nullable=False)
    language = db.Column(db.String(5), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)

    __table_args__ = (
        db.UniqueConstraint('task_id', 'language', name='uq_task_translation_language'),
    )

class CheckpointLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    checkpoint_id = db.Column(db.Integer, db.ForeignKey('checkpoint.id'), nullable=False)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False)
    race_id = db.Column(db.Integer, db.ForeignKey('race.id'), nullable=False)
    image_id = db.Column(db.Integer, db.ForeignKey('image.id'), nullable=True)
    image_latitude = db.Column(db.Float, nullable=True)
    image_longitude = db.Column(db.Float, nullable=True)
    image_distance_km = db.Column(db.Float, nullable=True)
    user_latitude = db.Column(db.Float, nullable=True)
    user_longitude = db.Column(db.Float, nullable=True)
    user_distance_km = db.Column(db.Float, nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now())

    __table_args__ = (
        db.UniqueConstraint('checkpoint_id', 'team_id', 'race_id', name='uq_checkpoint_team_race'),
        db.Index('ix_checkpoint_log_race_team', 'race_id', 'team_id'),
    )

class FavouriteCheckpoint(db.Model):
    """A checkpoint a team marked as favourite while planning the race."""
    id = db.Column(db.Integer, primary_key=True)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id', ondelete='CASCADE'), nullable=False)
    checkpoint_id = db.Column(db.Integer, db.ForeignKey('checkpoint.id', ondelete='CASCADE'), nullable=False, index=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)

    __table_args__ = (
        db.UniqueConstraint('team_id', 'checkpoint_id', name='uq_favourite_checkpoint_team'),
    )

class TaskLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('task.id'), nullable=False)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False)
    race_id = db.Column(db.Integer, db.ForeignKey('race.id'), nullable=False)
    image_id = db.Column(db.Integer, db.ForeignKey('image.id'), nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now())

    __table_args__ = (
        db.UniqueConstraint('task_id', 'team_id', 'race_id', name='uq_task_team_race'),
        db.Index('ix_task_log_race_team', 'race_id', 'team_id'),
    )

class TeamPosition(db.Model):
    """A GPS fix reported by a team member's device while the race logging
    window is open. All members' fixes, ordered by recorded_at, form the team's trail."""
    id = db.Column(db.Integer, primary_key=True)
    race_id = db.Column(db.Integer, db.ForeignKey('race.id', ondelete='CASCADE'), nullable=False)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id', ondelete='CASCADE'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    accuracy_m = db.Column(db.Float, nullable=True)
    recorded_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)

    __table_args__ = (
        db.Index('ix_team_position_race_team_recorded', 'race_id', 'team_id', 'recorded_at'),
        db.Index('ix_team_position_user_race_created', 'user_id', 'race_id', 'created_at'),
    )

class Image(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(256), nullable=False)

class Team(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    members = db.relationship('User', secondary=team_members, back_populates='teams')
    registrations = db.relationship('Registration', backref='team', cascade="all, delete-orphan", lazy=True)
    favourite_checkpoints = db.relationship('FavouriteCheckpoint', cascade="all, delete-orphan", lazy=True)
    positions = db.relationship('TeamPosition', cascade="all, delete-orphan", lazy=True)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(128), nullable=False)
    email = db.Column(db.String(128), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    is_administrator = db.Column(db.Boolean, default=False)
    preferred_language = db.Column(db.String(5), nullable=True)
    reset_token = db.Column(db.String(100), nullable=True, unique=True)
    reset_token_expiry = db.Column(db.DateTime, nullable=True)
    teams = db.relationship('Team', secondary=team_members, back_populates='members')
    refresh_sessions = db.relationship('RefreshSession', backref='user', cascade="all, delete-orphan", lazy=True)
    positions = db.relationship('TeamPosition', cascade="all, delete-orphan", lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def set_reset_token(self, token, expiry):
        self.reset_token = token
        self.reset_token_expiry = expiry

    def clear_reset_token(self):
        self.reset_token = None
        self.reset_token_expiry = None

    def revoke_refresh_sessions(self):
        """Log the user out everywhere, e.g. after a password change."""
        self.refresh_sessions.clear()  # delete-orphan cascade deletes the rows

class RefreshSession(db.Model):
    """One logged-in browser/device. The refresh token carries the session id
    ("sid") and the JTI of its current rotation ("refresh_jti"). The previous
    JTI stays valid for a short grace period so a refresh whose response was
    lost, or two tabs refreshing at once, doesn't log the user out."""
    id = db.Column(db.String(36), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    current_jti = db.Column(db.String(64), nullable=False)
    previous_jti = db.Column(db.String(64), nullable=True)
    rotated_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)