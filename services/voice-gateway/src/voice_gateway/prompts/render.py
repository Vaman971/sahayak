from datetime import datetime
from zoneinfo import ZoneInfo

from jinja2 import Environment, PackageLoader, StrictUndefined

KEYTERMS = (
    "Goa", "Anjuna", "Palolem", "Baga", "Manali", "Shimla", "Jaipur", "Udaipur", "Rishikesh",
    "Coorg", "Ooty", "Munnar", "Alleppey", "Hampi", "Gokarna", "Pondicherry", "Darjeeling",
    "itinerary", "budget", "homestay", "hostel", "veg", "sunset cruise",
)  # fmt: skip

_env = Environment(
    loader=PackageLoader("voice_gateway", "prompts/templates"),
    undefined=StrictUndefined,  # a missing variable is an error, not an empty string
    trim_blocks=True,
    lstrip_blocks=True,
)


def render(template: str, **context: object) -> str:
    today = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%A, %d %B %Y")
    return _env.get_template(template).render(today=today, **context).strip()
