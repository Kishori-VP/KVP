"""The single Vercel deployment (repository root) must stay in step with the backend."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _packages(path: Path) -> list[str]:
    lines = (ln.split("#")[0].strip() for ln in path.read_text(encoding="utf-8").splitlines())
    return [ln for ln in lines if ln]


def test_root_requirements_match_backend():
    assert _packages(ROOT / "requirements.txt") == _packages(ROOT / "backend" / "requirements.txt"), \
        "Copy backend/requirements.txt to requirements.txt (Vercel installs from the root file)."


def test_vercel_sends_api_to_the_python_function_and_the_rest_to_the_app():
    cfg = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
    rewrites = {r["source"]: r["destination"] for r in cfg["rewrites"]}
    assert rewrites["/api/(.*)"] == "/api/index.py"
    assert cfg["rewrites"][-1] == {"source": "/(.*)", "destination": "/index.html"}
    assert "api/index.py" in cfg["functions"] and "frontend/**" in cfg["functions"]["api/index.py"]["excludeFiles"]
    assert any(c["path"] == "/api/v1/internal/run-jobs" for c in cfg["crons"])
    assert (ROOT / "api" / "index.py").is_file()
