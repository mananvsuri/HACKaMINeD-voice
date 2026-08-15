"""Turn raw model output into cart items the rest of the app can trust.

Even with strict schema decoding the model can still name a menu_item_id that
does not exist, so every parsed order goes through here before it reaches the
frontend or the database.
"""

from typing import Iterable


def normalize_items(raw_items: Iterable, menu_items: list) -> tuple[list, float]:
    """Clean model-produced items and compute the cart total.

    Drops items whose menu_item_id is not on the real menu, coerces loose types,
    fills in the display name, and returns the total for the surviving items so
    the price shown always matches the items shown.
    """
    item_map = {item.id: item for item in menu_items}

    cleaned = []
    total = 0.0

    for raw in raw_items or []:
        if not isinstance(raw, dict):
            continue

        try:
            menu_item_id = int(raw.get("menu_item_id"))
        except (TypeError, ValueError):
            continue

        menu_item = item_map.get(menu_item_id)
        if menu_item is None:
            # Hallucinated ID. Dropping it keeps the cart and the total honest.
            continue

        try:
            quantity = int(raw.get("quantity") or 1)
        except (TypeError, ValueError):
            quantity = 1
        quantity = max(1, quantity)

        modifiers = raw.get("modifiers")
        if isinstance(modifiers, (list, tuple)):
            modifiers = ", ".join(str(m) for m in modifiers if m) or None
        elif modifiers is not None and not isinstance(modifiers, str):
            modifiers = str(modifiers)
        if isinstance(modifiers, str) and not modifiers.strip():
            modifiers = None

        cleaned.append(
            {
                "menu_item_id": menu_item_id,
                "quantity": quantity,
                "modifiers": modifiers,
                "name": menu_item.name,
            }
        )
        total += menu_item.selling_price * quantity

    return cleaned, round(total, 2)


def build_menu_context(menu_items: list) -> str:
    """Render the menu for the system prompt."""
    return "\n".join(
        f"ID: {item.id} - Name: {item.name} - Category: {item.category} - Price: Rs.{item.selling_price}"
        for item in menu_items
    )
