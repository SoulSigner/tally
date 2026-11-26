"""Synthetic dimension labels shared by the seed data and the API.

The drilldown evidence carries raw `dimension_value`s (`ch-tmall`, `r-east`);
the report and the UI need the human label. Keeping the mapping here means the
seed data and the presentation layer cannot drift apart.
"""

from __future__ import annotations

CHANNEL_LABELS: dict[str, str] = {
    "ch-tmall": "天猫旗舰店",
    "ch-jd": "京东自营",
    "ch-douyin": "抖音小店",
    "ch-wechat": "微信小程序",
    "ch-store": "线下门店",
}

REGION_LABELS: dict[str, str] = {
    "r-east": "华东",
    "r-south": "华南",
    "r-north": "华北",
    "r-southwest": "西南",
    "r-central": "华中",
    "r-northeast": "东北",
}

DIMENSION_LABELS: dict[str, dict[str, str]] = {
    "channel": CHANNEL_LABELS,
    "region": REGION_LABELS,
}

DIMENSION_BY_PREFIX: tuple[tuple[str, str], ...] = (
    ("ch-", "channel"),
    ("r-", "region"),
    ("cat-", "category"),
    ("seg-", "segment"),
)


def channel_label(key: str) -> str:
    return CHANNEL_LABELS.get(key, key)


def dimension_for(key: str) -> str:
    for prefix, dimension in DIMENSION_BY_PREFIX:
        if key.startswith(prefix):
            return dimension
    return "channel"


def dimension_label(dimension: str, key: str) -> str:
    return DIMENSION_LABELS.get(dimension, {}).get(key, key)
