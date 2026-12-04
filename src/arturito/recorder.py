"""Registro de lo ocurrido durante una corrida: acciones, verificaciones, capturas y advertencias."""

import time
from dataclasses import dataclass, field

from .checks import CheckResult


@dataclass
class ActionRecord:
    step: int
    alias: str
    text: str
    idle_ms: object = None
    # Instante en que terminó la acción: permite atribuirle lo que el servidor registró mientras ocurría.
    at: float = 0.0

    def to_dict(self):
        return {"step": self.step, "alias": self.alias, "text": self.text, "idle_ms": self.idle_ms}


@dataclass
class SnapEntry:
    snapshot: object
    alias: str
    actions: list
    checks: list
    expect: list
    must_not: list
    watch: list
    appraise: list
    by_design: list
    spec: list
    events: list

    def to_dict(self):
        data = self.snapshot.to_dict()
        data.update(
            {
                "alias": self.alias,
                "actions": [action.to_dict() for action in self.actions],
                "checks": [check.to_dict() for check in self.checks],
                "expect": self.expect,
                "must_not": self.must_not,
                "watch": self.watch,
                "appraise": self.appraise,
                "by_design": self.by_design,
                "spec": self.spec,
                "events": self.events,
            }
        )
        return data


class Recorder:
    def __init__(self, log=print):
        self._log = log
        self._step = 0
        self._snapshot_index = 0
        self._pending_actions = []
        self._pending_checks = []
        self.entries = []
        self.all_actions = []
        self.all_checks = []
        self.warnings = []
        self.setup_notes = []
        self.starting_state = []
        self.setup_actions = []
        self.frictions = []
        self.task_costs = []
        self.phase = "act"
        self.started_at = time.time()

    def info(self, text):
        self._log(text)

    def warn(self, text):
        if text not in self.warnings:
            self.warnings.append(text)
            self._log("AVISO: " + text)

    def action(self, alias, text, idle_ms=None):
        self._step += 1
        record = ActionRecord(self._step, alias, text, idle_ms, at=time.time())
        if self.phase == "setup":
            self.setup_actions.append(record)
        else:
            self._pending_actions.append(record)
        self.all_actions.append(record)
        suffix = ""
        if idle_ms is not None:
            suffix = " → idle en %d ms" % idle_ms
        self._log("paso %d [%s]: %s%s" % (record.step, alias, text, suffix))
        return record

    def step_at(self, moment):
        """Paso en cuyo transcurso ocurrió algo: el primero que terminó después del instante; si ninguno, el último."""
        for record in self.all_actions:
            if record.at >= moment:
                return record.step
        return self._step

    def friction(self, alias, finding, step=None):
        """Hallazgo de usabilidad. Se registra una sola vez por tipo y evidencia."""
        for existing in self.frictions:
            if existing["kind"] == finding.kind and existing["evidence"] == finding.evidence:
                return
        entry = finding.to_dict()
        entry["alias"] = alias
        entry["step"] = self._step
        if step is not None:
            entry["step"] = step
        self.frictions.append(entry)
        self._log("FRICCIÓN [%s] %s «%s»" % (finding.severity, finding.message, finding.evidence))

    def task_cost(self, alias, name, counters, seconds, completed):
        entry = {
            "alias": alias,
            "task": name,
            "completed": completed,
            "seconds": seconds,
            "loads": counters.get("loads", 0),
            "clicks": counters.get("clicks", 0),
            "fills": counters.get("fills", 0),
            "selects": counters.get("selects", 0),
            "uploads": counters.get("uploads", 0),
            "wait_ms": counters.get("wait_ms", 0),
        }
        entry["interactions"] = entry["clicks"] + entry["fills"] + entry["selects"] + entry["uploads"]
        self.task_costs.append(entry)
        interrupted_note = ""
        if completed == False:
            interrupted_note = " (INTERRUMPIDA)"
        self._log(
            "TAREA «%s»: %d interacciones, %d cargas de página, %.1f s%s"
            % (name, entry["interactions"], entry["loads"], seconds, interrupted_note)
        )

    def describe_starting_state(self, markdown):
        self.starting_state.append(markdown)

    def setup_note(self, text):
        self.setup_notes.append(text)
        self._log("preparación: " + text)

    def check(self, result):
        if isinstance(result, CheckResult) == False:
            raise TypeError("Se esperaba un CheckResult.")
        if self.phase != "setup":
            self._pending_checks.append(result)
        self.all_checks.append(result)

    def next_snapshot_index(self):
        self._snapshot_index += 1
        return self._snapshot_index

    def add_snapshot(self, snapshot, alias, expect, must_not, watch, appraise, by_design, spec, events):
        entry = SnapEntry(
            snapshot=snapshot,
            alias=alias,
            actions=self._pending_actions,
            checks=self._pending_checks,
            expect=list(expect),
            must_not=list(must_not),
            watch=list(watch),
            appraise=list(appraise),
            by_design=list(by_design),
            spec=list(spec),
            events=events,
        )
        self.entries.append(entry)
        self._pending_actions = []
        self._pending_checks = []
        return entry

    def tail(self):
        """Acciones y verificaciones posteriores a la última captura."""
        return list(self._pending_actions), list(self._pending_checks)

    def mechanical_failures(self):
        return [check for check in self.all_checks if check.passed == False]
