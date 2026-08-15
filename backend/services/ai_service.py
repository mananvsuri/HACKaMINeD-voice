import json
import logging
import os
import re

from groq import APIStatusError, Groq
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("uvicorn.error")

# llama-3.3-70b-versatile was retired for free/developer tiers on 2026-08-16.
# gpt-oss-120b is Groq's recommended replacement and, unlike Llama 3.3, it
# supports strict JSON schema decoding, which is what keeps order parsing from
# intermittently returning unusable output.
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_TRANSCRIBE_MODEL = os.environ.get("GROQ_TRANSCRIBE_MODEL", "whisper-large-v3")

_client = None

# Item shape shared by both order-parsing calls.
_ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "menu_item_id": {"type": "integer"},
        "quantity": {"type": "integer"},
        "modifiers": {"type": "string"},
    },
    "required": ["menu_item_id", "quantity", "modifiers"],
    "additionalProperties": False,
}

ORDER_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": ["ORDER", "INFO", "COMPLAINT"]},
        "items": {"type": "array", "items": _ITEM_SCHEMA},
        "order_summary_text": {"type": "string"},
    },
    "required": ["intent", "items", "order_summary_text"],
    "additionalProperties": False,
}

CONVERSATION_SCHEMA = {
    "type": "object",
    "properties": {
        "ai_spoken_response": {"type": "string"},
        "intent": {"type": "string", "enum": ["ORDER", "INFO", "COMPLAINT"]},
        "items": {"type": "array", "items": _ITEM_SCHEMA},
    },
    "required": ["ai_spoken_response", "intent", "items"],
    "additionalProperties": False,
}


def get_client() -> Groq:
    """Build the Groq client on first use.

    Constructing it at import time would crash the whole app on boot when
    GROQ_API_KEY is missing, taking the dashboard down with it. Deferring the
    check keeps the non-AI endpoints working and surfaces a clear 503 instead.
    """
    global _client
    if _client is None:
        api_key = os.environ.get("GROQ_API_KEY")
        if not api_key:
            from fastapi import HTTPException

            raise HTTPException(
                status_code=503,
                detail="GROQ_API_KEY is not configured on the server, so AI features are unavailable.",
            )
        _client = Groq(api_key=api_key)
    return _client


def extract_json(raw: str) -> dict:
    """Parse JSON out of a model response.

    Strict schema mode makes this near-redundant, but it still guards the
    fallback paths, where a model can wrap JSON in a code fence or add a
    sentence of preamble.
    """
    text = (raw or "").strip()

    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"```\s*$", "", text).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Last resort: take the outermost {...} block and ignore surrounding prose.
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            pass

    raise ValueError(f"Model did not return usable JSON. First 200 chars: {text[:200]!r}")


def _chat_json(messages: list, schema_name: str, schema: dict, temperature: float = 0.0) -> dict:
    """Call the model and return parsed JSON.

    Tries the strongest guarantee the model supports and degrades gracefully:
    strict schema decoding, then plain JSON mode, then unconstrained text run
    through `extract_json`. The fallbacks matter when GROQ_MODEL is pointed at
    a model without structured-output support.
    """
    client = get_client()
    attempts = [
        {
            "type": "json_schema",
            "json_schema": {"name": schema_name, "strict": True, "schema": schema},
        },
        {"type": "json_object"},
        None,
    ]

    last_error = None
    for response_format in attempts:
        kwargs = {
            "model": GROQ_MODEL,
            "messages": messages,
            "temperature": temperature,
        }
        if response_format is not None:
            kwargs["response_format"] = response_format

        try:
            response = client.chat.completions.create(**kwargs)
            return extract_json(response.choices[0].message.content)
        except APIStatusError as exc:
            # 400 usually means this model rejects the response_format we asked
            # for, so it is worth retrying with a weaker one. Anything else
            # (rate limit, auth, decommissioned model) should surface as-is.
            if exc.status_code != 400 or response_format is None:
                raise
            logger.warning(
                "%s rejected response_format=%s, falling back.",
                GROQ_MODEL,
                response_format.get("type"),
            )
            last_error = exc
        except (ValueError, json.JSONDecodeError) as exc:
            logger.warning("Unparseable model output, retrying with a weaker format: %s", exc)
            last_error = exc

    raise ValueError(f"Could not get JSON from {GROQ_MODEL}: {last_error}")


