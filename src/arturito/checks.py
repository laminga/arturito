"""Verificaciones mecánicas y detectores automáticos transversales.

Las funciones de análisis son puras: reciben datos ya extraídos de la página, de modo que se prueban sin navegador.
"""

import re
from dataclasses import dataclass, asdict

from .constants import (
    OVERFLOW_OFFENDERS_SHOWN,
    OVERFLOW_TOLERANCE_PIXELS,
    SLOW_ACTION_MS,
    VERY_SLOW_ACTION_MS,
)

SEVERITY_HIGH = "alta"
SEVERITY_MEDIUM = "media"
SEVERITY_LOW = "baja"

SUSPICIOUS_PATTERNS = (
    ("undefined", re.compile(r"\bundefined\b")),
    ("null", re.compile(r"\bnull\b")),
    ("NaN", re.compile(r"\bNaN\b")),
    ("[object Object]", re.compile(r"\[object Object\]")),
    ("marca {{ }} sin resolver", re.compile(r"\{\{.*?\}\}")),
    ("marca {% %} sin resolver", re.compile(r"\{%.*?%\}")),
)

# Una clave de traducción cruda tiene forma de identificador con puntos (formulario.guardar).
RAW_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
DOMAIN_ENDINGS = (".org", ".com", ".net", ".edu", ".ar", ".gob", ".io", ".txt", ".pdf", ".docx", ".html", ".php")


@dataclass(frozen=True)
class Finding:
    kind: str
    severity: str
    message: str
    evidence: str = ""

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    detail: str

    def to_dict(self):
        return asdict(self)


def _excerpt(text, start, end, margin=30):
    left = max(start - margin, 0)
    right = min(end + margin, len(text))
    return text[left:right].replace("\n", " ").strip()


def find_suspicious_text(text):
    findings = []
    for label, pattern in SUSPICIOUS_PATTERNS:
        for match in pattern.finditer(text):
            findings.append(
                Finding(
                    kind="texto_sospechoso",
                    severity=SEVERITY_HIGH,
                    message="Texto sospechoso en pantalla: %s." % label,
                    evidence=_excerpt(text, match.start(), match.end()),
                )
            )
    return findings


def find_raw_translation_keys(text_nodes):
    findings = []
    for node in text_nodes:
        candidate = node.strip()
        if RAW_KEY_PATTERN.match(candidate) is not None:
            if candidate.endswith(DOMAIN_ENDINGS) == False:
                findings.append(
                    Finding(
                        kind="clave_cruda",
                        severity=SEVERITY_MEDIUM,
                        message="Posible clave de traducción sin resolver.",
                        evidence=candidate,
                    )
                )
    return findings


def analyze_links(links):
    findings = []
    for link in links:
        href = (link.get("href") or "").strip()
        label = (link.get("text") or link.get("testid") or "").strip()
        if href == "":
            findings.append(
                Finding("enlace_vacio", SEVERITY_MEDIUM, "Enlace con href vacío.", label)
            )
        elif href == "#" and link.get("hasBehavior") == False:
            findings.append(
                Finding("enlace_vacio", SEVERITY_MEDIUM, "Enlace con href '#' sin comportamiento asociado.", label)
            )
    return findings


def is_broken_image(image):
    return image.get("complete") == True and image.get("naturalWidth") == 0


def describe_image_response(probe):
    """Qué respondió el servidor por una imagen que el navegador no pudo mostrar (ver resources/probe_images.js)."""
    if probe is None:
        return "no se pudo consultar la respuesta del servidor"
    if probe.get("error"):
        return "el pedido falló: %s" % probe["error"]
    content_type = probe.get("contentType") or "sin tipo de contenido"
    size = "%d bytes" % probe.get("bytes", 0)
    status = probe.get("status", 0)
    if status >= 400:
        return "el servidor respondió HTTP %d (%s, %s)" % (status, content_type, size)
    if content_type.startswith("image/") == False:
        return "el servidor respondió HTTP %d con «%s» (%s): no es una imagen" % (status, content_type, size)
    return "el servidor respondió HTTP %d con «%s» (%s) pero el navegador no pudo decodificarla" % (
        status,
        content_type,
        size,
    )


def analyze_images(images):
    """Cada imagen rota lleva, si se la sondeó, la respuesta del servidor (`probe`): sin ella la causa queda a ciegas."""
    findings = []
    for image in images:
        if is_broken_image(image):
            source = (image.get("src") or "")[:200]
            findings.append(
                Finding(
                    "imagen_rota",
                    SEVERITY_HIGH,
                    "Imagen que no cargó.",
                    "%s — %s" % (source, describe_image_response(image.get("probe"))),
                )
            )
    return findings


