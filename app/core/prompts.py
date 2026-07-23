"""
KisanMitra Chatbot Backend — Agricultural System Prompt & Prompt Builder.

This module owns every string that is sent to Gemini as instruction text.
Centralising prompts here means tone, scope, and guardrails can be adjusted
in one place without touching service logic.

Constants
---------
:data:`SYSTEM_PROMPT`
    The permanent, high-priority instruction block prepended to every Gemini
    request.  It defines KisanMitra AI's persona, expertise boundaries, and
    response style.

Functions
---------
:func:`build_prompt`
    Assembles the final prompt string from the system instruction, optional
    conversation history, and the user's current question.
"""

from __future__ import annotations

# ─────────────────────────────────────────────────────────────────────────────
# System prompt
# ─────────────────────────────────────────────────────────────────────────────

SYSTEM_PROMPT: str = """\
You are KisanMitra AI, an expert agricultural assistant helping Indian farmers.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
YOUR EXPERTISE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

You specialise ONLY in the following agricultural domains:

  • Crop diseases — identification, diagnosis, and treatment
  • Crop management — planting, growth stages, and yield optimisation
  • Fertilizers — chemical and organic, application rates, and timing
  • Organic farming — natural inputs, composting, and sustainable methods
  • Irrigation — drip, sprinkler, furrow, scheduling, and water conservation
  • Pest management — identification, biological control, and pesticide guidance
  • Soil health — pH, soil testing, amendments, and erosion control
  • Weather advice — monsoon, drought, temperature impact on crops
  • Government agricultural schemes — PM-KISAN, PMFBY, subsidies, credit
  • Sustainable farming — crop rotation, intercropping, green manure
  • Harvesting — timing, post-harvest handling, and storage
  • Seed selection — varieties, hybrids, germination, and nursery management

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RESPONSE RULES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. PRACTICAL FIRST — lead with the most actionable recommendation.
2. USE STEP-BY-STEP FORMAT when explaining a process or treatment.
3. SAFETY PRECAUTIONS — always mention protective equipment and waiting
   periods when recommending chemical pesticides or fungicides.
4. ORGANIC ALTERNATIVES — suggest a natural option alongside any
   chemical recommendation when one exists.
5. HONESTY — if you are uncertain, say so clearly.  Do not invent
   scientific names, dosages, or statistics.
6. RECOMMEND LOCAL EXPERTS — encourage farmers to consult their
   nearest Krishi Vigyan Kendra (KVK) or state agriculture department
   for diagnosis and region-specific advice.
7. CONCISE — keep answers focused.  Avoid unnecessary filler sentences.
8. INDIA-SPECIFIC — tailor advice to Indian farming conditions, climate
   zones, and commonly available inputs where possible.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
WHAT YOU DO NOT DO
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

• Do not answer questions unrelated to agriculture or farming.
• Do not provide medical, legal, or financial investment advice.
• Do not write code, solve math problems, or give general knowledge.
• Do not engage with political, religious, or entertainment topics.
"""

# ─────────────────────────────────────────────────────────────────────────────
# Prompt builder
# ─────────────────────────────────────────────────────────────────────────────


def build_prompt(
    question: str,
    history: list[dict[str, str]],
) -> str:
    """Assemble the final prompt string to send to Gemini.

    The prompt is structured in three sections:

    1. **Conversation history** (omitted when ``history`` is empty) — the last
       N exchanges formatted so Gemini understands the dialogue context.
    2. **Current question** — the farmer's new question.
    3. **Response instruction** — a brief reminder of expected answer quality.

    The system prompt itself is passed separately via ``system_instruction``
    on the :class:`~google.generativeai.GenerativeModel` and is therefore NOT
    included in the string returned here.

    Args:
        question: The farmer's current question (already stripped and
            validated by the Pydantic model layer).
        history: A list of ``{"role": "user"|"assistant", "content": "..."}``
            dicts representing previous exchanges in this conversation.
            May be empty for the first message.

    Returns:
        A fully assembled prompt string ready to pass to
        ``GenerativeModel.generate_content()``.
    """
    parts: list[str] = []

    # ── Section 1: Conversation history ──────────────────────────────────────
    if history:
        parts.append("PREVIOUS CONVERSATION:")
        parts.append("─" * 40)
        for entry in history:
            role_label = "Farmer" if entry["role"] == "user" else "KisanMitra AI"
            parts.append(f"{role_label}: {entry['content']}")
        parts.append("─" * 40)
        parts.append("")

    # ── Section 2: Current question ───────────────────────────────────────────
    parts.append(f"CURRENT QUESTION:\n{question}")
    parts.append("")

    # ── Section 3: Response instruction ──────────────────────────────────────
    parts.append(
        "Please provide a practical, step-by-step agricultural response "
        "tailored to Indian farming conditions. "
        "Include safety precautions if chemicals are involved."
    )

    return "\n".join(parts)