def transcribe_audio(file_path: str) -> str:
    """Uses Groq's whisper model to transcribe multilingual audio (Hinglish/Hindi/English)"""
    client = get_client()
    with open(file_path, "rb") as f:
        transcription = client.audio.transcriptions.create(
            file=f,
            model=GROQ_TRANSCRIBE_MODEL,
            prompt="The user is ordering food at a restaurant. Could be in Hindi, English, or Hinglish.",
        )
    return transcription.text


def parse_order_intent(transcript: str, menu_context: str, current_cart: str = "[]") -> dict:
    """Parses natural language intent into the structured order schema."""
    system_prompt = f"""
    You are an AI order taker for an Indian restaurant. 
    Analyze the user's input and extract the intent and order items.
    
    CRITICAL CUMULATIVE CART RULE:
    The `items` array you return MUST represent the ENTIRE RUNNING TOTAL CART for this customer.
    The customer's CURRENT CART is: {current_cart}
    
    1. If the user orders something new, ADD it to the CURRENT CART and return BOTH old and new items.
    2. If the user asks a question, says "Thank you", or says anything that doesn't add/remove food, you MUST still return exactly the CURRENT CART in the `items` array. NEVER return an empty array if they already ordered something.
    3. If they ask to remove an item, remove it from the cumulative list.
    
    Map the items strictly to the following menu. Do not hallucinate IDs or names.
    Only use menu_item_id values that appear in the menu below.
    Use an empty string for `modifiers` when the customer did not ask for anything special.
    If the user asks for the price of an item or general information, set intent to "INFO" and provide the answer in the order_summary_text.
    
    Menu:
    {menu_context}
    
    Respond with JSON matching this shape:
    {{
      "intent": "ORDER" or "INFO" or "COMPLAINT",
      "items": [
         {{ "menu_item_id": 1, "quantity": 2, "modifiers": "extra spicy" }}
      ],
      "order_summary_text": "Got it! Two Butter Chicken, extra spicy."
    }}
    """

    return _chat_json(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": transcript},
        ],
        schema_name="order_intent",
        schema=ORDER_SCHEMA,
        temperature=0.0,
    )


def process_conversation_turn(
    transcript: str, chat_history: list, menu_context: str, current_cart: str = "[]"
) -> dict:
    """Acts as a conversational agent that keeps track of previous turns."""
    system_prompt = f"""
    You are an AI order taker for an Indian restaurant. You are on a live phone call with a customer.
    Be polite, extremely concise (like a real human on the phone), and helpful.
    
    CRITICAL CUMULATIVE CART RULE:
    The `items` array you return MUST represent the ENTIRE RUNNING TOTAL CART for this customer over the whole conversation. 
    The customer's CURRENT CART is: {current_cart}
    
    1. If the user previously ordered "Butter Chicken", and now says "Add a garlic naan", you MUST return BOTH in the `items` array.
    2. If the user says "Thank you", asks a question, or says anything that doesn't add/remove food, you MUST still return ALL previously accumulated items. NEVER return an empty array if they already ordered something.
    3. If they ask to remove an item, remove it from the cumulative list.
    
    Keep the items strictly mapped to the following menu. Do not hallucinate IDs.
    Only use menu_item_id values that appear in the menu below.
    Use an empty string for `modifiers` when nothing special was requested.
    
    Menu:
    {menu_context}
    
    Respond with JSON matching this shape:
    {{
      "ai_spoken_response": "Got it, I've added a Butter Chicken to your order. Would you like anything else?",
      "intent": "ORDER" or "INFO" or "COMPLAINT",
      "items": [
         {{ "menu_item_id": 1, "quantity": 1, "modifiers": "" }}
      ]
    }}
    """

    messages = [{"role": "system", "content": system_prompt}]
    for msg in chat_history:
        role = "assistant" if msg.get("role") == "ai" else "user"
        messages.append({"role": role, "content": msg.get("content", "")})
    messages.append({"role": "user", "content": transcript})

    logger.debug("Conversation turn. Cart=%s Turns=%d", current_cart, len(chat_history))

    return _chat_json(
        messages,
        schema_name="conversation_turn",
        schema=CONVERSATION_SCHEMA,
        temperature=0.1,
    )
