"""Vercel entry point for the FastAPI backend when the whole repository is one deployment.

vercel.json sends /api/*, /health and the API docs here; everything else is the built frontend.
"""
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app as _app  # noqa: E402

# Explicit top-level assignments required by Vercel's static entry-point detection
app = _app
application = app
handler = app
