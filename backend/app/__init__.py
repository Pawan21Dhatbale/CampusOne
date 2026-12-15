"""SmartAttend Flask Application Factory."""
import os
from flask import Flask, jsonify
from sqlalchemy import inspect, text
from app.config import config_by_name
from app.extensions import db, migrate, jwt, bcrypt, cors
from app.models.user import User
from app.models.system import TokenBlocklist
from app.utils.response import error_response, success_response


def create_app(config_name=None):
    """Factory creating and configuring the Flask application instance."""
    if config_name is None:
        config_name = os.getenv("FLASK_ENV", "development")

    app = Flask(__name__)
    app.config.from_object(config_by_name.get(config_name, config_by_name["default"]))

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    bcrypt.init_app(app)

    _ensure_swap_schema_columns(app)

    # Configure CORS for configured origins
    cors.init_app(
        app,
        resources={r"/api/*": {"origins": app.config.get("CORS_ORIGINS", "*")}},
        supports_credentials=True,
    )

    # ==========================
    # JWT Callbacks & Handlers
    # ==========================

    @jwt.user_identity_loader
    def user_identity_lookup(user_id):
        return str(user_id)

    @jwt.user_lookup_loader
    def user_lookup_callback(_jwt_header, jwt_data):
        identity = jwt_data["sub"]
        return User.query.get(int(identity))

    @jwt.token_in_blocklist_loader
    def check_if_token_revoked(_jwt_header, jwt_payload):
        jti = jwt_payload["jti"]
        token = TokenBlocklist.query.filter_by(jti=jti).first()
        return token is not None

    @jwt.expired_token_loader
    def expired_token_callback(_jwt_header, _jwt_payload):
        return error_response(
            message="Your session has expired. Please log in again.",
            error_code="TOKEN_EXPIRED",
            status_code=401,
        )

    @jwt.invalid_token_loader
    def invalid_token_callback(error_string):
        return error_response(
            message=f"Invalid security token: {error_string}",
            error_code="TOKEN_INVALID",
            status_code=401,
        )

    @jwt.unauthorized_loader
    def missing_token_callback(error_string):
        return error_response(
            message="Authorization token missing or malformed.",
            error_code="AUTHORIZATION_REQUIRED",
            status_code=401,
        )

    @jwt.revoked_token_loader
    def revoked_token_callback(_jwt_header, _jwt_payload):
        return error_response(
            message="This security token has been revoked.",
            error_code="TOKEN_REVOKED",
            status_code=401,
        )

    # ==========================
    # Register API Blueprints
    # ==========================
    from app.routes.auth_routes import auth_bp
    from app.routes.admin_routes import admin_bp
    from app.routes.faculty_routes import faculty_bp
    from app.routes.student_routes import student_bp
    from app.routes.parent_routes import parent_bp
    from app.routes.notification_routes import notification_bp

    app.register_blueprint(auth_bp, url_prefix="/api/v1/auth")
    app.register_blueprint(admin_bp, url_prefix="/api/v1/admin")
    app.register_blueprint(faculty_bp, url_prefix="/api/v1/faculty")
    app.register_blueprint(student_bp, url_prefix="/api/v1/student")
    app.register_blueprint(parent_bp, url_prefix="/api/v1/parent")
    app.register_blueprint(notification_bp, url_prefix="/api/v1/notifications")

    # ==========================
    # Base / Health Check Routes
    # ==========================

    @app.route("/api/v1/health", methods=["GET"])
    def health_check():
        return success_response(
            data={"status": "healthy", "service": "SmartAttend API", "version": "1.0.0"},
            message="SmartAttend Backend Service is operational."
        )

    # ==========================
    # Global Error Handlers
    # ==========================

    @app.errorhandler(404)
    def handle_not_found(e):
        return error_response(message="Requested endpoint not found.", error_code="NOT_FOUND", status_code=404)

    @app.errorhandler(500)
    def handle_server_error(e):
        import traceback
        err_msg = str(e)
        app.logger.error("Internal Server Error (500):\n%s", traceback.format_exc())
        if app.config.get("DEBUG"):
            return error_response(
                message=f"Internal Server Error: {err_msg}",
                error_code="SERVER_ERROR",
                status_code=500,
            )
        return error_response(message="An internal server error occurred.", error_code="SERVER_ERROR", status_code=500)

    return app


def _ensure_swap_schema_columns(app):
    """Idempotently adds swap subject/faculty columns to existing databases."""
    if app.config.get("TESTING"):
        return
    try:
        with app.app_context():
            inspector = inspect(db.engine)
            migrations = []
            if inspector.has_table("lecture_swaps"):
                cols = {c["name"] for c in inspector.get_columns("lecture_swaps")}
                if "substitute_subject_id" not in cols:
                    migrations.append(
                        "ALTER TABLE lecture_swaps ADD COLUMN substitute_subject_id INTEGER REFERENCES subjects(id) ON DELETE SET NULL"
                    )
            if inspector.has_table("attendance_sessions"):
                cols = {c["name"] for c in inspector.get_columns("attendance_sessions")}
                if "actual_subject_id" not in cols:
                    migrations.append(
                        "ALTER TABLE attendance_sessions ADD COLUMN actual_subject_id INTEGER REFERENCES subjects(id) ON DELETE SET NULL"
                    )
                if "actual_faculty_id" not in cols:
                    migrations.append(
                        "ALTER TABLE attendance_sessions ADD COLUMN actual_faculty_id INTEGER REFERENCES faculty_profiles(id) ON DELETE SET NULL"
                    )
            if inspector.has_table("student_profiles"):
                cols = {c["name"] for c in inspector.get_columns("student_profiles")}
                if "roll_number_int" not in cols:
                    migrations.append(
                        "ALTER TABLE student_profiles ADD COLUMN roll_number_int BIGINT"
                    )
                    migrations.append(
                        "CREATE INDEX IF NOT EXISTS idx_student_profiles_roll_int ON student_profiles(roll_number_int)"
                    )
            for stmt in migrations:
                db.session.execute(text(stmt))
            if migrations:
                db.session.commit()

            # Backfill roll_number_int for any existing student rows
            if inspector.has_table("student_profiles"):
                from app.models.user import StudentProfile
                missing_students = StudentProfile.query.filter(
                    StudentProfile.roll_number_int.is_(None)
                ).all()
                updated = False
                for stu in missing_students:
                    parsed = StudentProfile.parse_roll_number_int(stu.roll_number)
                    if parsed is not None:
                        stu.roll_number_int = parsed
                        updated = True
                if updated:
                    db.session.commit()

            # Backfill substitute_subject_id on any existing LectureSwap rows missing it
            if inspector.has_table("lecture_swaps"):
                from app.models.timetable import LectureSwap
                from app.services.timetable_service import TimetableService
                missing_swaps = LectureSwap.query.filter(
                    LectureSwap.substitute_subject_id.is_(None)
                ).all()
                swaps_updated = False
                for sw in missing_swaps:
                    entry = sw.timetable_entry
                    resolved_sub_id = TimetableService.resolve_substitute_subject_id(
                        substitute_faculty_id=sw.substitute_faculty_id,
                        class_id=entry.class_id if entry else None,
                        original_subject=entry.subject if entry else None,
                    )
                    if resolved_sub_id:
                        sw.substitute_subject_id = resolved_sub_id
                        swaps_updated = True
                if swaps_updated:
                    db.session.commit()
    except Exception as exc:
        app.logger.warning("Schema column check skipped: %s", exc)
        db.session.rollback()
