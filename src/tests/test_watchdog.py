import json
import os
import subprocess
import sys
import time

import psutil

from arturito import watchdog
from arturito.watchdog import IdleClock, Watchdog

IDLE = 10
COUNTDOWN = 5


def test_clock_is_ok_until_the_idle_limit():
    clock = IdleClock(IDLE, COUNTDOWN, now=100)
    assert clock.state(100) == watchdog.STATE_OK
    assert clock.state(109.9) == watchdog.STATE_OK


def test_clock_enters_the_countdown_and_then_expires():
    clock = IdleClock(IDLE, COUNTDOWN, now=100)
    assert clock.state(110) == watchdog.STATE_COUNTDOWN
    assert clock.remaining(112) == 3
    assert clock.state(114.9) == watchdog.STATE_COUNTDOWN
    assert clock.state(115) == watchdog.STATE_EXPIRED
    assert clock.remaining(200) == 0


def test_a_beat_restarts_the_count():
    clock = IdleClock(IDLE, COUNTDOWN, now=100)
    clock.beat(112)
    assert clock.state(120) == watchdog.STATE_OK
    assert clock.state(122) == watchdog.STATE_COUNTDOWN


def test_suspension_holds_the_count_and_resume_restarts_it():
    clock = IdleClock(IDLE, COUNTDOWN, now=100)
    clock.suspend(105)
    assert clock.state(500) == watchdog.STATE_OK
    clock.resume(500)
    assert clock.state(509) == watchdog.STATE_OK
    assert clock.state(510) == watchdog.STATE_COUNTDOWN


def test_zero_idle_seconds_disables_the_watchdog():
    clock = IdleClock(0, COUNTDOWN, now=100)
    assert clock.state(10_000) == watchdog.STATE_OK


def test_watchdog_without_idle_limit_starts_no_thread(tmp_path):
    guard = Watchdog(0, COUNTDOWN, lambda: {}, tmp_path / "abandonada.json")
    guard.start()
    assert guard.fired == False
    guard.stop()


def test_kill_browser_processes_only_touches_descendants_with_browser_names(tmp_path):
    script = tmp_path / "chromium_falso.py"
    script.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    fake = tmp_path / "chrome-headless"
    fake.write_text("#!%s\nimport time\ntime.sleep(60)\n" % sys.executable, encoding="utf-8")
    fake.chmod(0o755)
    browser = subprocess.Popen([str(fake)])
    bystander = subprocess.Popen([sys.executable, str(script)])
    try:
        time.sleep(0.5)
        killed = watchdog.kill_browser_processes()
        browser.wait(timeout=5)
        assert killed == 1
        assert bystander.poll() is None
    finally:
        bystander.kill()
        bystander.wait()
        if browser.poll() is None:
            browser.kill()
            browser.wait()


def test_process_tree_is_clean_after_the_tests():
    me = psutil.Process(os.getpid())
    leftovers = [child.name() for child in me.children(recursive=True) if "chrom" in child.name().lower()]
    assert leftovers == []
