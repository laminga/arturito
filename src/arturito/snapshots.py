"""Captura de evidencia: DOM reducido, árbol de accesibilidad, imagen y hallazgos automáticos."""

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import checks, constants

RESOURCES = Path(__file__).parent / "resources"
FOCUS_VALUES = ("dom", "visual", "both")
DEFAULT_ROOT = "body"
HUD_HIDE = "window.%s && window.%s.hide()" % (constants.HUD_GLOBAL, constants.HUD_GLOBAL)
HUD_SHOW = "window.%s && window.%s.show()" % (constants.HUD_GLOBAL, constants.HUD_GLOBAL)
PASSWORD_MASK = "[contraseña oculta]"
# El árbol de accesibilidad vuelca el valor de los campos de contraseña: se enmascara solo mientras se captura.
MASK_PASSWORDS_SCRIPT = """
(mask) => {
	const saved = [];
	for (const input of document.querySelectorAll('input[type="password"]')) {
		if (input.value !== '') {
			saved.push([input, input.value]);
			input.value = mask;
		}
	}
	window.__arturitoSavedPasswords = saved;
}
"""
RESTORE_PASSWORDS_SCRIPT = """
() => {
	for (const [input, value] of window.__arturitoSavedPasswords || []) {
		input.value = value;
	}
	window.__arturitoSavedPasswords = [];
}
"""


def _read_resource(name):
    return (RESOURCES / name).read_text(encoding="utf-8")


def freeze_animations_css():
    return _read_resource("freeze_animations.css")


@dataclass
class SnapshotRecord:
    index: int
    name: str
    focus: str
    url: str
    title: str
    files: list
    findings: list = field(default_factory=list)
    image_probes: list = field(default_factory=list)

    def to_dict(self):
        return {
            "index": self.index,
            "name": self.name,
            "focus": self.focus,
            "url": self.url,
            "title": self.title,
            "files": self.files,
            "findings": [finding.to_dict() for finding in self.findings],
            "image_probes": self.image_probes,
        }


def snapshot_basename(index, name):
    return "%02d_%s" % (index, name)


def _a11y_text(page, root_selector):
    locator = page.locator(root_selector).first
    page.evaluate(MASK_PASSWORDS_SCRIPT, PASSWORD_MASK)
    try:
        return locator.aria_snapshot()
    finally:
        page.evaluate(RESTORE_PASSWORDS_SCRIPT)


def _analyze_facts(facts, echo, debug_mode, check_overflow):
    findings = []
    findings.extend(checks.find_suspicious_text(facts["text"]))
    trace = checks.find_technical_trace(facts["text"], debug_mode)
    if trace is not None:
        findings.append(trace)
    findings.extend(checks.find_raw_translation_keys(facts["textNodes"]))
    findings.extend(checks.analyze_links(facts["links"]))
    findings.extend(checks.analyze_images(facts["images"]))
    findings.extend(checks.analyze_empty_containers(facts["containers"]))
    if check_overflow:
        findings.extend(checks.analyze_horizontal_overflow(facts["overflow"]))
    if echo:
        findings.extend(checks.analyze_echo(echo, facts["text"], facts["fieldValues"]))
    return findings


class SnapshotWriter:
    def __init__(self, output_dir, fit_width=None, behavior_prefixes=()):
        """Con `fit_width` (el ancho de pantalla de un celular, en píxeles CSS) se informa lo que la página tiene de más."""
        self._dir = Path(output_dir)
        self._fit_width = fit_width
        self._behavior_prefixes = list(behavior_prefixes)
        self._reduce_script = _read_resource("reduce_dom.js")
        self._facts_script = _read_resource("collect_facts.js")
        self._probe_script = _read_resource("probe_images.js")

    def _root_selector(self, element_selector):
        if element_selector:
            return element_selector
        return DEFAULT_ROOT

    def take(
        self,
        page,
        index,
        name,
        focus,
        element_selector=None,
        full_page=False,
        mask=None,
        echo=None,
        exclude=None,
        debug_mode=None,
    ):
        if focus not in FOCUS_VALUES:
            raise ValueError("focus debe ser uno de %s (se recibió '%s')." % (", ".join(FOCUS_VALUES), focus))
        base = snapshot_basename(index, name)
        root = self._root_selector(element_selector)
        files = []
        page.evaluate(HUD_HIDE)

        dom = page.evaluate(self._reduce_script, {"root": root, "masks": mask or [], "exclude": exclude or []})
        dom_name = base + ".dom.html"
        (self._dir / dom_name).write_text(dom + "\n", encoding="utf-8")
        files.append(dom_name)

        a11y_name = base + ".a11y.txt"
        (self._dir / a11y_name).write_text(_a11y_text(page, root) + "\n", encoding="utf-8")
        files.append(a11y_name)

        image_name = base + ".png"
        self._write_screenshot(page, self._dir / image_name, element_selector, full_page)
        files.append(image_name)

        facts = page.evaluate(
            self._facts_script,
            {"root": root, "fitWidth": self._fit_width, "behaviorPrefixes": self._behavior_prefixes},
        )
        page.evaluate(HUD_SHOW)
        probes = self._probe_broken_images(page, facts)
        findings = _analyze_facts(facts, echo, debug_mode, self._fit_width is not None)
        return SnapshotRecord(
            index=index,
            name=name,
            focus=focus,
            url=page.url,
            title=page.title(),
            files=files,
            findings=findings,
            image_probes=probes,
        )

    def _probe_broken_images(self, page, facts):
        """Adjunta a cada imagen rota la respuesta del servidor y devuelve las consultas hechas."""
        broken = [image for image in facts["images"] if checks.is_broken_image(image)]
        if len(broken) == 0:
            return []
        probes = page.evaluate(self._probe_script, [image["src"] for image in broken])
        for image, probe in zip(broken, probes):
            image["probe"] = probe
        return probes

    def _write_screenshot(self, page, path, element_selector, full_page):
        if element_selector:
            page.locator(element_selector).first.screenshot(path=str(path))
        else:
            page.screenshot(path=str(path), full_page=full_page)


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
