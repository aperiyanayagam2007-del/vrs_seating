import os
from datetime import timedelta
import click
from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix
from .models import db, User
from .routes import bp, limiter, csrf
from .extra import ex
from .manage import mg
from flask_migrate import Migrate

def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY"),
        SQLALCHEMY_DATABASE_URI=os.getenv("DATABASE_URL", "sqlite:///vrs.db").replace("postgresql://", "postgresql+psycopg://", 1),
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        SEAT_PATTERN=[("C1","CSE",7),("C2","MECH",6),("C3","CSE",6),("C4","MECH",6)])
    app.config.update(test_config or {})
    if os.getenv("TRUST_PROXY") == "1":  # only behind a host proxy such as Render
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    if not app.config["SECRET_KEY"]:
        raise RuntimeError("Set SECRET_KEY")
    db.init_app(app); Migrate(app, db); csrf.init_app(app); limiter.init_app(app)
    app.register_blueprint(bp); app.register_blueprint(mg); app.register_blueprint(ex)

    @app.cli.command("create-admin")
    @click.argument("username")
    @click.password_option()
    def create_admin(username, password):
        u = User(username=username, role="admin"); u.set_password(password)
        db.session.add(u); db.session.commit()
    return app
