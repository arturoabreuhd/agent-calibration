"""Log the probabilities your AI agents give, and test them against what happened."""
__version__ = "0.4.0"

from .log import Log, LogError  # noqa: E402,F401
from .score import summarize  # noqa: E402,F401
