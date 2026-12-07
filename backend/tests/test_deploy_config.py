"""The single Vercel deployment (repository root) must stay in step with the backend."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _packages(path: Path) -> list[str]:
    lines = (ln.split("#")[0].strip() for ln in path.read_text(encoding="utf-8").splitlines())
    return [ln for ln in lines if ln]


VERCEL_EXTRAS = {"fastapi", "python-multipart", "email-validator", "httpx"}


def _name(req: str) -> str:
    return re.split(r"[\[<>=!~ ]", req, maxsplit=1)[0].lower()


def test_root_requirements_match_backend():
    """Vercel installs from the root file: everything the backend needs, but plain fastapi instead
    of fastapi[standard] (whose local-server extras push the function past the size limit)."""
    root = {_name(p) for p in _packages(ROOT / "requirements.txt")}
    backend = {_name(p) for p in _packages(ROOT / "backend" / "requirements.txt")}
    assert not any("[standard]" in p for p in _packages(ROOT / "requirements.txt"))
    assert backend <= root, f"Add to requirements.txt: {sorted(backend - root)}"
    assert root - backend <= VERCEL_EXTRAS, f"Unexpected in requirements.txt: {sorted(root - backend - VERCEL_EXTRAS)}"


def test_vercel_sends_api_to_the_python_function_and_the_rest_to_the_app():
    cfg = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
    rewrites = {r["source"]: r["destination"] for r in cfg["rewrites"]}
    assert rewrites["/api/(.*)"] == "/api/index.py"
    assert cfg["rewrites"][-1] == {"source": "/(.*)", "destination": "/index.html"}
    assert "api/index.py" in cfg["functions"] and "frontend/**" in cfg["functions"]["api/index.py"]["excludeFiles"]
    assert any(c["path"] == "/api/v1/internal/run-jobs" for c in cfg["crons"])
    assert (ROOT / "api" / "index.py").is_file()
    # The Python function is bundled after the build; frontend/node_modules must be gone by then.
    assert "rm -rf frontend/node_modules" in cfg["buildCommand"]
