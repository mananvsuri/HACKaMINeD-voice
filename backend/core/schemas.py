from pydantic import BaseModel, ConfigDict, field_validator
from typing import List, Optional
from datetime import datetime

class MenuItemBase(BaseModel):
    name: str
    category: str
    food_cost: float
    selling_price: float

class MenuItemCreate(MenuItemBase):
    pass

class MenuItem(MenuItemBase):
    id: int
    model_config = ConfigDict(from_attributes=True)

class MenuItemInsights(BaseModel):
    id: int
    name: str
    category: str
    food_cost: float
    selling_price: float
    contribution_margin: float      # Selling Price - Food Cost
    margin_percentage: float        # (Margin / Selling Price) * 100
    sales_velocity: float           # volume / days
    total_revenue: float
    profitability_category: str     # Star, Plowhorse, Puzzle, Dog
    action_recommendation: str      # Keep, Reprice, Promote, Drop
    current_stock: int              # Mock current inventory count
    days_to_deplete: float          # Predictive inventory
    recommended_restock_quantity: int
    
class OrderItemBase(BaseModel):
    menu_item_id: int
    quantity: int = 1
    modifiers: Optional[str] = None
    name: Optional[str] = None

    # These items originate from a language model and round-trip through the
    # browser before hitting /confirm, so accept the loose shapes it produces
    # rather than rejecting the whole order with a 422.
    @field_validator("modifiers", mode="before")
    @classmethod
    def _coerce_modifiers(cls, value):
        if isinstance(value, (list, tuple)):
            return ", ".join(str(v) for v in value if v) or None
        if value is not None and not isinstance(value, str):
            return str(value)
        return value

    @field_validator("quantity", mode="before")
    @classmethod
    def _coerce_quantity(cls, value):
        if value is None or value == "":
            return 1
        return value

class OrderItemCreate(OrderItemBase):
    pass

class OrderItem(OrderItemBase):
    id: int
    order_id: int
    menu_item: Optional[MenuItem] = None
    model_config = ConfigDict(from_attributes=True)

class OrderBase(BaseModel):
    total_amount: float

class OrderCreate(OrderBase):
    items: List[OrderItemCreate]

class Order(OrderBase):
    id: int
    created_at: datetime
    items: List[OrderItem]
    model_config = ConfigDict(from_attributes=True)

# For AI Intent Return
class ParsedVoiceOrder(BaseModel):
    # Defaults rather than required fields: /confirm receives this payload back
    # from the browser, and a missing summary shouldn't fail a real order.
    intent: str = "ORDER"
    items: List[OrderItemBase] = []
    order_summary_text: str = ""
    estimated_total: float = 0.0

class ConversationMessage(BaseModel):
    role: str
    content: str
    
class ConversationRequest(BaseModel):
    audio: bytes # We'll handle via form-data in route, so this might be skipped, but for typed input
    chat_history: List[ConversationMessage] = []
    
class ConversationalVoiceOrder(BaseModel):
    ai_spoken_response: str
    intent: str = "ORDER"
    items: List[OrderItemBase] = []
    estimated_total: float = 0.0
    # Echoed back so the call UI can show what the customer said.
    user_transcript: str = ""
