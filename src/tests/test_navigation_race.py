"""La espera de reposo tolera una navegación en curso, pero no oculta los demás errores."""

import pytest
from playwright.sync_api import Error as PlaywrightError

from arturito import session
from arturito.session import UserSession


class FakePage:
    def __init__(self):
        self.waits = 0

    def wait_for_load_state(self, state):
        self.waits += 1

    def wait_for_timeout(self, milliseconds):
        self.waits += 1


class FakeSession:
    """Solo aporta lo que `_retrying_navigation` usa de la sesión."""

    def __init__(self):
        self.page = FakePage()

    _retrying_navigation = UserSession._retrying_navigation


def failing_then_working(failures, message):
    calls = {"count": 0}

    def action():
        calls["count"] += 1
        if calls["count"] <= failures:
            raise PlaywrightError(message)
        return "listo"

    return action, calls


def test_a_navigation_race_is_retried_until_the_page_settles():
    fake = FakeSession()
    action, calls = failing_then_working(2, "Page.evaluate: Execution context was destroyed, most likely because of a navigation")
    assert fake._retrying_navigation(action) == "listo"
    assert calls["count"] == 3
    assert fake.page.waits > 0


def test_the_instrumentation_not_yet_present_after_a_reload_is_retried():
    fake = FakeSession()
    action, calls = failing_then_working(1, "TypeError: Cannot read properties of undefined (reading 'isIdle')")
    assert fake._retrying_navigation(action) == "listo"


def test_other_playwright_errors_are_not_hidden():
    fake = FakeSession()
    action, calls = failing_then_working(1, "Timeout 30000ms exceeded")
    with pytest.raises(PlaywrightError):
        fake._retrying_navigation(action)
    assert calls["count"] == 1


def test_a_persistent_race_is_reported_after_the_retries():
    fake = FakeSession()
    action, calls = failing_then_working(100, "Execution context was destroyed")
    with pytest.raises(PlaywrightError):
        fake._retrying_navigation(action)
    assert calls["count"] == session.NAVIGATION_RETRIES
