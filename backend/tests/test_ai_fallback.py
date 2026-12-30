"""Ask AI moves on to another Gemini model when one is overloaded. No database or network needed."""
import asyncio
import time

import pytest

from app.api.routes import ai
from app.core.config import settings
from app.services.ai_index import provider_error_kind

BUSY = "Error calling model 'm' (UNAVAILABLE): 503 UNAVAILABLE. The model is overloaded. Please try again later."
QUOTA = "Error calling model 'm' (RESOURCE_EXHAUSTED): 429 RESOURCE_EXHAUSTED. Please retry in 23.503 s."
RETIRED = "Error calling model 'm' (NOT_FOUND): 404 NOT_FOUND. This model is no longer available to new users."


class FakeModel:
    def __init__(self, *results, delay=0.0):
        self.model, self.results, self.calls, self.delay = "fake", list(results), 0, delay

    async def ainvoke(self, _prompt):
        result = self.results[min(self.calls, len(self.results) - 1)]
        self.calls += 1
        await asyncio.sleep(self.delay)
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(ai, "ROUND_PAUSE", 0)


def ask(*models):
    return asyncio.run(ai._ask_model(list(models), "how many girls?", time.monotonic()))


@pytest.mark.parametrize("message,kind", [
    (BUSY, "busy"), (QUOTA, "quota"), (RETIRED, "model"),
    ("504 DEADLINE_EXCEEDED. Deadline expired before operation could complete.", "busy"),
    ("400 INVALID_ARGUMENT. API key not valid.", "auth"), ("something else", "other"),
])
def test_error_kinds(message, kind):
    assert provider_error_kind(RuntimeError(message)) == kind


@pytest.mark.parametrize("message", [BUSY, QUOTA, RETIRED])
def test_next_model_answers(message):
    main, spare = FakeModel(RuntimeError(message)), FakeModel("42 girls")
    assert ask(main, spare) == "42 girls"
    assert (main.calls, spare.calls) == (1, 1)


def test_main_model_is_enough_when_it_works():
    main, spare = FakeModel("42 girls"), FakeModel("unused")
    assert ask(main, spare) == "42 girls"
    assert spare.calls == 0


def test_slow_model_is_left_for_the_next(monkeypatch):
    monkeypatch.setattr(ai, "MODEL_TIMEOUT", 0.05)
    assert ask(FakeModel("late", delay=2), FakeModel("42 girls")) == "42 girls"


def test_second_round_when_all_are_busy():
    main, spare = FakeModel(RuntimeError(BUSY), "42 girls"), FakeModel(RuntimeError(BUSY))
    assert ask(main, spare) == "42 girls"
    assert (main.calls, spare.calls) == (2, 1)


def test_busy_is_reported_even_if_a_fallback_is_retired():
    with pytest.raises(RuntimeError, match="overloaded"):
        ask(FakeModel(RuntimeError(BUSY)), FakeModel(RuntimeError(RETIRED)))


def test_bad_key_fails_at_once():
    main, spare = FakeModel(RuntimeError("API key not valid")), FakeModel("unused")
    with pytest.raises(RuntimeError, match="API key"):
        ask(main, spare)
    assert (main.calls, spare.calls) == (1, 0)


def test_model_list_has_no_repeats(monkeypatch):
    monkeypatch.setattr(settings, "gemini_chat_model", "a")
    monkeypatch.setattr(settings, "gemini_fallback_models", " b, a ,,c")
    assert settings.gemini_chat_models == ["a", "b", "c"]
