from flask import Blueprint

memberships_bp = Blueprint("memberships", __name__, template_folder="../templates/memberships")

from app.memberships import routes  # noqa: E402,F401
