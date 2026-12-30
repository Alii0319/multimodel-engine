"""ASGI entrypoint. Importing this module creates routes but loads no model assets."""

from app.api import create_app

app = create_app()
