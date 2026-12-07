"""Fixed-plan campaign inference. Research prototype, not radiation qualification."""
from .exact import complete_interval, partial_interval, recovery_interval

__version__ = "0.0.2a2"
__all__ = ["complete_interval", "partial_interval", "recovery_interval"]
