import os
import sys

PROJECT_DIRECTORY = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..")
)
sys.path.insert(0, PROJECT_DIRECTORY)

import serverless_wsgi
from app import app


def handler(event, context):
    return serverless_wsgi.handle_request(app, event, context)
