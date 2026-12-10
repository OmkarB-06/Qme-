"""Question Me (Q me) - Flask application factory."""
import logging

from flask import Flask, jsonify, render_template, request

from . import config, db
from werkzeug.security import check_password_hash, generate_password_hash

from .security import csrf_token, iso, password_problem, verify_csrf
from .web import current_user

log = logging.getLogger("questionme")

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")


def seed_admin_from_env():
    """Create/update the Super Admin from ADMIN_EMAIL + ADMIN_PASSWORD, storing only a salted hash in the database.

    * missing account  -> created as Super Admin
    * existing account -> left alone (so a password changed later in the app is not undone), unless
                          ADMIN_UPDATE_PASSWORD=1, which replaces the stored hash with ADMIN_PASSWORD
    The plain password is never saved and is no longer compared at login time.
    """
    email, password = config.ADMIN_EMAIL, config.ADMIN_PASSWORD
    if not (email and password):
        return
    problem = password_problem(password, email=email)
    if problem:
        log.warning("ADMIN_PASSWORD is weak: %s", problem)
    from . import permissions as P
    with db.transaction() as data:
        members = data["admin_content"].setdefault("admin_members", [])
        member = next((m for m in members if m["email"] == email), None)
        if member is None:
            members.append({"id": db.next_counter(data, "admin_members"), "name": "Super Admin", "email": email,
                            "password_hash": generate_password_hash(password), "role": "super_admin",
                            "permissions": list(P.ALL_PERMISSIONS), "active": True, "epoch": 0,
                            "created_at": iso(), "created_by": "environment"})
            db.log_admin(data, "startup", "Created Super Admin from environment", email)
        elif config.ADMIN_UPDATE_PASSWORD and not check_password_hash(member["password_hash"], password):
            member["password_hash"], member["epoch"] = generate_password_hash(password), member.get("epoch", 0) + 1
            db.log_admin(data, "startup", "Updated Super Admin password from environment", email)


def create_app(data_dir=None, secret_key=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = Flask(__name__, template_folder="../templates", static_folder="../static")
    if data_dir:
        db.configure(data_dir)
    app.secret_key = secret_key or config.load_secret_key()
    app.config.update(
        SESSION_COOKIE_NAME="qme_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=(config.IS_PRODUCTION if config._env_bool("COOKIE_SECURE", config.IS_PRODUCTION) else False),
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_PERMANENT=False,          # browser-session cookie: lives until the browser session ends or the user signs out
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        TEMPLATES_AUTO_RELOAD=not config.IS_PRODUCTION,
    )
    app.json.sort_keys = False           # keep response key order (e.g. grade A+, A, B, C, F)
    db.init()
    seed_admin_from_env()

    from .routes_public import bp as public_bp
    from .routes_auth import bp as auth_bp
    from .routes_student import bp as student_bp
    from .routes_admin import bp as admin_bp
    for bp in (public_bp, auth_bp, student_bp, admin_bp):
        app.register_blueprint(bp)

    @app.before_request
    def _csrf():
        return verify_csrf()

    @app.context_processor
    def _globals():
        return {"csrf_token": csrf_token(), "brand": config.BRAND_NAME, "brand_short": config.BRAND_SHORT,
                "logged_in": bool(current_user()) if request.endpoint not in (None, "static") else False}

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        resp.headers.setdefault("Content-Security-Policy", CSP)
        if config.IS_PRODUCTION:
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.endpoint != "static":
            resp.headers["Cache-Control"] = "no-store"       # never cache private pages/API answers
        return resp

    def _wants_json():
        return request.path.startswith("/api/") or request.is_json

    @app.errorhandler(400)
    @app.errorhandler(404)
    @app.errorhandler(405)
    @app.errorhandler(413)
    def _client_errors(err):
        code = getattr(err, "code", 400)
        message = {400: "That request could not be understood.", 404: "We could not find that page.", 405: "That action is not allowed here.",
                   413: "That upload is too large."}.get(code, "Something went wrong.")
        if _wants_json():
            return jsonify({"error": message}), code
        return render_template("error.html", code=code, message=message), code

    @app.errorhandler(500)
    @app.errorhandler(Exception)
    def _server_error(err):
        from werkzeug.exceptions import HTTPException
        if isinstance(err, HTTPException):
            return err
        log.exception("Unhandled error on %s %s", request.method, request.path)      # details stay in the server log only
        if _wants_json():
            return jsonify({"error": "Something went wrong on our side. Please try again."}), 500
        return render_template("error.html", code=500, message="Something went wrong on our side. Please try again."), 500

    return app
