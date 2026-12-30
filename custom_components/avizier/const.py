"""Constante."""

DOMAIN = "avizier"

CONF_CODE = "code"
CONF_RESEND = "resend"
CONF_SESSION_ID = "session_id"
CONF_TWO_FACTOR_KEY = "two_factor_key"
CONF_UNITS = "units"
CONF_INTERVAL_HOURS = "interval_hours"
CONF_SERIALS = "serials"
CONF_LANGUAGE = "language"

# „auto” urmează limba setată în Home Assistant.
LANGUAGE_AUTO = "auto"
LANGUAGES = [LANGUAGE_AUTO, "ro", "en"]

DEFAULT_INTERVAL_HOURS = 12
MIN_INTERVAL_HOURS = 6
MAX_INTERVAL_HOURS = 24

# Peste atâtea unități (ex. acces de administrator) nu le mai preselectăm pe toate.
PRESELECT_LIMIT = 10
