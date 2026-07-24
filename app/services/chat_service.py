"""
KisanMitra Chatbot Backend — Chat Service (Phase 2).

:class:`ChatService` is the **single point of contact** between the API layer
and Google Gemini.  In Phase 2 it orchestrates six responsibilities:

1. **Scope guard** — rejects non-agricultural questions before any Gemini
   call is made, returning a polite explanation instead.
2. **Conversation history** — retrieves or creates the in-memory history for
   the supplied ``conversation_id`` and injects it into the prompt.
3. **Prompt engineering** — assembles a structured prompt (system + history +
   question) via :func:`~app.core.prompts.build_prompt`.
4. **Gemini inference** — calls the Gemini API inside
   :func:`asyncio.to_thread` so the async event loop is never blocked.
5. **Response classification** — classifies the answer into an agricultural
   category and assigns a confidence level using keyword heuristics.
6. **History persistence** — appends the completed Q–A exchange to the
   conversation store so future turns include it.

Usage::

    service = ChatService()
    result = await service.answer_question(
        question="How do I treat tomato blight?",
        conversation_id=None,
    )
    # result.answer, result.category, result.confidence, result.conversation_id
"""

from __future__ import annotations

import asyncio
import logging

from google import genai
from google.genai import types as genai_types

from app.core.config import settings
from app.core.exceptions import GeminiServiceError
from app.core.prompts import SYSTEM_PROMPT, build_prompt
from app.services.conversation_store import ConversationId, conversation_store
from app.services.scope_guard import AgricultureScopeGuard

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Category classification: keyword sets keyed by category label.
# Checked in priority order — the first match wins.
# ─────────────────────────────────────────────────────────────────────────────

_CATEGORY_KEYWORDS: list[tuple[str, frozenset[str]]] = [
    (
        "Disease",
        frozenset(
            {
                "disease", "blight", "rust", "mold", "mould", "mildew", "rot",
                "wilt", "mosaic", "fungus", "fungal", "bacterial", "viral",
                "virus", "bacteria", "necrosis", "lesion", "canker", "scab",
                "yellowing", "spotting", "alternaria", "phytophthora",
                "fusarium", "cercospora", "pythium", "powdery", "downy",
                "anthracnose", "damping off",
            }
        ),
    ),
    (
        "Pest",
        frozenset(
            {
                "pest", "insect", "aphid", "mite", "spider mite", "thrips",
                "whitefly", "locust", "armyworm", "stem borer", "fruit fly",
                "bollworm", "mealybug", "scale insect", "grasshopper",
                "nematode", "termite", "leafhopper", "cutworm",
                "pesticide", "insecticide", "miticide", "neem oil",
                "pheromone trap", "bio pesticide",
            }
        ),
    ),
    (
        "Fertilizer",
        frozenset(
            {
                "fertilizer", "fertiliser", "manure", "compost", "npk",
                "urea", "dap", "potash", "nitrogen", "phosphorus", "potassium",
                "micronutrient", "zinc", "boron", "iron", "calcium", "sulphur",
                "organic manure", "green manure", "vermicompost",
                "soil amendment", "nutrient deficiency",
            }
        ),
    ),
    (
        "Irrigation",
        frozenset(
            {
                "irrigation", "drip", "sprinkler", "furrow", "flood",
                "water", "watering", "moisture", "waterlogging", "drainage",
                "mulching", "water conservation", "rain water", "scheduling",
                "deficit irrigation", "micro irrigation",
            }
        ),
    ),
    (
        "Soil",
        frozenset(
            {
                "soil", "ph", "loam", "clay", "sandy", "erosion", "drainage",
                "organic matter", "soil test", "soil health", "salinity",
                "alkaline", "acidic", "texture", "structure", "tilth",
                "subsoil", "topsoil",
            }
        ),
    ),
    (
        "Weather",
        frozenset(
            {
                "weather", "monsoon", "rainfall", "temperature", "humidity",
                "frost", "hailstorm", "heat stress", "cold stress", "drought",
                "flood", "climate", "season", "rabi", "kharif", "zaid",
                "forecast", "rain",
            }
        ),
    ),
    (
        "Government Scheme",
        frozenset(
            {
                "pm-kisan", "pmfby", "subsidy", "scheme", "government",
                "loan", "insurance", "credit", "kisan credit card", "msp",
                "minimum support price", "mandi", "e-nam", "kvk",
                "krishi vigyan", "nabard", "rkvy", "atma",
            }
        ),
    ),
    (
        "Crop Management",
        frozenset(
            {
                "harvest", "yield", "sow", "sowing", "planting", "transplant",
                "seedling", "nursery", "germination", "pruning", "thinning",
                "crop rotation", "intercrop", "variety", "hybrid", "seed",
                "spacing", "trellis", "staking", "mulch", "cover crop",
                "post harvest", "storage", "grading", "packaging",
            }
        ),
    ),
]

# ─────────────────────────────────────────────────────────────────────────────
# Confidence heuristics
# ─────────────────────────────────────────────────────────────────────────────

