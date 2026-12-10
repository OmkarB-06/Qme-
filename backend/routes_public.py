"""Public pages (no sign-in needed): landing, About, Help, Terms, Privacy, login/registration forms."""
from urllib.parse import urlparse

from flask import Blueprint, redirect, render_template, request, session, url_for

from . import consent, db, mailer, options
from .web import current_user

bp = Blueprint("public", __name__)


def safe_next(target, default="/dashboard"):
    """Only allow same-site relative redirects."""
    if not target:
        return default
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return default
    return target


@bp.route("/")
def home():
    return render_template("home.html")


@bp.route("/about")
def about():
    return render_template("about.html")


@bp.route("/help")
def help_page():
    return render_template("help.html")


@bp.route("/about1")
def about_legacy():
    return redirect(url_for("public.about"), 301)


@bp.route("/help1")
def help_legacy():
    return redirect(url_for("public.help_page"), 301)


@bp.route("/terms")
def terms():
    return render_template("terms.html")


@bp.route("/privacy")
def privacy():
    return render_template("privacy.html")


@bp.route("/login")
def login():
    if current_user():
        return redirect(safe_next(request.args.get("next")))
    return render_template("login.html", next_url=safe_next(request.args.get("next"), ""), logged_out=request.args.get("logged_out") == "1")


@bp.route("/signup")
def signup():
    if current_user():
        return redirect(url_for("student.dashboard"))
    return render_template("signup.html", relationships=consent.RELATIONSHIPS, mail_ready=mailer.is_configured(),
                           options_courses=options.COURSES, options_types=options.INSTITUTE_TYPES)


@bp.route("/signup/pending")
def signup_pending():
    if not session.get("pending_uid"):
        return redirect(url_for("public.login"))
    return render_template("consent_pending.html", relationships=consent.RELATIONSHIPS)


@bp.route("/parental-consent/<token>")
def consent_page(token):
    return render_template("consent_guardian.html", token=token)


@bp.route("/parental-consent/manage/<token>")
def consent_manage_page(token):
    return render_template("consent_manage.html", token=token)
