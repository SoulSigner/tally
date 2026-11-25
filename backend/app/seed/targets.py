"""Deterministic synthetic data targets.

The demo tenant is generated so that the 2026-10 bridge lands exactly on the
numbers quoted in the plan/development docs. They are targets for the
*generator*, never answers read by the agent at runtime: the runtime standard
answer comes from the independent oracle in `app/scripts/build_golden.py`.
"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.domain.rules import RULE_VERSION

SHANGHAI = ZoneInfo("Asia/Shanghai")

DEMO_TENANT_ID = "acme-retail"
DEMO_TENANT_NAME = "Acme Retail（演示租户）"
ISOLATION_TENANT_ID = "globex-demo"
ISOLATION_TENANT_NAME = "Globex Demo（隔离测试租户）"

CURRENCY = "CNY"
SEED = 20261125
DATA_VERSION = "seed-20261125-r1"
RULE_VERSION = RULE_VERSION

TARGET_PERIOD = "2026-10"
SPILLOVER_PERIOD = "2026-11"
DATA_START = date(2025, 11, 1)
DATA_END = date(2026, 10, 31)
CALENDAR_START = date(2025, 1, 1)
CALENDAR_END = date(2026, 12, 31)

# Business close: an October order paid after this instant is recognized in
# November. Stored as an aware Asia/Shanghai timestamp; all data is UTC.
BUSINESS_CUTOFF = datetime(2026, 10, 31, 23, 59, 59, tzinfo=SHANGHAI)

TARGET_GROSS_BOOKINGS_CENTS = 879_200_000
TARGET_RECOGNIZED_REVENUE_CENTS = 842_000_000
TARGET_TIMING_CENTS = -18_000_000
TARGET_DUPLICATE_CENTS = -6_100_000
TARGET_REFUND_CENTS = -9_200_000
TARGET_FEE_CENTS = -3_400_000
TARGET_ROUNDING_CENTS = -500_000

TARGET_TIMING_ORDER_COUNT = 25
TARGET_DUPLICATE_ORDER_COUNT = 20
TARGET_PARTIAL_REFUND_ORDER_COUNT = 100
TARGET_REFUND_ORDER_COUNT = TARGET_DUPLICATE_ORDER_COUNT + TARGET_PARTIAL_REFUND_ORDER_COUNT
TARGET_ROUNDING_ORDER_COUNT = 204

# ~49.75k orders for the demo tenant across the 12-month window.
DEMO_MONTHLY_ORDER_COUNTS: dict[str, int] = {
    "2025-11": 3_900,
    "2025-12": 4_500,
    "2026-01": 4_000,
    "2026-02": 3_500,
    "2026-03": 4_100,
    "2026-04": 4_200,
    "2026-05": 4_300,
    "2026-06": 4_900,
    "2026-07": 4_200,
    "2026-08": 4_300,
    "2026-09": 4_500,
    "2026-10": 4_350,
}

GLOBEX_MONTHLY_ORDER_COUNTS: dict[str, int] = {
    "2025-11": 150,
    "2025-12": 180,
    "2026-01": 160,
    "2026-02": 130,
    "2026-03": 150,
    "2026-04": 160,
    "2026-05": 170,
    "2026-06": 190,
    "2026-07": 170,
    "2026-08": 170,
    "2026-09": 180,
    "2026-10": 170,
}

DEMO_CUSTOMER_COUNT = 3_000
GLOBEX_CUSTOMER_COUNT = 400

FEE_RATE_BASIS_POINTS = 39  # 0.39% payment fee, used outside the target month
MIN_ORDER_CENTS = 5_000
MAX_ORDER_CENTS = 3_000_000
