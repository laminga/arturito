"""Resolución de `spec_refs` contra las pautas funcionales y armado de functional_context.md."""

import re
from pathlib import Path

from .errors import SpecRefError

HEADING_PATTERN = re.compile(r"^(#{1,6})\s+(.*?)\s*$")


def slugify(heading):
    """Ancla al estilo GitHub: minúsculas, sin puntuación, espacios a guiones."""
    text = heading.strip().lower()
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)
    return re.sub(r"\s", "-", text)


def split_sections(markdown):
    """Devuelve (slug, nivel, título, texto) por cada encabezado, ignorando bloques de código."""
    sections = []
    lines = markdown.splitlines()
    inside_code = False
    current = None
    for line in lines:
        if line.strip().startswith("```"):
            inside_code = inside_code == False
        match = None
        if inside_code == False:
            match = HEADING_PATTERN.match(line)
        if match is not None:
            if current is not None:
                sections.append(current)
            current = {"slug": slugify(match.group(2)), "level": len(match.group(1)), "title": match.group(2), "lines": [line]}
        elif current is not None:
            current["lines"].append(line)
    if current is not None:
        sections.append(current)
    return sections


def extract_section(markdown, slug):
    """El encabezado con ese ancla y todo lo que contiene hasta el próximo de igual o mayor jerarquía."""
    sections = split_sections(markdown)
    for index, section in enumerate(sections):
        if section["slug"] == slug:
            collected = list(section["lines"])
            for follower in sections[index + 1 :]:
                if follower["level"] <= section["level"]:
                    break
                collected.extend(follower["lines"])
            return "\n".join(collected).rstrip() + "\n"
    return None


class SpecResolver:
    def __init__(self, specs_dir, spec_map, glossary_references=()):
        self._specs_dir = Path(specs_dir)
        self._map = spec_map
        self._glossary_references = tuple(glossary_references)

    def _document_text(self, document_alias):
        documents = self._map.get("documents", {})
        if document_alias not in documents:
            raise SpecRefError(
                "Documento de especificación desconocido: '%s'. Si es un alias, debe figurar en el mapa de pautas del adaptador (documentos: %s)."
                % (document_alias, ", ".join(sorted(documents)))
            )
        path = self._specs_dir / documents[document_alias]
        if path.exists() == False:
            raise SpecRefError("No se encontró el documento de especificación %s." % path)
        return path.read_text(encoding="utf-8")

    def _canonical(self, reference):
        aliases = self._map.get("aliases", {})
        if reference in aliases:
            return aliases[reference]
        return reference

    def resolve(self, reference):
        """Texto de la sección referida. Una referencia inexistente es un error, nunca un silencio."""
        canonical = self._canonical(reference)
        document_alias, separator, slug = canonical.partition("#")
        if separator == "" or slug == "":
            raise SpecRefError("Referencia inválida '%s': debe tener la forma documento#ancla." % reference)
        text = extract_section(self._document_text(document_alias), slug)
        if text is None:
            raise SpecRefError("La referencia '%s' no corresponde a ningún encabezado de '%s'." % (reference, document_alias))
        return text

    def validate_all(self, references):
        for reference in references:
            self.resolve(reference)

    def build_context(self, references):
        """Contenido de functional_context.md: glosario de roles y solo las secciones referenciadas."""
        parts = ["# Contexto funcional\n"]
        if len(self._glossary_references) > 0:
            parts.append("## Glosario de roles y permisos\n")
            for reference in self._glossary_references:
                parts.append(self.resolve(reference))
        parts.append("\n## Reglas referenciadas por el escenario\n")
        first_reference = {}
        for reference in references:
            canonical = self._canonical(reference)
            if canonical not in first_reference:
                first_reference[canonical] = reference
                parts.append("<!-- spec: %s -->\n" % reference)
                parts.append(self.resolve(reference))
            else:
                parts.append(
                    "<!-- spec: %s: es la misma sección que %s, ya incluida más arriba -->\n" % (reference, first_reference[canonical])
                )
        return "\n".join(parts)
