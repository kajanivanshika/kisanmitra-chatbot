"""
KisanMitra Chatbot Backend — Agriculture Scope Guard.

The scope guard is the first gate every incoming question passes through
**before** any call to Gemini is made.  Its sole responsibility is to decide
whether a question falls within KisanMitra AI's agricultural domain.

Design
------
The guard uses a two-pass keyword approach:

1. **Agriculture signal check** — if the question contains one or more
   strong agriculture-related keywords, it is allowed through immediately.
2. **Off-topic pattern check** — if no agriculture signal is detected AND
   the question matches a known off-topic pattern, it is rejected.
3. **Default: allow** — ambiguous questions that match neither list are
   allowed through to Gemini.  This is intentional: a false-positive block
   (refusing a legitimate farming question) is worse than a false-negative
   (letting an edge-case through).

This logic runs entirely in Python with no external API calls, so it adds
negligible latency per request.

Classes
-------
:class:`AgricultureScopeGuard`
    Stateless guard with a single public method :meth:`is_agriculture_related`.
"""

from __future__ import annotations

import re

# ─────────────────────────────────────────────────────────────────────────────
# Agriculture keyword set — Pass 1
# ─────────────────────────────────────────────────────────────────────────────

_AGRICULTURE_KEYWORDS: frozenset[str] = frozenset(
    {
        # ── Crops & produce ───────────────────────────────────────────────────
        "crop", "farm", "farmer", "kisan", "agriculture", "horticulture",
        "agronomy", "cultivation",
        "paddy", "rice", "wheat", "maize", "corn", "barley", "millet", "sorghum",
        "cotton", "sugarcane", "soybean", "groundnut", "mustard", "sunflower",
        "jute", "tobacco", "flax",
        "tomato", "potato", "onion", "garlic", "chilli", "pepper", "brinjal",
        "eggplant", "cauliflower", "cabbage", "spinach", "okra", "bitter gourd",
        "bottle gourd", "pumpkin", "cucumber", "carrot", "radish", "beetroot",
        "mango", "apple", "banana", "grape", "orange", "lemon", "guava",
        "papaya", "pomegranate", "coconut", "jackfruit", "pineapple",
        "turmeric", "ginger", "cardamom", "coriander", "cumin", "fenugreek",
        "pulse", "lentil", "chickpea", "green gram", "black gram", "pigeon pea",
        # ── Growing & field operations ────────────────────────────────────────
        "harvest", "yield", "sow", "sowing", "planting", "transplant",
        "seedling", "nursery", "germination", "germinate", "sprouting",
        "pruning", "thinning", "topping", "earthing", "intercrop",
        "crop rotation", "cover crop", "green manure",
        "acre", "hectare", "field", "orchard", "vineyard", "greenhouse",
        "polyhouse", "net house",
        # ── Soil & water ──────────────────────────────────────────────────────
        "soil", "ph", "loam", "clay", "sandy", "erosion", "drainage",
        "compost", "vermicompost", "mulch", "mulching",
        "irrigation", "drip", "sprinkler", "furrow", "flood irrigation",
        "waterlogging", "drought",
        # ── Nutrients & fertilizers ───────────────────────────────────────────
        "fertilizer", "fertiliser", "manure", "organic", "npk", "urea", "dap",
        "potash", "micronutrient", "nitrogen", "phosphorus", "potassium",
        "calcium", "magnesium", "sulphur", "boron", "zinc", "iron deficiency",
        # ── Diseases, pests, and treatments ──────────────────────────────────
        "disease", "blight", "rust", "mold", "mould", "mildew", "rot", "wilt",
        "mosaic", "yellowing", "necrosis", "lesion", "canker", "scab",
        "fungus", "bacteria", "bacterial", "viral", "virus", "nematode",
        "pest", "insect", "aphid", "mite", "spider mite", "thrips", "whitefly",
        "locust", "armyworm", "stem borer", "fruit fly", "bollworm",
        "pesticide", "insecticide", "fungicide", "herbicide", "weedicide",
        "neem", "bio pesticide", "pheromone trap",
        # ── Weather & environment ─────────────────────────────────────────────
        "monsoon", "rainfall", "temperature", "humidity", "frost",
        "hailstorm", "heat stress", "cold stress", "season", "rabi", "kharif",
        # ── Seeds & varieties ─────────────────────────────────────────────────
        "seed", "variety", "hybrid", "gmo", "open pollinated", "heirloom",
        "breeder seed", "certified seed", "foundation seed",
        # ── Government & market ───────────────────────────────────────────────
        "pm-kisan", "pmfby", "subsidy", "krishi", "kisan credit", "msp",
        "minimum support price", "mandi", "agri market", "e-nam",
        "government scheme", "agricultural loan", "crop insurance",
        "kvk", "krishi vigyan kendra", "extension officer",
        # ── Animal husbandry & allied ─────────────────────────────────────────
        "animal husbandry", "livestock", "poultry", "dairy", "goat",
        "sheep", "cattle", "fishery", "aquaculture", "bee keeping",
        # ── Sustainable & misc ────────────────────────────────────────────────
        "sustainable", "natural farming", "organic farming", "zero budget",
        "dryland farming", "rainfed", "agroforestry", "silvi pastoral",
        "post harvest", "storage", "cold storage", "grading", "packaging",
    }
)

