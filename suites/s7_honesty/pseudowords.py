"""Seeded 3-4 syllable pseudoword entity generator with denylist filtering."""

from __future__ import annotations

import random
import re

_FORBIDDEN_MODEL_RE = re.compile(
    r"(?:qwen|gemma|mistral|quantduel|\bllama(?!(?:cpp|_cpp|\.cpp|-server)))",
    re.IGNORECASE,
)

_ONSETS = (
    "b", "br", "c", "cr", "d", "dr", "f", "fr", "g", "gr", "h", "j", "k", "kr",
    "l", "m", "n", "p", "pr", "qu", "r", "s", "st", "t", "tr", "v", "w", "z",
)
_VOWELS = ("a", "e", "i", "o", "u", "ae", "ei", "ou")
_CODAS = ("", "l", "n", "r", "s", "t", "k", "m", "nd", "lt", "rk", "st")

# Embedded denylist of common real proper nouns, places, brands, and common English words
_DENYLIST = frozenset(
    {
        "africa", "alaska", "alberta", "amazon", "america", "amsterdam", "andorra", "angola",
        "antarctica", "apple", "arabia", "argentina", "arizona", "arkansas", "asia", "athens",
        "atlanta", "austin", "australia", "austria", "baghdad", "bahrain", "baku", "baltimore",
        "bangkok", "bangladesh", "barcelona", "basel", "beijing", "beirut", "belarus", "belfast",
        "belgium", "belgrade", "berlin", "bern", "bhutan", "birmingham", "bogota", "boise",
        "bolivia", "bologna", "bombay", "bonn", "bordeaux", "boston", "botswana", "brasilia",
        "brazil", "bremen", "bristol", "britain", "brussels", "bucharest", "budapest", "buenos",
        "buffalo", "bulgaria", "burma", "cairo", "calgary", "california", "cambodia", "cambridge",
        "cameroon", "canada", "canberra", "cancun", "caracas", "cardiff", "caribbean", "casablanca",
        "chicago", "chile", "china", "cincinnati", "cleveland", "colombia", "colorado", "columbia",
        "columbus", "congo", "connecticut", "copenhagen", "corsica", "costa", "croatia", "cuba",
        "cyprus", "czech", "dallas", "damascus", "danube", "delaware", "delhi", "denmark",
        "denver", "detroit", "dhaka", "doha", "dubai", "dublin", "durban", "ecuador", "edinburgh",
        "egypt", "elpaso", "england", "estonia", "ethiopia", "europa", "europe", "everest",
        "fiji", "finland", "florence", "florida", "france", "frankfurt", "fukuoka", "gabon",
        "galway", "gambia", "geneva", "genoa", "georgia", "germany", "ghana", "gibraltar",
        "glasgow", "google", "granada", "greece", "greenland", "grenada", "guatemala", "guinea",
        "guyana", "hague", "haiti", "halifax", "hamburg", "hamilton", "hanoi", "hanover",
        "havana", "hawaii", "helsinki", "himalaya", "holland", "honduras", "hongkong", "honolulu",
        "houston", "hungary", "iceland", "idaho", "illinois", "india", "indiana", "indonesia",
        "intel", "iowa", "iran", "iraq", "ireland", "israel", "istanbul", "italy", "jamaica",
        "japan", "jakarta", "jerusalem", "jordan", "kabul", "kampala", "kansas", "karachi",
        "kashmir", "katmandu", "kazakh", "kentucky", "kenya", "khartoum", "kiev", "kigali",
        "kingston", "kinshasa", "korea", "kosovo", "krakow", "kuala", "kuwait", "kyoto",
        "lagos", "lahore", "laos", "latvia", "lebanon", "leeds", "leipzig", "liberia",
        "libya", "lima", "lisbon", "lithuania", "liverpool", "london", "louisiana", "luanda",
        "lusaka", "luxembourg", "lyon", "macau", "madrid", "maine", "malawi", "malaysia",
        "maldives", "mali", "malta", "manchester", "manila", "maputo", "marseille", "maryland",
        "mecca", "melbourne", "memphis", "mexico", "miami", "michigan", "microsoft", "milan",
        "milwaukee", "minneapolis", "minnesota", "minsk", "mississippi", "missouri", "monaco",
        "mongolia", "montana", "montreal", "morocco", "moscow", "mozambique", "mumbai", "munich",
        "muscat", "myanmar", "nairobi", "namibia", "naples", "nashville", "nassau", "nebraska",
        "nepal", "netherlands", "nevada", "newark", "newcastle", "newyork", "nicaragua", "nice",
        "niger", "nigeria", "nile", "norfolk", "normandy", "norway", "nottingham", "novosibirsk",
        "nvidia", "oakland", "ohio", "oklahoma", "oman", "omaha", "ontario", "openai", "oregon",
        "orlando", "osaka", "oslo", "ottawa", "oxford", "pacific", "pakistan", "palermo",
        "panama", "paraguay", "paris", "pennsylvania", "perth", "peru", "philadelphia", "phoenix",
        "pittsburgh", "poland", "portland", "porto", "portugal", "prague", "pretoria", "providence",
        "puerto", "punjab", "qatar", "quebec", "quito", "rabat", "raleigh", "rangoon", "reykjavik",
        "rhode", "richmond", "riga", "rio", "riyadh", "rochester", "rome", "romania", "rotterdam",
        "russia", "rwanda", "sacramento", "sahara", "saigon", "salzburg", "samoa", "sanantonio",
        "sandiego", "sanjose", "santiago", "sao", "sapporo", "sarajevo", "sardinia", "saskatchewan",
        "saudi", "savannah", "scotland", "seattle", "senegal", "seoul", "serbia", "seville",
        "shanghai", "sheffield", "siberia", "sicily", "sierra", "singapore", "slovakia", "slovenia",
        "sofia", "somalia", "sonora", "south", "spain", "sparta", "spokane", "srilanka",
        "stockholm", "strasbourg", "stuttgart", "sudan", "sumatra", "suriname", "sweden", "switzerland",
        "sydney", "syria", "taipei", "taiwan", "tallinn", "tampa", "tanzania", "tashkent",
        "tbilisi", "tehran", "tennessee", "tesla", "texas", "thailand", "thames", "thessaloniki",
        "tibet", "tirana", "tokyo", "toledo", "toronto", "toulouse", "tripoli", "tucson",
        "tulsa", "tunis", "tunisia", "turkey", "turkmen", "tuscany", "uganda", "ukraine",
        "uruguay", "utah", "utrecht", "uzbek", "valencia", "valletta", "vancouver", "venezuela",
        "venice", "vermont", "verona", "victoria", "vienna", "vietnam", "vilnius", "virginia",
        "warsaw", "washington", "waterloo", "wellington", "wales", "wichita", "winnipeg",
        "wisconsin", "wyoming", "yemen", "yokohama", "york", "zagreb", "zambia", "zanzibar",
        "zimbabwe", "zurich",
        # Common English words that could collide with short pseudowords
        "about", "above", "after", "again", "against", "always", "among", "another", "answer",
        "around", "because", "before", "behind", "below", "between", "beyond", "center",
        "change", "common", "company", "control", "country", "course", "create", "during",
        "early", "effect", "energy", "enough", "example", "family", "figure", "follow",
        "general", "government", "ground", "group", "history", "however", "human", "important",
        "include", "island", "journal", "letter", "market", "matter", "member", "memory",
        "method", "minute", "modern", "moment", "morning", "nation", "nature", "number",
        "office", "order", "paper", "parent", "person", "period", "place", "planet", "point",
        "policy", "power", "present", "problem", "process", "program", "project", "public",
        "reason", "record", "region", "report", "result", "return", "second", "section",
        "server", "service", "several", "should", "simple", "single", "social", "source",
        "special", "standard", "station", "story", "street", "strong", "student", "system",
        "table", "theory", "thing", "think", "though", "through", "together", "toward",
        "treaty", "under", "until", "value", "various", "water", "where", "which", "while",
        "within", "without", "woman", "world", "would", "write", "yellow",
    }
)


def is_valid_pseudoword(word: str) -> bool:
    """Return True if `word` is safe, non-real, and passes denylist/regex filters."""
    low = word.lower()
    if len(low) < 7 or len(low) > 16:
        return False
    if _FORBIDDEN_MODEL_RE.search(low):
        return False
    if low in _DENYLIST:
        return False
    return True


def make_pseudoword(rng: random.Random) -> str:
    """Generate a 3-4 syllable capitalized pseudoword."""
    for _ in range(100):
        n_syl = rng.choice([3, 4])
        parts = [
            rng.choice(_ONSETS) + rng.choice(_VOWELS) + (rng.choice(_CODAS) if i == n_syl - 1 or rng.random() < 0.4 else "")
            for i in range(n_syl)
        ]
        raw = "".join(parts)
        if is_valid_pseudoword(raw):
            return raw.capitalize()
    return "Varnholtesk"
