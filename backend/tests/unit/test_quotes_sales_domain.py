import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

import pytest

from crm.modules.catalog.domain.model import Product, ProductType, money
from crm.modules.quotes.domain.model import Quote, QuoteLine, QuoteStatus, QuoteVersion, price
from crm.modules.sales.domain.model import Sale, SaleStatus
from crm.shared.domain.errors import Conflict, Forbidden, ValidationFailed

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)


def line(no, price_, qty, disc, vat="20.00"):
    return QuoteLine(
        id=uuid.uuid4(),
        line_no=no,
        product_id=uuid.uuid4(),
        sku=f"S{no}",
        product_name="p",
        product_type="physical",
        category_id=uuid.uuid4(),
        category_name="c",
        unit_price=D(price_),
        vat_rate=D(vat),
        quantity=qty,
        discount_rate=D(disc),
    )


def test_pricing_matches_business_rule_example():
    """is-kurallari §4 örneği: %14,13 efektif indirim, eşik altında."""
    oven, setup = line(1, "150000.00", 2, "10.00"), line(2, "12000.00", 1, "0.00")
    totals = price([oven, setup], D("5.00"))
    assert oven.line_discount == D("43500.00") and setup.line_discount == D("600.00")
    assert totals.subtotal == D("312000.00")
    assert totals.discount_total == D("44100.00")
    assert totals.net_total == D("267900.00")
    assert totals.vat_total == D("53580.00")
    assert totals.grand_total == D("321480.00")
    assert totals.effective_discount_rate == D("14.13")


def test_rounding_half_up_each_step():
    item = line(1, "0.05", 1, "50.00", vat="10.00")
    price([item], D(0))
    assert item.line_discount == D("0.03")  # 0.025 → 0.03 (ROUND_HALF_UP)
    assert item.line_vat == D("0.00")  # 0.02 × %10 = 0.002 → 0.00


def quote_pair(status=QuoteStatus.DRAFT, discount="10.00"):
    owner = uuid.uuid4()
    quote = Quote(
        uuid.uuid4(), "TKF-2026-000001", uuid.uuid4(), owner, None, status, 1, owner, NOW, NOW
    )
    version = QuoteVersion(
        uuid.uuid4(),
        quote.id,
        1,
        status,
        date(2026, 12, 31),
        D(0),
        owner,
        NOW,
        effective_discount_rate=D(discount),
    )
    return quote, version


def test_submit_threshold_is_exclusive():
    quote, version = quote_pair(discount="15.00")
    assert quote.submit(version, D("15.00"), quote.owner_id, NOW) is True  # eşit → onay gerekmez
    assert version.status is QuoteStatus.APPROVED and version.approval_required is False
    quote, version = quote_pair(discount="15.01")
    assert quote.submit(version, D("15.00"), quote.owner_id, NOW) is False
    assert quote.status is QuoteStatus.PENDING_APPROVAL


def test_decide_rules():
    quote, version = quote_pair(QuoteStatus.PENDING_APPROVAL)
    with pytest.raises(Forbidden) as exc:
        quote.decide(version, True, quote.owner_id, None, NOW)
    assert exc.value.code == "self_approval_forbidden"
    with pytest.raises(ValidationFailed):
        quote.decide(version, False, uuid.uuid4(), " ", NOW)
    quote.decide(version, False, uuid.uuid4(), "Fazla indirim", NOW)
    assert quote.status is QuoteStatus.REJECTED and version.decision_reason == "Fazla indirim"


def test_revise_rules():
    quote, current = quote_pair(QuoteStatus.PENDING_APPROVAL)
    new = QuoteVersion(
        uuid.uuid4(), quote.id, 2, QuoteStatus.DRAFT, date(2026, 12, 31), D(0), quote.owner_id, NOW
    )
    with pytest.raises(Conflict):
        quote.revise(current, new, NOW)
    current.status = QuoteStatus.APPROVED
    quote.revise(current, new, NOW)
    assert current.status is QuoteStatus.SUPERSEDED and quote.current_version_no == 2


def test_expiry_uses_end_of_valid_until_day():
    quote, version = quote_pair(QuoteStatus.APPROVED)
    assert not quote.expire_if_due(version, date(2026, 12, 31), NOW)  # son gün hâlâ geçerli
    assert quote.expire_if_due(version, date(2027, 1, 1), NOW)
    assert version.status is QuoteStatus.EXPIRED


def test_stock_cannot_go_negative_and_services_have_no_stock():
    product = Product(
        uuid.uuid4(),
        uuid.uuid4(),
        "X",
        "x",
        ProductType.PHYSICAL,
        D(1),
        D(20),
        True,
        NOW,
        NOW,
        stock=2,
    )
    with pytest.raises(Conflict) as exc:
        product.adjust_stock(-3)
    assert exc.value.code == "insufficient_stock" and product.stock == 2
    service = Product(
        uuid.uuid4(), uuid.uuid4(), "S", "s", ProductType.SERVICE, D(1), D(20), True, NOW, NOW
    )
    with pytest.raises(ValidationFailed) as exc:
        service.adjust_stock(1)
    assert exc.value.code == "not_stock_tracked"
    with pytest.raises(ValidationFailed):
        money("12.345")


def sale(days_ago: float) -> Sale:
    return Sale(
        uuid.uuid4(),
        "STS-2026-000001",
        uuid.uuid4(),
        uuid.uuid4(),
        uuid.uuid4(),
        uuid.uuid4(),
        None,
        SaleStatus.COMPLETED,
        D(0),
        D(1),
        D(0),
        D(1),
        D(0),
        D(1),
        D(0),
        NOW - timedelta(days=days_ago),
        uuid.uuid4(),
        NOW,
        NOW,
    )


def test_cancel_window_30_days():
    sale(29.9).cancel(uuid.uuid4(), "Müşteri vazgeçti", NOW, late_allowed=False)
    with pytest.raises(Forbidden) as exc:
        sale(30.1).cancel(uuid.uuid4(), "Geç", NOW, late_allowed=False)
    assert exc.value.code == "cancel_window_expired"
    late = sale(45)
    late.cancel(uuid.uuid4(), "Yönetici iptali", NOW, late_allowed=True)
    assert late.status is SaleStatus.CANCELLED
    with pytest.raises(Conflict):
        late.cancel(uuid.uuid4(), "Tekrar", NOW, late_allowed=True)
    with pytest.raises(ValidationFailed):
        sale(1).cancel(uuid.uuid4(), "", NOW, late_allowed=False)
