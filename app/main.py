from __future__ import annotations

from app.web.application import app  # noqa: F401
from app.web import middleware  # noqa: F401
from app.web import templating  # noqa: F401
from app.web.routes import snapshots, validation, courses, reports, fields_audit  # noqa: F401,E501
