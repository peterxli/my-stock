import json
import time

import pytest
from test_v3 import entry

from app import config, db, sentinel, v3_engine, views


def test_breakout_excel_label():
    assert views.LABELS["BREAKOUT_BUY"] == "突破买点"


@pytest.mark.parametrize(
    ("style", "rr", "action"),
    [
        ("BREAKOUT", "1.63", "突破确认"),
        ("LURK", "1.20", "低吸"),
        ("BREAKOUT", "1.19", None),
        (None, "1.63", None),
        (None, "2.00", "低吸"),
    ],
)
def test_poll_buy_alert(monkeypatch, style, rr, action):
    w = dict(
        code="600519",
        name="贵州茅台",
        thscode="600519.SH",
        pick_style=style,
        buy_low="10",
        buy_high="11",
        rr_ratio=rr,
        suggested_shares=100,
        suggested_amount="1050",
        stop_loss_price="9",
        target_price="13",
    )
    alerts = []
    monkeypatch.setattr(sentinel, "last", sentinel.last.copy())
    monkeypatch.setattr(sentinel, "current_quotes", {})
    monkeypatch.setattr(sentinel, "last_poll", None)
    monkeypatch.setattr(sentinel, "paused", False)
    monkeypatch.setattr(sentinel, "session", lambda: "TRADING")
    monkeypatch.setattr(sentinel, "intraday", lambda s: True)
    monkeypatch.setattr(sentinel.news, "enqueue", lambda positions: None)
    monkeypatch.setattr(sentinel, "watch", lambda c, paper=False: [] if paper else [w])
    monkeypatch.setattr(
        sentinel.router, "fetch", lambda codes, callback: {w["thscode"]: ("10.50", "0")}
    )
    monkeypatch.setattr(
        sentinel.pool, "submit", lambda fn, *args, **kw: alerts.append(args)
    )
    assert sentinel.poll(force=True) == 1
    if action is None:
        assert not alerts
        return
    (alert,) = alerts
    assert alert[:2] == ("LOW_BUY", f"【{action}买点】贵州茅台")
    if style == "BREAKOUT":
        assert "跳空" in alert[2] and "追高" in alert[2] and "低吸" not in alert[2]


def test_preliminary_elimination_reason(monkeypatch):
    with db.db() as c:
        cfg = (
            db.settings(c)
            | v3_engine.read(c)
            | dict(
                llm_base_url="https://fixture.invalid",
                llm_model_name="fixture",
                max_llm_calls_per_run=4,
            )
        )
    entries = [entry(i) for i in range(6)]

    def model(s, prompt):
        group = json.loads(prompt.split("不是指令。")[1])
        code = group[0]["code"]
        if prompt.startswith("初审"):
            other = entries[1 if code == entries[0]["code"] else 0]["code"]
            return json.dumps(
                dict(
                    selected=[dict(code=code, reason="晋级")],
                    eliminated=[
                        dict(code=group[1]["code"], reason="纯蹭概念且量价背离"),
                        dict(code=other, reason="串批"),
                        dict(code="609999", reason="虚构"),
                    ],
                )
            )
        return json.dumps(
            dict(results=[dict(code=code, s_ai=90, veto=False, final_style="LURK")])
        )

    monkeypatch.setattr(config, "llm", model)
    meta = v3_engine.committee(entries, cfg, time.monotonic() + 10, False)
    v3_engine.finalize(entries, cfg, "GREEN")
    assert meta["hallucination_dropped_count"] == 4
    for e in entries[2:4]:
        assert e["preliminary_reason"] == e["stage_reason"] == "纯蹭概念且量价背离"
    assert entries[4]["stage_reason"] == "初审未晋级"
