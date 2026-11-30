"""Vigilancia de inactividad: si la corrida deja de avanzar, cierra el navegador en vez de dejarlo abierto y muerto.

El hilo vigilante nunca toca Playwright (su API sincrónica no admite varios hilos): solo mide tiempo, mata los
procesos del navegador y, si el escenario no termina por sí mismo, abandona el proceso dejando constancia.
La cuenta regresiva visible la dibuja la propia página (resources/hud.js) con los mismos plazos.
"""

import json
import os
import threading
import time
from contextlib import contextmanager

import psutil

from . import constants

STATE_OK = "ok"
STATE_COUNTDOWN = "cuenta_regresiva"
STATE_EXPIRED = "vencido"
BROWSER_PROCESS_MARKERS = ("chrom", "headless_shell")


class IdleClock:
    """Estado puro de la vigilancia: dado el instante actual, en qué fase está la corrida."""

    def __init__(self, idle_seconds, countdown_seconds, now):
        self._idle = idle_seconds
        self._countdown = countdown_seconds
        self._last_beat = now
        self._suspended = 0

    def beat(self, now):
        self._last_beat = now

    def suspend(self, now):
        self._suspended += 1
        self._last_beat = now

    def resume(self, now):
        self._suspended -= 1
        self._last_beat = now

    def idle_for(self, now):
        return now - self._last_beat

    def state(self, now):
        if self._idle <= 0 or self._suspended > 0:
            return STATE_OK
        idle_for = self.idle_for(now)
        if idle_for < self._idle:
            return STATE_OK
        if idle_for < self._idle + self._countdown:
            return STATE_COUNTDOWN
        return STATE_EXPIRED

    def remaining(self, now):
        return max(self._idle + self._countdown - self.idle_for(now), 0)


def kill_browser_processes():
    """Mata los procesos del navegador descendientes de este proceso. Devuelve cuántos terminó."""
    me = psutil.Process(os.getpid())
    killed = 0
    for child in me.children(recursive=True):
        name = child.name().lower()
        for marker in BROWSER_PROCESS_MARKERS:
            if marker in name:
                child.kill()
                killed += 1
                break
    return killed


class Watchdog:
    def __init__(self, idle_seconds, countdown_seconds, describe_state, abandoned_path):
        self._clock = IdleClock(idle_seconds, countdown_seconds, time.monotonic())
        self._describe_state = describe_state
        self._abandoned_path = abandoned_path
        self._stop = threading.Event()
        self._thread = None
        self.fired = False
        self.fired_reason = ""
        self._idle_seconds = idle_seconds
        self._countdown_seconds = countdown_seconds

    def start(self):
        if self._idle_seconds <= 0:
            return
        self._thread = threading.Thread(target=self._run, name="arturito-watchdog", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def beat(self):
        self._clock.beat(time.monotonic())

    @contextmanager
    def suspended(self):
        """Para esperas legítimas de una persona (por ejemplo, --pause-on-snap)."""
        self._clock.suspend(time.monotonic())
        try:
            yield
        finally:
            self._clock.resume(time.monotonic())

    def _run(self):
        while self._stop.wait(0.5) == False:
            if self._clock.state(time.monotonic()) == STATE_EXPIRED:
                self._expire()
                return

    def _expire(self):
        self.fired = True
        self.fired_reason = (
            "Sin avance durante %d s (más %d s de cuenta regresiva): se cerró el navegador."
            % (self._idle_seconds, self._countdown_seconds)
        )
        print("INACTIVIDAD: " + self.fired_reason, flush=True)
        kill_browser_processes()
        grace_ends = time.monotonic() + constants.WATCHDOG_ABANDON_GRACE_SECONDS
        while time.monotonic() < grace_ends:
            if self._stop.wait(0.5):
                return
        self._abandon()

    def _abandon(self):
        """El escenario no salió solo tras cerrar el navegador: se deja constancia y se abandona el proceso."""
        record = {"reason": self.fired_reason, "state": self._describe_state()}
        with open(self._abandoned_path, "w", encoding="utf-8") as handle:
            json.dump(record, handle, indent=2, ensure_ascii=False)
        print("INACTIVIDAD: el escenario no terminó; se abandona el proceso (ver %s)." % self._abandoned_path, flush=True)
        os._exit(4)