# Rutas de archivos y numeración de línea de una traza de PHP: nunca deben verse en una pantalla de producción.
TECHNICAL_TRACE_PATTERNS = (
    re.compile(r"[A-Za-z]:\\[^\s]*\.php"),
    re.compile(r"/[\w./-]+\.php\s*\(\d+\)"),
    re.compile(r"\.php@\d+"),
    re.compile(r"minga\\[\w\\]+::\w+\("),
)


def find_technical_trace(text, debug_mode):
    """Una traza técnica en pantalla: esperable con el modo debug activo y grave si no lo está (o no se sabe)."""
    for pattern in TECHNICAL_TRACE_PATTERNS:
        match = pattern.search(text)
        if match is not None:
            if debug_mode == "on":
                return Finding(
                    "traza_tecnica_visible",
                    SEVERITY_LOW,
                    "La pantalla muestra una traza técnica con rutas del servidor (el sitio está en modo debug).",
                    _excerpt(text, match.start(), match.end()),
                )
            return Finding(
                "traza_tecnica_visible",
                SEVERITY_HIGH,
                "La pantalla muestra una traza técnica con rutas del servidor y el sitio no está en modo debug.",
                _excerpt(text, match.start(), match.end()),
            )
    return None


def analyze_empty_containers(containers):
    findings = []
    for container in containers:
        if container.get("hasContent") == False:
            findings.append(
                Finding(
                    "contenedor_vacio",
                    SEVERITY_MEDIUM,
                    "Contenedor identificado sin contenido visible.",
                    container.get("testid") or "",
                )
            )
    return findings


def analyze_horizontal_overflow(overflow):
    """En un celular la página debe caber a lo ancho: si es más ancha que la pantalla se desplaza hacia los costados."""
    excess = overflow["scrollWidth"] - overflow["viewportWidth"]
    if excess <= OVERFLOW_TOLERANCE_PIXELS:
        return []
    offenders = overflow["offenders"][:OVERFLOW_OFFENDERS_SHOWN]
    evidence = "; ".join("%s termina en %d px" % (item["element"], item["right"]) for item in offenders)
    if evidence == "":
        evidence = "ningún elemento visible excede el ancho; puede ser contenido oculto o fuera de pantalla"
    return [
        Finding(
            "desborde_horizontal",
            SEVERITY_MEDIUM,
            "La página mide %d px de ancho y la pantalla %d px: en el celular se desplaza hacia los costados."
            % (overflow["scrollWidth"], overflow["viewportWidth"]),
            evidence,
        )
    ]


def analyze_echo(expected_values, page_text, field_values):
    """Cada valor sembrado debe verse en el texto de la página o en algún campo."""
    findings = []
    haystack = page_text + "\n" + "\n".join(field_values)
    for expected in expected_values:
        if expected.strip() != "" and expected not in haystack:
            findings.append(
                Finding(
                    "dato_ausente",
                    SEVERITY_HIGH,
                    "Un dato cargado desde el dataset no aparece en pantalla.",
                    expected[:200],
                )
            )
    return findings


def _with_origin(text, event):
    """Una respuesta tardía puede llegar con otra página abierta: se indica la página desde la que se pidió."""
    origin = event.get("origin", "")
    if origin == "" or origin == event.get("url", ""):
        return text
    return "%s — pedido desde %s" % (text, origin)


# Fallas con que el navegador describe una conexión que el servidor cortó sin responder.
SERVER_CUT_MARKERS = ("ERR_EMPTY_RESPONSE", "ERR_CONNECTION_RESET", "ERR_CONNECTION_CLOSED")
SERVER_CUT_MESSAGE = (
    "El servidor cortó la conexión sin responder a un recurso de la propia aplicación. "
    "Es característico del servidor embebido de PHP (php -S) ante pedidos simultáneos y no indica un defecto de la aplicación, "
    "pero deja páginas sin sus scripts o estilos y puede hacer fallar el escenario."
)


def is_third_party(event):
    """El evento corresponde a un recurso de un sitio ajeno al destino (fuera de `allowed_hosts`)."""
    return event.get("external", False)


def is_server_cut(event):
    """Pedido a la propia aplicación que el servidor cortó sin responder."""
    if event["kind"] != "requestfailed":
        return False
    if is_third_party(event):
        return False
    return any(marker in event["message"] for marker in SERVER_CUT_MARKERS)


def _is_cut_load_report(event, cut_urls):
    """El error de consola que el navegador agrega por el mismo recurso cortado: duplica el hallazgo del pedido fallido."""
    if event["kind"] != "console":
        return False
    if event.get("url", "") not in cut_urls:
        return False
    return any(marker in event["message"] for marker in SERVER_CUT_MARKERS)


