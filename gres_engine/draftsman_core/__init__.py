"""GRES Digital Draftsman core.

The package is intentionally isolated from the legacy analyzer so it can be
copied into a newer GRES codebase and connected through adapters.
"""

from .agent import DigitalDraftsman
from .models import ProjectSpec

__all__ = ["DigitalDraftsman", "ProjectSpec"]
