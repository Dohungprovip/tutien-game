from pydantic import BaseModel, Field

class AuthBody(BaseModel):
    username: str = Field(min_length=3, max_length=20, pattern=r"^[A-Za-z0-9_\-]+$")
    password: str = Field(min_length=4, max_length=64)

class AdminLoginBody(BaseModel):
    username: str
    password: str

class ChangePasswordBody(BaseModel):
    current_password: str = Field(min_length=4, max_length=64)
    new_password: str = Field(min_length=4, max_length=64)

class AdminVipBody(BaseModel):
    days: int = Field(ge=0, le=36500)

class AdminItemBody(BaseModel):
    item: int | str
    quantity: int = Field(ge=1, le=999999999)
    purity_id: int | None = Field(default=None, ge=1, le=4)
    purity_percent: int | None = Field(default=None, ge=1, le=120)

class AdminCheckinBody(BaseModel):
    reward: dict = Field(default_factory=dict)
    purity_id: int = Field(default=1, ge=1, le=4)
    purity_percent: int = Field(default=20, ge=1, le=120)

class AdminBanBody(BaseModel):
    banned: int = Field(ge=0, le=1)
    reason: str = Field(default='', max_length=500)

class AdminIpBanBody(BaseModel):
    banned: int = Field(ge=0, le=1)
    reason: str = Field(default='', max_length=500)

class AdminDeleteBody(BaseModel):
    confirm: str = Field(default='', max_length=50)

class AdminSettingsBody(BaseModel):
    exp_percent: int | None = Field(default=None, ge=0, le=10000)
    maintenance_mode: int | None = Field(default=None, ge=0, le=1)
    maintenance_message: str | None = Field(default=None, max_length=500)

class CharacterCreateBody(BaseModel):
    ten: str = Field(min_length=2, max_length=24)
    gioi_tinh: int = Field(ge=0, le=1)

class KeyBody(BaseModel):
    key: str

class SkillEquipBody(BaseModel):
    key: str
    equipped: bool

class SkillBranchBody(BaseModel):
    key: str = Field(min_length=1, max_length=160)
    branch: str = Field(min_length=1, max_length=32)

class ManualActivateBody(BaseModel):
    manual_id: int = Field(ge=1)

class SectCreateBody(BaseModel):
    name: str = Field(min_length=3, max_length=30)

class SectJoinBody(BaseModel):
    sect_id: int

class SectApprovalToggleBody(BaseModel):
    enabled: bool

class SectApplicationBody(BaseModel):
    application_id: int

class SectMemberRoleBody(BaseModel):
    target_id: int
    role: int = Field(ge=0, le=2)

class SectMemberTargetBody(BaseModel):
    target_id: int


class SectDonateBody(BaseModel):
    vp_id: int
    amount: int

class SectItemContributeBody(BaseModel):
    vp_key: str
    quantity: int = Field(ge=1, le=999999)

class SectTreasureListBody(BaseModel):
    kho_uid: str
    quantity: int = Field(ge=1, le=999999)
    price: int = Field(ge=1, le=2_000_000_000)

class SectTreasureBuyBody(BaseModel):
    listing_id: int
    quantity: int = Field(default=1, ge=1, le=999999)

class SkillUseBody(BaseModel):
    key: str

class CombatItemBody(BaseModel):
    item_id: str

class ShopBuyBody(BaseModel):
    shop_id: int
    quantity: int = Field(default=1, ge=1, le=10000)

class RetreatBody(BaseModel):
    minutes: int = Field(ge=240, le=480)

class MapMoveBody(BaseModel):
    ban_do_id: int

class DungeonChooseBuffBody(BaseModel):
    buff_key: str

class SocialRequestBody(BaseModel):
    target_id: int
    loai_quan_he: int = Field(ge=0, le=1)

class SocialActionBody(BaseModel):
    request_id: int

class EnemyBody(BaseModel):
    target_id: int

class RemoveRelationBody(BaseModel):
    target_id: int
    loai_quan_he: int = Field(ge=0, le=2)

class WorldChatBody(BaseModel):
    noi_dung: str = Field(min_length=1, max_length=200)

class PrivateChatBody(BaseModel):
    noi_dung: str = Field(min_length=1, max_length=300)

class SectChatBody(BaseModel):
    noi_dung: str = Field(min_length=1, max_length=300)

class AdminEventStartBody(BaseModel):
    key: str
    hours: float = Field(gt=0, le=720)
    linh_can_yeu_cau: list[str] = Field(default_factory=list, max_length=2)
    atk_bonus_percent: float | None = Field(default=None, ge=0, le=1000)
    hp_bonus_percent: float | None = Field(default=None, ge=0, le=1000)
    def_bonus_percent: float | None = Field(default=None, ge=0, le=1000)
    exp_bonus_percent: float | None = Field(default=None, ge=0, le=10000)
    cultivation_penalty_percent: float | None = Field(default=None, ge=0, le=100)
    kill_target: int | None = Field(default=None, ge=1000, le=2_000_000_000)