def analyze_observed_events(events):
    """Hallazgos de los eventos del navegador. Los de tipo «imagen» solo completan el registro de red: su hallazgo
    (`imagen_rota`, con la respuesta del servidor) sale de los datos de la captura. Los recursos de terceros que fallan
    no son un defecto de la aplicación: el informe los lista aparte y no generan hallazgos."""
    findings = []
    own_events = [event for event in events if is_third_party(event) == False]
    cut_urls = {event["url"] for event in own_events if is_server_cut(event)}
    reported = [event for event in own_events if _is_cut_load_report(event, cut_urls) == False]
    for event in reported:
        kind = event["kind"]
        if is_server_cut(event):
            findings.append(
                Finding(
                    "servidor_corta_pedido",
                    SEVERITY_LOW,
                    SERVER_CUT_MESSAGE,
                    _with_origin("%s %s" % (event.get("url", ""), event["message"]), event),
                )
            )
        elif kind == "console":
            findings.append(Finding("error_consola", SEVERITY_MEDIUM, "Error de consola.", event["message"][:300]))
        elif kind == "pageerror":
            findings.append(Finding("excepcion_pagina", SEVERITY_HIGH, "Excepción de JavaScript.", event["message"][:300]))
        elif kind == "http":
            findings.append(
                Finding(
                    "http_error",
                    SEVERITY_HIGH,
                    "Respuesta HTTP %s." % event.get("status"),
                    _with_origin(event.get("url", ""), event),
                )
            )
        elif kind == "requestfailed":
            findings.append(
                Finding(
                    "request_fallido",
                    SEVERITY_HIGH,
                    "Pedido fallido.",
                    _with_origin("%s %s" % (event.get("url", ""), event["message"]), event),
                )
            )
    return findings


def matches_text(actual, expected, exact=False):
    if exact:
        return actual.strip() == expected.strip()
    return expected.strip() in actual


def compare_count(actual, expected):
    return CheckResult(
        name="expect_count",
        passed=actual == expected,
        detail="se esperaban %d y hay %d" % (expected, actual),
    )


def find_altered_input(testid, typed, stored, normalized_fields=()):
    """El campo guardó algo distinto de lo tipeado: la interfaz modificó el dato sin avisar.

    Los campos que lo hacen por diseño (`normalized_fields`) no se informan."""
    if testid in normalized_fields:
        return None
    if typed == stored:
        return None
    return Finding(
        "campo_modifica_lo_tipeado",
        SEVERITY_MEDIUM,
        "Un campo cambió lo que se tipeó, sin avisar a quien lo escribe.",
        "%s: se tipeó «%s» y quedó «%s»" % (testid, typed, stored),
    )


def find_hidden_errors(messages):
    """Errores de validación de campos que no se ven (por ejemplo, en otra pestaña).

    Si el resumen visible del formulario los lista, la persona puede llegar a ellos y la severidad baja.
    """
    summary_text = " ".join(
        message.get("text", "") for message in messages if message.get("inSummary") and message.get("visible")
    )
    findings = []
    for message in messages:
        is_hidden_field_error = message.get("inSummary") == False and message.get("visible") == False
        if is_hidden_field_error:
            findings.append(_hidden_error_finding(message.get("text", ""), summary_text))
    return findings


def _hidden_error_finding(text, summary_text):
    if text != "" and text in summary_text:
        return Finding(
            "error_en_otra_pestana",
            SEVERITY_LOW,
            "El error de un campo está en una pestaña que no se ve; el resumen visible del formulario sí lo lista.",
            text[:200],
        )
    return Finding(
        "error_no_visible",
        SEVERITY_HIGH,
        "Hay un error de validación que quien completa el formulario no ve en la pantalla actual ni en el resumen.",
        text[:200],
    )


def slow_action_finding(action_text, idle_ms, navigation_ms=0):
    """Una acción es lenta por lo que tarda la navegación (carga) más lo que tarda la página en quedar utilizable."""
    if idle_ms is None:
        return None
    total_ms = idle_ms + navigation_ms
    if total_ms <= SLOW_ACTION_MS:
        return None
    severity = SEVERITY_LOW
    if total_ms > VERY_SLOW_ACTION_MS:
        severity = SEVERITY_MEDIUM
    return Finding(
        "accion_lenta",
        severity,
        "La página tardó más de %.1f s en quedar utilizable tras la acción." % (SLOW_ACTION_MS / 1000),
        "%s (%d ms: carga %d ms, espera %d ms)" % (action_text, total_ms, navigation_ms, idle_ms),
    )
