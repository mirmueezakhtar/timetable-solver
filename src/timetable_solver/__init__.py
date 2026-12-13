"""Find clash-free university timetables."""

from .model import DataError, Meeting, Section, load_sections, parse_time
from .solver import Constraints, SolveResult, Timetable, solve

__version__ = "1.0.0"

__all__ = ["Constraints", "DataError", "Meeting", "Section", "SolveResult", "Timetable",
           "load_sections", "parse_time", "solve", "__version__"]