class AdminEventStopBody(BaseModel):
    key: str | None = None

class AuctionCreateBody(BaseModel):
    vp_key: str = Field(min_length=1, max_length=128)
    quantity: int = Field(default=1, ge=1, le=999999)

class AuctionBidBody(BaseModel):
    auction_id: int
    currency_vp_id: int
    amount: int = Field(ge=1, le=9_000_000_000_000_000_000)

class NtExchangeBody(BaseModel):
    amount: int = Field(ge=1, le=9_000_000_000)

class NtShopBuyBody(BaseModel):
    listing_id: int
    quantity: int = Field(default=1, ge=1, le=999999)

class NtVipBuyBody(BaseModel):
    package_id: int = Field(ge=1, le=3)

class AdminNtShopBody(BaseModel):
    item: int | str
    price_nt: int = Field(ge=1, le=9_000_000_000)
    stock: int = Field(ge=0, le=999_999_999)
    purity_id: int = Field(default=1, ge=1, le=4)
    purity_percent: int = Field(default=20, ge=1, le=120)
    is_public: int = Field(default=0, ge=0, le=1)
    listing_id: int | None = None

class TradeRequestBody(BaseModel):
    target_id: int

class TradeItemBody(BaseModel):
    vp_key: str = Field(min_length=1, max_length=160)
    quantity: int = Field(default=1, ge=1, le=999999)

class TradeEscrowBody(BaseModel):
    escrow_id: int = Field(ge=1)

class RaidBody(BaseModel):
    target_id: int

class PvpSkillBody(BaseModel):
    key: str

class AlchemyIngredientBody(BaseModel):
    vp_key: str
    so_luong: int = Field(ge=1, le=9999)

class InventoryUseBody(BaseModel):
    vp_key: str

class SellItemBody(BaseModel):
    vp_key: str
    location_key: str
    quantity: int = Field(default=1, ge=1, le=10000)

class ForgingIngredientBody(BaseModel):
    vp_key: str
    so_luong: int = Field(ge=1, le=9999)

class ForgingStartBody(BaseModel):
    lo_vp_key: str
    ban_ve_vp_key: str
    tran_phap_vp_key: str | None = None
    ingredients: list[ForgingIngredientBody] = Field(default_factory=list, min_length=1, max_length=10)
    session_key: str = Field(min_length=8, max_length=128)

class AlchemyStartBody(BaseModel):
    # formula_id giữ optional để tương thích client cũ, backend mới tự dò công thức từ thảo dược.
    formula_id: int | None = None
    lo_vp_key: str
    tran_phap_vp_key: str | None = None
    ingredients: list[AlchemyIngredientBody] = Field(default_factory=list, min_length=1, max_length=10)
    session_key: str = Field(min_length=8, max_length=128)

class AlchemyForgetBody(BaseModel):
    dan_id: int

class ResourceSearchBody(BaseModel):
    loai: str = Field(pattern=r"^(thao_duoc|khoang_vat)$")
    linh_thu_id: int | None = None

class PetIdBody(BaseModel):
    pet_id: int

class EggIdBody(BaseModel):
    egg_id: int

class PetFeedBody(BaseModel):
    pet_id: int
    item_id: int

class DongPhuPlaceBody(BaseModel):
    vp_key: str = Field(min_length=1, max_length=160)

class GiftRedeemBody(BaseModel):
    code: str = Field(min_length=1, max_length=64)

class GiftItemBody(BaseModel):
    item: int | str
    sl: int = Field(default=1, ge=1, le=999999999)

class GiftCreateBody(BaseModel):
    id: int = Field(ge=1)
    ten_gift: str = Field(min_length=1, max_length=64)
    items: list[GiftItemBody] = Field(default_factory=list, max_length=100)
    isvip: int = Field(default=0, ge=0, le=1)
    max_uses: int = Field(default=0, ge=0)
    active: int = Field(default=1, ge=0, le=1)


# ===== V104 · Chiến Trường / Tổ Đội =====
class ChienTruongPosBody(BaseModel):
    x: float
    y: float

class ChienTruongAttackBody(BaseModel):
    slot_no: int = Field(ge=1, le=20)

class TargetUserBody(BaseModel):
    target_id: int = Field(ge=1)

class PartyInviteIdBody(BaseModel):
    invite_id: int = Field(ge=1)


class LinhCanUpgradeBody(BaseModel):
    slot: int = Field(ge=0, le=4)


class LinhCanChangeBody(BaseModel):
    slot: int = Field(ge=0, le=4)


class ChoDenRaoBanBody(BaseModel):
    vp_key: str = Field(min_length=1, max_length=80)
    so_luong: int = Field(ge=1, le=100000)
    gia: int = Field(ge=1, le=10**12)
    tien_te: int = Field(default=900001, ge=1)


class ChoDenIdBody(BaseModel):
    id: int = Field(ge=1)


class NganHangBody(BaseModel):
    vp_id: int = Field(ge=1)
    so_luong: int = Field(ge=1, le=10**12)