_UNCERTAINTY_PHRASES: frozenset[str] = frozenset(
    {
        "i'm not sure", "i am not sure", "i don't know", "i do not know",
        "i'm uncertain", "i am uncertain", "i cannot say", "i can't say",
        "it's unclear", "it is unclear", "consult a", "consult an",
        "seek professional", "please verify", "not certain",
    }
)

_HIGH_CONFIDENCE_MIN_LENGTH: int = 300
_MEDIUM_CONFIDENCE_MIN_LENGTH: int = 120


class ServiceResult:
    """Container for the enriched result returned by :class:`ChatService`.

    Attributes:
        answer: The AI-generated or scope-rejection text.
        category: The classified agricultural category.
        confidence: ``"High"``, ``"Medium"``, or ``"Low"``.
        conversation_id: The conversation UUID (existing or newly generated).
    """

    __slots__ = ("answer", "category", "confidence", "conversation_id")

    def __init__(
        self,
        answer: str,
        category: str,
        confidence: str,
        conversation_id: str,
    ) -> None:
        self.answer = answer
        self.category = category
        self.confidence = confidence
        self.conversation_id = conversation_id


class ChatService:
    """Orchestrates scope checking, conversation history, Gemini inference,
    and response classification for a single chat exchange.

    This class abstracts all Gemini SDK interactions so no other module
    imports ``google.generativeai`` directly.

    Attributes:
        _model: The configured :class:`genai.GenerativeModel` instance,
            created once and reused for all requests handled by this instance.
        _guard: The :class:`~app.services.scope_guard.AgricultureScopeGuard`
            instance used to filter non-agricultural questions.

    Lifecycle
    ---------
    The class is instantiated per request by the FastAPI dependency
    :func:`~app.api.routes.chat.get_chat_service`.  The Gemini SDK is
    configured inside ``__init__`` on each instantiation (cheap: no network
    call is made during construction).
    """

    def __init__(self) -> None:
        """Initialise the Gemini SDK client and supporting services.

        Creates a :class:`google.genai.Client` instance using the API key
        from settings.  No network call is made during construction — the
        client is lazy and only contacts the API on the first
        :meth:`_call_gemini` invocation.

        Raises:
            :class:`~app.core.exceptions.GeminiServiceError`: If the client
                cannot be created (e.g. missing or malformed API key).
        """
        try:
            api_key = settings.gemini_api_key.get_secret_value()

            # google-genai SDK: Client-based pattern (replaces genai.configure)
            self._client: genai.Client = genai.Client(api_key=api_key)

            # Store generation config once; reused on every call.
            self._gen_config: genai_types.GenerateContentConfig = (
                genai_types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    max_output_tokens=settings.gemini_max_output_tokens,
                    temperature=0.4,   # Factual but natural-sounding
                    top_p=0.9,
                    top_k=40,
                )
            )
            self._guard = AgricultureScopeGuard()

        except Exception as exc:
            logger.error("Gemini SDK initialisation failed: %s", exc)
            raise GeminiServiceError(
                "Failed to initialise the Gemini SDK.",
                detail=str(exc),
            ) from exc

    # ─── Public API ───────────────────────────────────────────────────────────

    async def answer_question(
        self,
        question: str,
        conversation_id: ConversationId | None,
    ) -> ServiceResult:
        """Process a farming question end-to-end and return an enriched result.

        **Processing pipeline:**

        1. Log the incoming request.
        2. Resolve or generate the ``conversation_id``.
        3. Run the agriculture scope guard.  If the question is off-topic,
           return a polite rejection immediately without calling Gemini.
        4. Retrieve conversation history from the store.
        5. Build the full prompt (system + history + question).
        6. Call Gemini inside :func:`asyncio.to_thread`.
        7. Classify the response category and confidence.
        8. Persist the exchange in the conversation store.
        9. Log success and return the :class:`ServiceResult`.

        Args:
            question: The farmer's question (stripped and validated by Pydantic).
            conversation_id: Optional existing conversation UUID.  ``None``
                triggers a new conversation.

        Returns:
            A :class:`ServiceResult` containing the answer, category,
            confidence, and conversation_id.

        Raises:
            :class:`~app.core.exceptions.GeminiServiceError`: If the Gemini
                API call fails or returns an unusable response.
        """
        # ── Step 1: Resolve conversation ID ──────────────────────────────────
        cid, history = conversation_store.get_or_create(conversation_id)

        logger.info(
            "Request received | conversation_id=%s | question_length=%d",
            cid,
            len(question),
        )

        # ── Step 2: Agriculture scope guard ───────────────────────────────────
        if not self._guard.is_agriculture_related(question):
            logger.info(
                "Scope guard blocked non-agricultural question | conversation_id=%s",
                cid,
            )
            rejection = self._guard.get_rejection_message()
            return ServiceResult(
                answer=rejection,
                category="General Agriculture",
                confidence="High",  # The rejection itself is always correct
                conversation_id=cid,
            )

        # ── Step 3: Build prompt ───────────────────────────────────────────────
        prompt = build_prompt(question=question, history=history)

        # ── Step 4: Call Gemini ────────────────────────────────────────────────
        raw_answer = await self._call_gemini(prompt=prompt, cid=cid)

        # ── Step 5: Classify and assess confidence ────────────────────────────
        category = self._classify_category(question=question, answer=raw_answer)
        confidence = self._determine_confidence(answer=raw_answer)

        logger.info(
            "Gemini response OK | conversation_id=%s | category=%s | confidence=%s",
            cid,
            category,
            confidence,
        )

        # ── Step 6: Persist exchange ──────────────────────────────────────────
        conversation_store.append(
            conversation_id=cid,
            question=question,
            answer=raw_answer,
        )

        return ServiceResult(
            answer=raw_answer,
            category=category,
            confidence=confidence,
            conversation_id=cid,
        )

    # ─── Private helpers ──────────────────────────────────────────────────────

    async def _call_gemini(self, prompt: str, cid: str) -> str:
        """Call the Gemini API using the new ``google-genai`` SDK and return text.

        The synchronous ``client.models.generate_content`` method is executed
        inside :func:`asyncio.to_thread` so the async event loop is never
        blocked during the network round-trip.

        Args:
            prompt: The fully assembled prompt string.
            cid: The conversation ID (used only for log messages).

        Returns:
            The model's response text, stripped of leading/trailing whitespace.

        Raises:
            :class:`~app.core.exceptions.GeminiServiceError`: For network
                errors, blocked responses, or empty outputs.
        """
        try:
            response = await asyncio.to_thread(
                self._client.models.generate_content,
                model=settings.gemini_model,
                contents=prompt,
                config=self._gen_config,
            )
        except Exception as exc:
            logger.error(
                "Gemini API call failed | conversation_id=%s | error=%s",
                cid,
                exc,
            )
            raise GeminiServiceError(
                "The Gemini API request failed.",
                detail=str(exc),
            ) from exc

        # response.text raises ValueError when all candidates are blocked
        # by Gemini's safety filters.
        try:
            answer: str = response.text
        except (ValueError, AttributeError) as exc:
            candidates = getattr(response, "candidates", [])
            finish_reasons = [getattr(c, "finish_reason", "unknown") for c in candidates]
            logger.error(
                "Gemini response blocked | conversation_id=%s | finish_reasons=%s",
                cid,
                finish_reasons,
            )
            raise GeminiServiceError(
                "The AI model could not generate a response for this question.",
                detail=(
                    "Response may have been blocked by Gemini safety filters. "
                    f"Finish reasons: {finish_reasons}"
                ),
            ) from exc

        if not answer or not answer.strip():
            logger.error(
                "Gemini returned empty response | conversation_id=%s", cid
            )
            raise GeminiServiceError(
                "The AI model returned an empty response.",
                detail="Gemini produced no text output for the given question.",
            )

        return answer.strip()

    @staticmethod
    def _classify_category(question: str, answer: str) -> str:
        """Classify the answer into an agricultural category using keyword matching.

        Both the question and the answer are checked to maximise coverage.
        Categories are checked in priority order (most specific first) and
        the first match wins.  Falls back to ``"General Agriculture"`` if no
        keywords match.

        Args:
            question: The farmer's original question (lowercase check applied
                internally).
            answer: The AI-generated answer text (lowercase check applied
                internally).

        Returns:
            One of: ``"Disease"``, ``"Pest"``, ``"Fertilizer"``,
            ``"Irrigation"``, ``"Soil"``, ``"Weather"``,
            ``"Government Scheme"``, ``"Crop Management"``,
            ``"General Agriculture"``.
        """
        combined = (question + " " + answer).lower()
        for category, keywords in _CATEGORY_KEYWORDS:
            if any(kw in combined for kw in keywords):
                return category
        return "General Agriculture"

    @staticmethod
    def _determine_confidence(answer: str) -> str:
        """Assess the confidence level of an AI-generated answer.

        Uses two heuristics:

        1. **Uncertainty language** — if the answer contains phrases like
           "I'm not sure" or "consult a professional", confidence is ``"Low"``
           regardless of length.
        2. **Answer length** — longer, more detailed answers indicate higher
           model confidence:

           - ≥ 300 characters → ``"High"``
           - ≥ 120 characters → ``"Medium"``
           - < 120 characters → ``"Low"``

        Args:
            answer: The AI-generated answer text.

        Returns:
            One of: ``"High"``, ``"Medium"``, ``"Low"``.
        """
        lower_answer = answer.lower()

        # Uncertainty language overrides length-based confidence.
        if any(phrase in lower_answer for phrase in _UNCERTAINTY_PHRASES):
            return "Low"

        if len(answer) >= _HIGH_CONFIDENCE_MIN_LENGTH:
            return "High"
        if len(answer) >= _MEDIUM_CONFIDENCE_MIN_LENGTH:
            return "Medium"
        return "Low"
