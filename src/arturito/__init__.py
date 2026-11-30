"""Arturito: harness de integración visual-cualitativo. Lo propio de cada sitio vive en su adaptador."""

from .application import Application
from .checks import SEVERITY_HIGH, SEVERITY_LOW, SEVERITY_MEDIUM, Finding
from .scenario import Scenario, Screen
from .session import UserSession

__all__ = ["Application", "Scenario", "Screen", "UserSession", "Finding", "SEVERITY_HIGH", "SEVERITY_MEDIUM", "SEVERITY_LOW"]