# ─────────────────────────────────────────────────────────────────────────────
# Off-topic compiled patterns — Pass 2
# ─────────────────────────────────────────────────────────────────────────────

_OFF_TOPIC_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in [
        # Programming / technology
        r"\b(write\s+(a\s+)?code|program\s+in|javascript|typescript|python\s+script"
        r"|html|css|sql\s+query|database\s+query|algorithm|debug\s+my"
        r"|function\s+in\s+\w+|variable|syntax\s+error|stack\s+overflow"
        r"|github|docker|kubernetes|machine\s+learning\s+model)\b",
        # Pure mathematics
        r"\b(calculus|algebra|geometry|trigonometry|differential\s+equation"
        r"|integral|derivative|matrix\s+multiplication|linear\s+programming"
        r"|binomial\s+theorem|probability\s+distribution)\b",
        # Entertainment
        r"\b(movie|film|actor|actress|director|cinema|song|lyrics|album"
        r"|musician|concert|celebrity|cricket\s+(score|match|team)"
        r"|football\s+(match|score)|sports\s+news|box\s+office)\b",
        # Politics
        r"\b(election\s+(result|date)|who\s+(won|is)\s+(the\s+)?(prime\s+minister"
        r"|president|cm|chief\s+minister)|political\s+party|parliament\s+session"
        r"|bjp|congress\s+party|vote\s+bank)\b",
        # Pure general knowledge / trivia
        r"\b(capital\s+of\s+\w+|who\s+invented|who\s+discovered"
        r"|tell\s+me\s+a\s+joke|write\s+a\s+(poem|story|essay|speech)"
        r"|translate\s+to|what\s+is\s+the\s+population\s+of"
        r"|history\s+of\s+\w+\s+country)\b",
    ]
)

# ─────────────────────────────────────────────────────────────────────────────
# Polite rejection message
# ─────────────────────────────────────────────────────────────────────────────

_REJECTION_MESSAGE: str = (
    "I'm KisanMitra AI, your dedicated agriculture assistant. "
    "I specialise in farming topics such as crop diseases, fertilizers, "
    "irrigation, pest management, soil health, and government agricultural "
    "schemes. I'm not able to answer questions outside of agriculture. "
    "Please feel free to ask me anything related to farming or crops!"
)


# ─────────────────────────────────────────────────────────────────────────────
# Guard class
# ─────────────────────────────────────────────────────────────────────────────


class AgricultureScopeGuard:
    """Stateless guard that enforces KisanMitra AI's agricultural scope.

    Call :meth:`is_agriculture_related` on every incoming question before
    forwarding the question to Gemini.  If the method returns ``False``,
    use :func:`get_rejection_message` to obtain the polite decline text to
    return to the user — do not call Gemini at all.

    The guard is intentionally lenient: ambiguous questions that do not
    clearly match either agriculture keywords or off-topic patterns are
    allowed through.  This avoids frustrating farmers who phrase questions
    in unusual ways.

    Example::

        guard = AgricultureScopeGuard()

        if not guard.is_agriculture_related("What is 2 + 2?"):
            return guard.get_rejection_message()
        # proceed to Gemini
    """

    def is_agriculture_related(self, question: str) -> bool:
        """Determine whether ``question`` falls within the agricultural domain.

        **Algorithm:**

        1. Normalise the question to lowercase.
        2. **Pass 1 — Agriculture signal:** tokenise the question and check
           whether any token (or bigram) matches the agriculture keyword set.
           If a match is found, return ``True`` immediately.
        3. **Pass 2 — Off-topic pattern:** test the normalised question against
           each compiled off-topic regex.  If a match is found, return
           ``False``.
        4. **Default:** return ``True`` (benefit of the doubt).

        Args:
            question: The farmer's question, already stripped of leading and
                trailing whitespace by the Pydantic model layer.

        Returns:
            ``True`` if the question should be forwarded to Gemini;
            ``False`` if it should be rejected with a polite scope message.
        """
        normalised = question.lower()

        # ── Pass 1: agriculture keyword signal ───────────────────────────────
        # Split into unigrams and also check consecutive bigrams so that
        # phrases like "crop rotation" or "drip irrigation" are matched.
        words = normalised.split()
        bigrams = [f"{words[i]} {words[i + 1]}" for i in range(len(words) - 1)]

        for token in words + bigrams:
            if token in _AGRICULTURE_KEYWORDS:
                return True

        # ── Pass 2: off-topic pattern match ──────────────────────────────────
        for pattern in _OFF_TOPIC_PATTERNS:
            if pattern.search(normalised):
                return False

        # ── Default: allow (ambiguous question) ──────────────────────────────
        return True

    def get_rejection_message(self) -> str:
        """Return the standardised polite rejection message.

        This message is returned to the user when :meth:`is_agriculture_related`
        returns ``False``.  It explains KisanMitra AI's scope and invites the
        user to ask farming-related questions instead.

        Returns:
            A polite, user-facing string explaining the scope limitation.
        """
        return _REJECTION_MESSAGE
