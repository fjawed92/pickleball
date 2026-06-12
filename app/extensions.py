"""
Flask extension instances.

These are created here (unattached) and bound to the app inside
create_app(). Keeping them in their own module avoids circular imports:
models import `db` from here, and the app factory imports the models.
"""
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import CSRFProtect

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
csrf = CSRFProtect()

# Rate limiter (used on the login route to slow down password guessing).
# In-memory storage is fine for now; swap to Redis if we ever run many
# server instances.
limiter = Limiter(key_func=get_remote_address, storage_uri="memory://")
