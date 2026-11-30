"""Salida de una corrida: report.md, manifest.json, functional_context.md, evaluator_prompt.md y el paquete de evaluación."""

import json
import zipfile
from datetime import datetime
from pathlib import Path

from . import constants
from .checks import is_server_cut, is_third_party
from .snapshots import write_json

RESOURCES = Path(__file__).parent / "resources"
MANIFEST = "manifest.json"
REPORT = "report.md"
FUNCTIONAL_CONTEXT = "functional_context.md"
EVALUATOR_PROMPT = "evaluator_prompt.md"
CONSOLE_AND_NETWORK = "console_and_network.json"
TRACE = "trace.zip"
PACK = "pack.zip"
SCENARIO_SOURCE = "scenario.py"


def _bullets(items, empty="—"):
    if len(items) == 0:
        return ["  - " + empty]
    return ["  - " + item for item in items]


def _format_action(action):
    suffix = ""
    if action.idle_ms is not None:
        suffix = " (idle %d ms)" % action.idle_ms
    return "paso %d [%s] %s%s" % (action.step, action.alias, action.text, suffix)


def _format_check(check):
    mark = "OK"
    if check.passed == False:
        mark = "FALLA"
    return "%s — %s" % (mark, check.detail)


def _format_finding(finding):
    text = "[%s] %s" % (finding.severity, finding.message)
    if finding.evidence != "":
        text += " «%s»" % finding.evidence
    return text


SEVERITY_ORDER = {"alta": 0, "media": 1, "baja": 2}


def _friction_lines(frictions):
    if len(frictions) == 0:
        return ["- Ningún detector de usabilidad se disparó."]
    ordered = sorted(frictions, key=lambda item: (SEVERITY_ORDER.get(item["severity"], 9), item["step"]))
    lines = []
    for item in ordered:
        lines.append(
            "- [%s] (paso %d, %s) %s «%s»" % (item["severity"], item["step"], item["alias"], item["message"], item["evidence"])
        )
    return lines


