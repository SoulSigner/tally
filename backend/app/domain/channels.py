"""Synthetic dimension labels shared by the seed data and the API.

The drilldown evidence carries raw `dimension_value`s (`ch-tmall`); the report
and the UI need the human label. Keeping the mapping here means the seed data and
the presentation layer cannot drift apart.
"""

from __future__ import annotations

CHANNEL_LABELS: dict[str, str] = {
    "ch-tmall": "天猫旗舰店",
    "ch-jd": "京东自营",
    "ch-douyin": "抖音小店",
    "ch-wechat": "微信小程序",
    "ch-store": "线下门店",
}


def channel_label(key: str) -> str:
    return CHANNEL_LABELS.get(key, key)
