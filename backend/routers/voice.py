import json
import logging
import os
import tempfile
import uuid

from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException
from groq import APIStatusError
from sqlalchemy.orm import Session

from core.database import get_db
from core.models import MenuItem, Order, OrderItem
from core.schemas import ConversationalVoiceOrder, ParsedVoiceOrder, Order as OrderSchema
from services.ai_service import parse_order_intent, process_conversation_turn, transcribe_audio
from services.order_parsing import build_menu_context, normalize_items

logger = logging.getLogger("uvicorn.error")

router = APIRouter(
    prefix="/api/voice",
    tags=["voice"]
)

# A webm container with no real speech in it is only a few hundred bytes. Sending
# that to Whisper fails, and the call UI opens the mic automatically, so silent
# clips are common. Below this we answer conversationally instead of erroring.
MIN_AUDIO_BYTES = 1024

NOTHING_HEARD = "Sorry, I didn't catch that. Could you say it again?"


async def _save_upload(audio: UploadFile) -> tuple[str, int]:
    """Persist the upload to a temp file, returning its path and size."""
    payload = await audio.read()
    suffix = os.path.splitext(audio.filename or "")[1] or ".webm"
    path = os.path.join(tempfile.gettempdir(), f"{uuid.uuid4()}{suffix}")
    with open(path, "wb") as f:
        f.write(payload)
    return path, len(payload)


def _ai_error(exc: Exception) -> HTTPException:
    """Translate a Groq failure into something diagnosable from the browser."""
    if isinstance(exc, APIStatusError):
        detail = f"Groq API error ({exc.status_code})."
        body = getattr(exc, "body", None)
        if isinstance(body, dict):
            message = (body.get("error") or {}).get("message")
            if message:
                detail = f"Groq API error ({exc.status_code}): {message}"
        # 429 rate limit and 404 decommissioned model are the two the operator
        # most needs to see verbatim rather than as a generic 500.
        status = exc.status_code if exc.status_code in (401, 404, 413, 429) else 502
        return HTTPException(status_code=status, detail=detail)

    logger.exception("Voice pipeline failure")
    return HTTPException(status_code=500, detail=f"Could not process audio: {exc}")


@router.post("/order", response_model=ParsedVoiceOrder)
async def process_voice_order(
    audio: UploadFile = File(...),
    current_cart: str = Form("[]"),
    db: Session = Depends(get_db),
):
    """Handles audio upload, transcribes, and extracts structured items."""
    temp_path, size = await _save_upload(audio)

    try:
        menu_items = db.query(MenuItem).all()

        if size < MIN_AUDIO_BYTES:
            items, total = normalize_items(json.loads(current_cart or "[]"), menu_items)
            return ParsedVoiceOrder(
                intent="INFO", items=items, order_summary_text=NOTHING_HEARD, estimated_total=total
            )

        transcript = transcribe_audio(temp_path)
        parsed = parse_order_intent(transcript, build_menu_context(menu_items), current_cart)

        items, total = normalize_items(parsed.get("items"), menu_items)
        return ParsedVoiceOrder(
            intent=parsed.get("intent") or "ORDER",
            items=items,
            order_summary_text=parsed.get("order_summary_text") or "",
            estimated_total=total,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise _ai_error(exc)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


@router.post("/conversation", response_model=ConversationalVoiceOrder)
async def process_conversation(
    audio: UploadFile = File(...),
    chat_history: str = Form("[]"),
    current_cart: str = Form("[]"),
    db: Session = Depends(get_db),
):
    """Handles an ongoing conversational turn with context memory."""
    temp_path, size = await _save_upload(audio)

    try:
        menu_items = db.query(MenuItem).all()

        if size < MIN_AUDIO_BYTES:
            items, total = normalize_items(json.loads(current_cart or "[]"), menu_items)
            return ConversationalVoiceOrder(
                ai_spoken_response=NOTHING_HEARD,
                intent="INFO",
                items=items,
                estimated_total=total,
                user_transcript="",
            )

        transcript = transcribe_audio(temp_path)
        parsed = process_conversation_turn(
            transcript,
            json.loads(chat_history or "[]"),
            build_menu_context(menu_items),
            current_cart,
        )

        items, total = normalize_items(parsed.get("items"), menu_items)
        return ConversationalVoiceOrder(
            # Never return an empty string here: the frontend speaks this value.
            ai_spoken_response=parsed.get("ai_spoken_response") or "Sorry, could you repeat that?",
            intent=parsed.get("intent") or "ORDER",
            items=items,
            estimated_total=total,
            user_transcript=transcript,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise _ai_error(exc)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


@router.post("/text-order", response_model=ParsedVoiceOrder)
def process_text_order(payload: dict, db: Session = Depends(get_db)):
    """Fallback if user types the text instead of voice."""
    try:
        text = payload.get("text", "")
        current_cart = payload.get("current_cart", "[]")

        menu_items = db.query(MenuItem).all()
        parsed = parse_order_intent(text, build_menu_context(menu_items), current_cart)

        items, total = normalize_items(parsed.get("items"), menu_items)
        return ParsedVoiceOrder(
            intent=parsed.get("intent") or "ORDER",
            items=items,
            order_summary_text=parsed.get("order_summary_text") or "",
            estimated_total=total,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise _ai_error(exc)


@router.post("/confirm", response_model=OrderSchema)
def confirm_order(payload: ParsedVoiceOrder, db: Session = Depends(get_db)):
    """Saves the final parsed order into the database."""
    try:
        menu_items = db.query(MenuItem).all()
        items, total_amount = normalize_items(
            [item.model_dump() for item in payload.items], menu_items
        )

        if not items:
            raise HTTPException(
                status_code=400,
                detail="No valid menu items in this order, so there is nothing to save.",
            )

        db_order = Order(total_amount=total_amount)
        db.add(db_order)
        db.commit()
        db.refresh(db_order)

        for item in items:
            db.add(
                OrderItem(
                    order_id=db_order.id,
                    menu_item_id=item["menu_item_id"],
                    quantity=item["quantity"],
                    modifiers=item["modifiers"],
                )
            )

        db.commit()
        db.refresh(db_order)
        return db_order
    except HTTPException:
        raise
    except Exception as exc:
        db.rollback()
        logger.exception("Failed to save order")
        raise HTTPException(status_code=500, detail=f"Could not save order: {exc}")