def _task_cost_lines(task_costs):
    if len(task_costs) == 0:
        return ["- El escenario no midió tareas."]
    lines = [
        "| Cuenta | Tarea | Interacciones | Cargas de página | Espera (s) | Tiempo (s) | Completa |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for cost in task_costs:
        completed = "sí"
        if cost["completed"] == False:
            completed = "NO"
        lines.append(
            "| %s | %s | %d (%d clics, %d campos, %d selecciones, %d archivos) | %d | %.1f | %.1f | %s |"
            % (
                cost["alias"],
                cost["task"],
                cost["interactions"],
                cost["clicks"],
                cost["fills"],
                cost["selects"],
                cost["uploads"],
                cost["loads"],
                cost["wait_ms"] / 1000,
                cost["seconds"],
                completed,
            )
        )
    return lines


def _snapshot_section(entry):
    snap = entry.snapshot
    lines = ["### %02d · %s" % (snap.index, snap.name), ""]
    lines.append("- **Cuenta:** %s · **Foco:** %s · **URL:** %s" % (entry.alias, snap.focus, snap.url))
    lines.append("- **Acciones previas:**")
    lines.extend(_bullets([_format_action(action) for action in entry.actions]))
    evidence = [name for name in snap.files if name.endswith(".png") == False or snap.focus != "dom"]
    lines.append("- **Evidencia:** " + ", ".join(evidence))
    lines.append("- **expect:**")
    lines.extend(_bullets(entry.expect))
    lines.append("- **must_not:**")
    lines.extend(_bullets(entry.must_not))
    lines.append("- **watch:**")
    lines.extend(_bullets(entry.watch))
    lines.append("- **apreciar:**")
    lines.extend(_bullets(entry.appraise))
    if len(entry.by_design) > 0:
        lines.append("- **por diseño (no informar como defecto):**")
        lines.extend(_bullets(entry.by_design))
    lines.append("- **spec:** " + (", ".join(entry.spec) or "—"))
    lines.append("- **Asserts mecánicos:**")
    lines.extend(_bullets([_format_check(check) for check in entry.checks]))
    lines.append("- **Hallazgos automáticos:**")
    lines.extend(_bullets([_format_finding(finding) for finding in snap.findings]))
    lines.append("")
    return lines


def _environment_text(environment):
    if environment is None:
        return "no informado (el servidor no emite %s)" % constants.META_DEBUG
    debug_text = "desactivado"
    if environment["debug"] == constants.DEBUG_ON:
        debug_text = "ACTIVADO (las pantallas de error pueden mostrar trazas técnicas)"
    return "ambiente «%s», modo debug %s" % (environment["ambiente"], debug_text)


def _device_text(device):
    if device is None:
        return "no informado"
    size = "%dx%d px" % (device["width"], device["height"])
    if device["name"] == constants.DEVICE_MOBILE:
        return "celular (pantalla táctil de %s)" % size
    return "computadora (%s)" % size


def mechanical_verdict(recorder, failure):
    if failure is not None:
        return "FALLA (mecánico): %s" % failure
    if len(recorder.mechanical_failures()) > 0:
        return "FALLA (mecánico): hay asserts fallidos."
    return "APRUEBA (mecánico): todos los asserts pasaron."


def _server_cut_note(events):
    """Si el servidor cortó pedidos propios, una falla de la corrida puede deberse a eso y no a la aplicación."""
    cut_urls = sorted({event["url"] for event in events if is_server_cut(event)})
    if len(cut_urls) == 0:
        return []
    lines = [
        "> **Servidor de desarrollo:** cortó %d recurso/s propios sin responder (%s). "
        "Si la corrida falló, la causa probable es esa y no la aplicación: conviene repetirla, "
        "o servir el sitio con un servidor de varios procesos en lugar de `php -S`." % (len(cut_urls), ", ".join(cut_urls)),
        "",
    ]
    return lines


def build_report_markdown(info, recorder, events, failure):
    lines = ["# Informe de corrida: %s" % info["scenario_id"], ""]
    if info["sensitive"]:
        lines.append("> **CORRIDA SENSIBLE:** puede contener datos personales reales. No subir este paquete a un chat sin revisarlo o anonimizarlo.")
        lines.append("")
    lines.append("- **Objetivo:** " + info["goal"])
    lines.append("- **Fecha de la corrida:** " + info["started"])
    lines.append("- **Datasets:** " + (", ".join(info["datasets"]) or "—"))
    lines.append("- **Cuentas (alias):** " + (", ".join(info["accounts"]) or "—"))
    lines.append("- **Fecha simulada:** " + (info["simulated_now"] or "no aplica"))
    lines.append("- **Clave natural:** " + (info["natural_key"] or "—"))
    lines.append("- **Entorno del sitio:** " + _environment_text(info.get("environment")))
    lines.append("- **Dispositivo:** " + _device_text(info.get("device")))
    lines.append("")
    if len(recorder.starting_state) > 0:
        lines.append("## Estado de partida")
        lines.append("")
        lines.extend(recorder.starting_state)
        lines.append("")
    lines.append("## Veredicto mecánico")
    lines.append("")
    lines.append(mechanical_verdict(recorder, failure))
    lines.append("")
    lines.extend(_server_cut_note(events))
    lines.append("El veredicto cualitativo queda pendiente del evaluador.")
    lines.append("")
    if len(recorder.warnings) > 0:
        lines.append("## Avisos")
        lines.append("")
        lines.extend(["- " + warning for warning in recorder.warnings])
        lines.append("")
    lines.append("## Fricción de uso detectada por programa")
    lines.append("")
    lines.append(
        "Son señales objetivas de usabilidad (el sitio altera datos, oculta errores, responde lento). "
        "El evaluador debe confirmarlas con la evidencia y estimar su impacto."
    )
    lines.append("")
    lines.extend(_friction_lines(recorder.frictions))
    lines.append("")
    lines.append("## Costo de las tareas")
    lines.append("")
    lines.extend(_task_cost_lines(recorder.task_costs))
    lines.append("")
    lines.append("## Preparación")
    lines.append("")
    lines.extend(_bullets(recorder.setup_notes + [_format_action(action) for action in recorder.setup_actions]))
    lines.append("")
    lines.append("## Recorrido")
    lines.append("")
    for entry in recorder.entries:
        lines.extend(_snapshot_section(entry))
    tail_actions, tail_checks = recorder.tail()
    if len(tail_actions) + len(tail_checks) > 0:
        lines.append("### Después de la última captura")
        lines.append("")
        lines.extend(_bullets([_format_action(action) for action in tail_actions]))
        lines.extend(_bullets([_format_check(check) for check in tail_checks]))
        lines.append("")
    own_events = [event for event in events if is_third_party(event) == False]
    third_party_events = [event for event in events if is_third_party(event)]
    lines.append("## Errores de consola y de red")
    lines.append("")
    lines.extend(_event_lines(own_events))
    lines.append("")
    lines.extend(_third_party_lines(third_party_events))
    lines.extend(_server_error_lines(info.get("server_errors")))
    expected = info.get("expected_statuses", [])
    if len(expected) > 0:
        lines.append("### Respuestas HTTP esperadas por el escenario")
        lines.append("")
        lines.append("El escenario declaró estas respuestas (por ejemplo, abrir lo que acaba de eliminar). No son hallazgos.")
        lines.append("")
        lines.extend(
            ["- [%s] HTTP %s %s" % (event["alias"], event["status"], event.get("url", "")) for event in expected]
        )
        lines.append("")
    if len(info.get("external_blocked", [])) > 0:
        lines.append("## Recursos externos bloqueados")
        lines.append("")
        lines.append(
            "El navegador de la corrida cortó estos pedidos a sitios ajenos (external_requests = block). "
            "No son fallas de la aplicación, pero pueden explicar imágenes o estilos ausentes."
        )
        lines.append("")
        lines.extend(["- " + item for item in info["external_blocked"]])
        lines.append("")
    return "\n".join(lines)


def _server_error_lines(server_errors):
    """Lo que el sitio registró en su log mientras corría el escenario: con el modo debug apagado, es el único detalle técnico."""
    if server_errors is None:
        return []
    lines = ["## Errores del servidor", ""]
    if server_errors["configured"] == False:
        lines.append(
            "- No se leyó el log del sitio: falta `storage_path` en [target] de %s (carpeta storage del sitio)." % constants.INI_FILE_NAME
        )
    elif len(server_errors["errors"]) == 0:
        lines.append("- El sitio no registró errores durante la corrida (se revisó %s)." % server_errors["folder"])
        if server_errors["folder_found"] == False:
            lines.append(
                "  - La carpeta no existe: el sitio la crea al registrar su primer error. Si el sitio ya registró errores antes, "
                "`storage_path` apunta a otra carpeta."
            )
    else:
        lines.append(
            "El sitio registró estos errores en %s desde que comenzó la corrida. Cada uno figura también como fricción alta; "
            "el archivo completo está en la carpeta `%s`." % (server_errors["folder"], constants.SERVER_ERROR_COPY_FOLDER)
        )
        lines.append("")
        for error in server_errors["errors"]:
            lines.append("- **%s** (cuenta: %s)" % (error["file"], _user_label(error["user"])))
            lines.append("  - Dirección: %s" % error["url"])
            lines.append("  - Descripción: %s" % error["description"])
            lines.append("  - Origen: %s" % error["source"])
            lines.append("  - Copia: `%s`" % error["copy"])
    if server_errors["omitted_in_cleanup"] > 0:
        lines.append("")
        lines.append(
            "Se omiten %d error/es registrados durante la limpieza final de lo creado por el escenario, que no es parte de lo evaluado."
            % server_errors["omitted_in_cleanup"]
        )
    lines.append("")
    return lines


def _user_label(user):
    if user == "":
        return "sin cuenta"
    return user


def _event_lines(events):
    if len(events) == 0:
        return ["- Sin errores."]
    lines = []
    for event in events:
        line = "- [%s] %s: %s %s" % (event["alias"], event["kind"], event["message"], event.get("url", ""))
        origin = event.get("origin", "")
        if origin != "" and origin != event.get("url", ""):
            line += " (pedido desde %s)" % origin
        lines.append(line)
    return lines


def _third_party_lines(third_party_events):
    """Los recursos de sitios ajenos que fallaron: no son hallazgos, pero explican estilos, tipografías o imágenes ausentes."""
    if len(third_party_events) == 0:
        return []
    lines = [
        "## Recursos de terceros con error",
        "",
        "Pedidos a sitios fuera de `allowed_hosts` que fallaron o respondieron con error. "
        "No son fallas de la aplicación ni generan hallazgos, pero pueden explicar estilos, tipografías o imágenes ausentes.",
        "",
    ]
    lines.extend(_event_lines(third_party_events))
    lines.append("")
    return lines


def _write_server_error_copies(run_dir, server_errors):
    """El archivo completo de cada error viaja con la evidencia: el informe solo resume su descripción."""
    if server_errors is None:
        return
    for error in server_errors["errors"]:
        target = run_dir / error["copy"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(error["text"], encoding="utf-8")


def _server_errors_for_manifest(server_errors):
    if server_errors is None:
        return None
    described = dict(server_errors)
    described["errors"] = []
    for error in server_errors["errors"]:
        without_text = dict(error)
        del without_text["text"]
        described["errors"].append(without_text)
    return described


def write_run_files(run_dir, info, recorder, events, failure, context_markdown):
    run_dir = Path(run_dir)
    _write_server_error_copies(run_dir, info.get("server_errors"))
    (run_dir / REPORT).write_text(build_report_markdown(info, recorder, events, failure), encoding="utf-8")
    (run_dir / FUNCTIONAL_CONTEXT).write_text(context_markdown, encoding="utf-8")
    prompt = (RESOURCES / EVALUATOR_PROMPT).read_text(encoding="utf-8")
    prompt = prompt.replace("{{APLICACION}}", info["application"])
    (run_dir / EVALUATOR_PROMPT).write_text(prompt, encoding="utf-8")
    write_json(run_dir / CONSOLE_AND_NETWORK, events)
    manifest = {
        "scenario_id": info["scenario_id"],
        "goal": info["goal"],
        "started": info["started"],
        "datasets": info["datasets"],
        "accounts": info["accounts"],
        "natural_key": info["natural_key"],
        "simulated_now": info["simulated_now"],
        "sensitive": info["sensitive"],
        "spec_refs": info["spec_refs"],
        "environment": info.get("environment"),
        "application": info["application"],
        "device": info.get("device"),
        "expected_statuses": info.get("expected_statuses", []),
        "mechanical_verdict": mechanical_verdict(recorder, failure),
        "failure": failure,
        "warnings": recorder.warnings,
        "frictions": recorder.frictions,
        "task_costs": recorder.task_costs,
        "external_blocked": info.get("external_blocked", []),
        "server_errors": _server_errors_for_manifest(info.get("server_errors")),
        "setup": recorder.setup_notes,
        "starting_state": recorder.starting_state,
        "scenario_source": info.get("scenario_source"),
        "snapshots": [entry.to_dict() for entry in recorder.entries],
    }
    write_json(run_dir / MANIFEST, manifest)


def run_timestamp(moment=None):
    current = moment
    if current is None:
        current = datetime.now()
    return current.strftime("%Y%m%d-%H%M%S")


def _run_evidence_names(manifest):
    """Archivos de una corrida que van al evaluador; las imágenes, solo si el foco de la captura las pide."""
    names = [REPORT, FUNCTIONAL_CONTEXT, EVALUATOR_PROMPT]
    if manifest.get("scenario_source") is not None:
        names.append(manifest["scenario_source"])
    image_count = 0
    server_errors = manifest.get("server_errors")
    if server_errors is not None:
        for error in server_errors["errors"]:
            names.append(error["copy"])
    for snapshot in manifest["snapshots"]:
        for file_name in snapshot["files"]:
            is_image = file_name.endswith(".png")
            if is_image == False:
                names.append(file_name)
            elif snapshot["focus"] in ("visual", "both"):
                names.append(file_name)
                image_count += 1
    return names, image_count


def _instructions_text(manifests):
    template = (RESOURCES / constants.INSTRUCTIONS_FILE).read_text(encoding="utf-8")
    rows = []
    for folder, manifest in manifests:
        rows.append(
            "| `%s/` | %s | %s | %d |"
            % (folder, manifest["goal"], manifest["mechanical_verdict"], len(manifest.get("frictions", [])))
        )
    application = manifests[0][1].get("application", "la aplicación")
    return template.replace("{{CORRIDAS}}", "\n".join(rows)).replace("{{APLICACION}}", application)


def pack_runs(run_dirs, target, allow_sensitive=False):
    """Arma un zip con Instrucciones_IA.md en la raíz y una carpeta por corrida, listo para subir a un chat."""
    loaded = []
    for run_dir in run_dirs:
        run_path = Path(run_dir)
        manifest = json.loads((run_path / MANIFEST).read_text(encoding="utf-8"))
        if manifest["sensitive"] and allow_sensitive == False:
            raise ValueError(
                "La corrida es sensible: revísela o anonimícela antes de empaquetarla, o use --allow-sensitive."
            )
        loaded.append((run_path, manifest))

    total_bytes = 0
    total_files = 1
    total_images = 0
    target = Path(target)
    summaries = []
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for run_path, manifest in loaded:
            folder = "%s_%s" % (manifest["scenario_id"], run_path.name)
            summaries.append((folder, manifest))
            names, images = _run_evidence_names(manifest)
            total_images += images
            total_files += len(names)
            for name in names:
                archive.write(run_path / name, "%s/%s" % (folder, name))
                total_bytes += (run_path / name).stat().st_size
        archive.writestr(constants.INSTRUCTIONS_FILE, _instructions_text(summaries))
    return {
        "path": target,
        "files": total_files,
        "images": total_images,
        "bytes": total_bytes,
        "zip_bytes": target.stat().st_size,
    }


def pack_run(run_dir, allow_sensitive=False):
    """Paquete de una sola corrida, dentro de su propia carpeta."""
    return pack_runs([run_dir], Path(run_dir) / PACK, allow_sensitive=allow_sensitive)
