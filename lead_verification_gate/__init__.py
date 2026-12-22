"""Lead Verification Gate: check an inbound lead against live public evidence."""
from .lead_check import VERSION, check_lead, load_history, parse_eml

__version__ = VERSION
__all__ = ["check_lead", "load_history", "parse_eml", "__version__"]
