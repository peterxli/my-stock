import json
import os
import subprocess
import sys
from decimal import Decimal as D

import pytest

from app import db, ledger
from app.workers import kronos_runner

API = "/api/v1"
CODE = "600519"
PREV = "2026-12-15"
DAY = "2026-12-16"


def _trade_payload(
    *,
    code=CODE,
    side="BUY",
    price="5.5905",
    shares=1000,
    tradeDate=PREV,
    **extra,
):
    return dict(
        code=code,
        side=side,
        price=price,
        shares=shares,
        tradeDate=tradeDate,
        **extra,
    )


def _field_errors(res):
    body = res.json()
    assert res.status_code == 400, res.text
    assert body["code"] == "VALIDATION_ERROR", body
    return body["data"]["fieldErrors"]


def _make_vendor(root, body):
    vendor = root / "Kronos"
    vendor.mkdir(exist_ok=True)
    (vendor / "model.py").write_text(body)
    return vendor


def _runner_request(vendor, paths=10):
    return dict(
        stocks=[dict(code=CODE, bars=[dict(date=DAY, close=10)], dates=["2026-12-17"])],
        tier="small",
        paths=paths,
        vendor=str(vendor),
    )


def _run_kronos_subprocess(request):
    env = os.environ.copy()
    env.pop("HF_HUB_OFFLINE", None)
    env.pop("MY_STOCK_HF_OFFLINE", None)
    return subprocess.run(
        [sys.executable, "-B", "-m", "app.workers.kronos_runner"],
        input=json.dumps(request),
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        check=True,
    )


# ---------------------------------------------------------------------------
# AC-16: 4-decimal stock price precision & split validation error messages
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (10, "10.00"),
        ("10", "10.00"),
        ("10.5", "10.50"),
        ("10.55", "10.55"),
        ("10.555", "10.555"),
        ("5.5905", "5.5905"),
        ("9.9000", "9.90"),
        (D("5.59055"), "5.5906"),
        (D("5.59054"), "5.5905"),
        (D("-0.00001"), "0.00"),
        ("12345678901234.1234", "12345678901234.1234"),
    ],
)
def test_format_price_examples(raw, expected):
    assert db.format_price(raw) == expected


@pytest.mark.parametrize("bad_value", [None, 5.59, 10, True, False, [], {}])
def test_price_amount_rejects_non_string_types(bad_value):
    with pytest.raises(db.Error) as exc_info:
        db.price_amount(bad_value, "price", "成交价格")
    assert exc_info.value.fields == [
        dict(field="price", message="请填写大于 0 的成交价格")
    ]


@pytest.mark.parametrize(
    "bad_value",
    [
        "",
        "   ",
        "0",
        "0.0000",
        "0.00000",
        "-5",
        "-5.59051",
        "abc",
        "NaN",
        "Infinity",
        "+5.59",
        "1e2",
    ],
)
def test_price_amount_rejects_non_positive_or_invalid(bad_value):
    with pytest.raises(db.Error) as exc_info:
        db.price_amount(bad_value, "price", "成交价格")
    assert exc_info.value.fields == [
        dict(field="price", message="请填写大于 0 的成交价格")
    ]


@pytest.mark.parametrize(
    "too_many_digits",
    ["5.59051", "5.59050", "0.00001", "123456789012345", "123456789012345.12"],
)
def test_price_amount_rejects_more_than_4_decimals_or_14_int_digits(too_many_digits):
    with pytest.raises(db.Error) as exc_info:
        db.price_amount(too_many_digits, "price", "成交价格")
    assert exc_info.value.fields == [
        dict(field="price", message="价格最多支持 4 位小数")
    ]


def test_ac16_four_decimal_trade_preview_create_and_queries(client):
    preview = client.post(
        API + "/portfolio/fee-preview",
        json=dict(side="BUY", price="5.5905", shares=1000),
    )
    assert preview.status_code == 200, preview.text
    fee_data = preview.json()["data"]
    assert fee_data == dict(
        grossAmount="5590.50",
        commission="5.00",
        transferFee="0.06",
        stampDuty="0.00",
        totalFee="5.06",
    )

    created = client.post(
        API + "/portfolio/trades",
        json=_trade_payload(
            price="5.5905",
            shares=1000,
            totalFeeOverride="0.00",
            stopLossPrice="5.2005",
            targetProfitPrice="6.3905",
        ),
    )
    assert created.status_code == 201, created.text
    payload = created.json()["data"]
    trade = payload["trade"]
    pos = payload["overview"]["positions"][0]

    assert trade["price"] == "5.5905"
    assert trade["grossAmount"] == "5590.50"
    assert trade["totalFee"] == "0.00"
    assert trade["stopLossPrice"] == "5.2005"
    assert trade["targetProfitPrice"] == "6.3905"

    assert pos["avgCostInclFee"] == "5.5905"
    assert pos["stopLossPrice"] == "5.2005"
    assert pos["targetProfitPrice"] == "6.3905"

    with db.db() as c:
        lot = db.one(c, "select * from portfolio_lots where trade_id=?", trade["id"])
        assert lot["unit_cost_incl_fee"] == "5.5905"

    # Verify read endpoints preserve 4-decimal precision without truncating to 2 decimals.
    overview = client.get(API + "/portfolio/overview").json()["data"]
    assert overview["positions"][0]["avgCostInclFee"] == "5.5905"
    assert overview["positions"][0]["stopLossPrice"] == "5.2005"
    assert overview["positions"][0]["targetProfitPrice"] == "6.3905"

    trades_page = client.get(API + "/portfolio/trades").json()["data"]["items"]
    assert trades_page[0]["price"] == "5.5905"
    assert trades_page[0]["stopLossPrice"] == "5.2005"
    assert trades_page[0]["targetProfitPrice"] == "6.3905"

    dashboard = client.get(API + "/dashboard").json()["data"]
    assert dashboard["positions"][0]["avgCostInclFee"] == "5.5905"


def test_ac16_four_decimal_default_stops_and_auto_fee(client):
    created = client.post(
        API + "/portfolio/trades",
        json=_trade_payload(price="5.5905", shares=1000),
    )
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    assert data["trade"]["price"] == "5.5905"
    assert data["trade"]["grossAmount"] == "5590.50"
    assert data["trade"]["totalFee"] == "5.06"
    # 5.5905 * 0.93 = 5.199165 -> 5.1992
    assert data["trade"]["stopLossPrice"] == "5.1992"
    # (5590.50 + 5.06) / 1000 = 5.59556 -> 5.5956
    assert data["overview"]["positions"][0]["avgCostInclFee"] == "5.5956"


def test_ac16_discipline_and_watchlist_four_decimal_and_zero_pad(client):
    res = client.post(
        API + "/portfolio/trades",
        json=_trade_payload(price="5.5905", shares=1000, totalFeeOverride="0.00"),
    )
    assert res.status_code == 201, res.text

    updated = client.patch(
        f"{API}/portfolio/positions/{CODE}/discipline",
        json=dict(stopLossPrice="5.1805", targetProfitPrice="6.8905"),
    )
    assert updated.status_code == 200, updated.text
    pos = updated.json()["data"]
    assert pos["stopLossPrice"] == "5.1805"
    assert pos["targetProfitPrice"] == "6.8905"

    padded = client.patch(
        f"{API}/portfolio/positions/{CODE}/discipline",
        json=dict(stopLossPrice="5.5", targetProfitPrice="7"),
    )
    assert padded.status_code == 200, padded.text
    assert padded.json()["data"]["stopLossPrice"] == "5.50"
    assert padded.json()["data"]["targetProfitPrice"] == "7.00"

    w_add = client.post(
        API + "/watchlist",
        json=dict(
            code=CODE,
            customBuyLow="5.5",
            customBuyHigh="5.5905",
            customStopLoss="5.2005",
            customTargetPrice="6.4505",
        ),
    )
    assert w_add.status_code == 201, w_add.text
    w_item = w_add.json()["data"]
    assert w_item["customBuyLow"] == "5.50"
    assert w_item["customBuyHigh"] == "5.5905"
    assert w_item["customStopLoss"] == "5.2005"
    assert w_item["customTargetPrice"] == "6.4505"

    w_upd = client.put(
        f"{API}/watchlist/{CODE}",
        json=dict(
            customBuyLow="5.4105",
            customBuyHigh="5.8205",
            customStopLoss=None,
            customTargetPrice="6.9",
        ),
    )
    assert w_upd.status_code == 200, w_upd.text
    w_item2 = w_upd.json()["data"]
    assert w_item2["customBuyLow"] == "5.4105"
    assert w_item2["customBuyHigh"] == "5.8205"
    assert w_item2["customStopLoss"] is None
    assert w_item2["customTargetPrice"] == "6.90"


def test_ac16_precise_error_messages_across_endpoints(client):
    # 1. price > 4 decimals or > 14 integer digits -> 价格最多支持 4 位小数
    for bad_price in ("5.59051", "0.00001", "123456789012345"):
        errs = _field_errors(
            client.post(
                API + "/portfolio/fee-preview",
                json=dict(side="BUY", price=bad_price, shares=1000),
            )
        )
        assert errs == [dict(field="price", message="价格最多支持 4 位小数")]

        errs = _field_errors(
            client.post(
                API + "/portfolio/trades",
                json=_trade_payload(price=bad_price),
            )
        )
        assert errs == [dict(field="price", message="价格最多支持 4 位小数")]

    # 2. price <= 0 / empty / invalid -> 请填写大于 0 的成交价格
    for bad_price in ("0", "-5", "", "   ", "abc"):
        errs = _field_errors(
            client.post(
                API + "/portfolio/trades",
                json=_trade_payload(price=bad_price),
            )
        )
        assert errs == [dict(field="price", message="请填写大于 0 的成交价格")]

    # 3. stopLossPrice / targetProfitPrice precision & non-positive messages on create
    assert _field_errors(
        client.post(
            API + "/portfolio/trades",
            json=_trade_payload(price="5.5905", stopLossPrice="5.20051"),
        )
    ) == [dict(field="stopLossPrice", message="价格最多支持 4 位小数")]

    assert _field_errors(
        client.post(
            API + "/portfolio/trades",
            json=_trade_payload(price="5.5905", targetProfitPrice="6.39051"),
        )
    ) == [dict(field="targetProfitPrice", message="价格最多支持 4 位小数")]

    assert _field_errors(
        client.post(
            API + "/portfolio/trades",
            json=_trade_payload(price="5.5905", stopLossPrice="0"),
        )
    ) == [dict(field="stopLossPrice", message="请填写大于 0 的铁律止损价")]

    assert _field_errors(
        client.post(
            API + "/portfolio/trades",
            json=_trade_payload(price="5.5905", targetProfitPrice="-1"),
        )
    ) == [dict(field="targetProfitPrice", message="请填写大于 0 的第一目标止盈价")]

    # 4. Discipline update errors
    assert (
        client.post(
            API + "/portfolio/trades",
            json=_trade_payload(price="5.5905", totalFeeOverride="0.00"),
        ).status_code
        == 201
    )
    assert _field_errors(
        client.patch(
            f"{API}/portfolio/positions/{CODE}/discipline",
            json=dict(stopLossPrice="5.20051"),
        )
    ) == [dict(field="stopLossPrice", message="价格最多支持 4 位小数")]
    assert _field_errors(
        client.patch(
            f"{API}/portfolio/positions/{CODE}/discipline",
            json=dict(stopLossPrice="0"),
        )
    ) == [dict(field="stopLossPrice", message="请填写大于 0 的铁律止损价")]
    assert _field_errors(
        client.patch(
            f"{API}/portfolio/positions/{CODE}/discipline",
            json=dict(targetProfitPrice="-1"),
        )
    ) == [dict(field="targetProfitPrice", message="请填写大于 0 的第一目标止盈价")]

    # 5. Watchlist custom price errors
    assert _field_errors(
        client.post(
            API + "/watchlist",
            json=dict(code=CODE, customBuyLow="5.59051"),
        )
    ) == [dict(field="customBuyLow", message="价格最多支持 4 位小数")]
    assert _field_errors(
        client.post(
            API + "/watchlist",
            json=dict(code=CODE, customBuyLow="0"),
        )
    ) == [dict(field="customBuyLow", message="请填写大于 0 的有效价格")]

    # 6. Money field errors (2 decimals max vs non-negative / positive)
    assert _field_errors(
        client.post(
            API + "/portfolio/trades",
            json=_trade_payload(price="5.5905", totalFeeOverride="1.234"),
        )
    ) == [dict(field="totalFeeOverride", message="金额最多支持 2 位小数")]

    assert _field_errors(
        client.post(
            API + "/portfolio/trades",
            json=_trade_payload(price="5.5905", totalFeeOverride="-0.01"),
        )
    ) == [dict(field="totalFeeOverride", message="请填写非负金额")]

    assert _field_errors(
        client.put(API + "/settings", json=dict(totalCapital="100000.123"))
    ) == [dict(field="totalCapital", message="金额最多支持 2 位小数")]

    assert _field_errors(
        client.put(API + "/settings", json=dict(totalCapital="0"))
    ) == [dict(field="totalCapital", message="请填写大于 0 的有效金额")]

    assert _field_errors(
        client.post(
            API + "/backtests",
            json=dict(
                mode="FAST_DISCIPLINE",
                startDate=PREV,
                endDate=DAY,
                initialCapital="100000.123",
            ),
        )
    ) == [dict(field="initialCapital", message="金额最多支持 2 位小数")]


def test_ac16_ac10_zero_regression(client):
    # Classic AC-10 regression check
    buy = client.post(
        API + "/portfolio/trades",
        json=_trade_payload(price="10.00", shares=1000, tradeDate=PREV),
    )
    assert buy.status_code == 201
    assert buy.json()["data"]["trade"]["totalFee"] == "5.10"

    sell = client.post(
        API + "/portfolio/trades",
        json=_trade_payload(side="SELL", price="11.00", shares=1000, tradeDate=DAY),
    )
    assert sell.status_code == 201
    sell_data = sell.json()["data"]
    assert sell_data["trade"]["totalFee"] == "10.61"
    assert sell_data["trade"]["realizedNetPnl"] == "984.29"
    assert sell_data["overview"]["availableCash"] == "100984.29"


def test_ac16_ex_dividend_four_decimal_precision(client):
    # 4-decimal ex-dividend adjustment: (11.3810 - 0.20) / (1 + 1.0) = 5.5905
    buy = client.post(
        API + "/portfolio/trades",
        json=_trade_payload(
            price="11.3810",
            shares=1000,
            tradeDate=PREV,
            totalFeeOverride="0.00",
            stopLossPrice="10.6010",
            targetProfitPrice="12.9810",
        ),
    )
    assert buy.status_code == 201
    with db.db(True) as c:
        assert ledger.adjust(c, CODE, DAY, "0.20", "1.0")
        p = ledger.position(c, CODE)
        assert p["total_shares"] == 2000
        assert p["avg_cost_incl_fee"] == "5.5905"
        assert p["stop_loss_price"] == "5.2005"
        assert p["target_profit_price"] == "6.3905"
        lot = db.one(c, "select * from portfolio_lots where code=?", CODE)
        assert lot["unit_cost_incl_fee"] == "5.5905"


# ---------------------------------------------------------------------------
# AC-17: Kronos eval() lock, cross-device RoPE cache reset & sanitized stderr
# ---------------------------------------------------------------------------


def test_ac17_reset_rope_caches_helper():
    class FakeRoPE:
        def __init__(self):
            self.seq_len_cached = 512
            self.cos_cached = "mps:0"
            self.sin_cached = "mps:0"

    class FakeModel:
        def __init__(self):
            self.rope1 = FakeRoPE()
            self.rope2 = FakeRoPE()
            self.other = object()

        def modules(self):
            return [self, self.rope1, self.rope2, self.other]

    model = FakeModel()
    standalone = FakeRoPE()
    kronos_runner._reset_rope_caches(None, model, standalone)
    for rope in (model.rope1, model.rope2, standalone):
        assert rope.seq_len_cached is None
        assert rope.cos_cached is None
        assert rope.sin_cached is None


def test_ac17_sanitize_err_msg_folds_newlines_and_redacts_secrets():
    fake_url = "https://user:pass@hf-mirror.com/org/repo?token=secret999"
    fake_bearer = "Bearer " + "tok" + "123456789"
    fake_hf = "hf_" + "demo" * 4
    exc = RuntimeError(
        f"line1 {fake_url}\nline2 {fake_bearer} api_key=mysecretval {fake_hf}\t"
        + ("x" * 250)
    )
    cleaned = kronos_runner._sanitize_err_msg(exc)
    assert "\n" not in cleaned and "\r" not in cleaned
    assert len(cleaned) <= 200
    assert "[REDACTED_URL]" in cleaned
    assert "user:pass" not in cleaned
    assert "hf-mirror.com" not in cleaned
    assert "secret999" not in cleaned
    assert "tok123456789" not in cleaned
    assert "mysecretval" not in cleaned
    assert fake_hf not in cleaned


def test_ac17_kronos_runner_eval_and_mps_to_cpu_rope_reset(storage):
    vendor = _make_vendor(
        storage,
        """
import types
import pandas as pd
import torch

# Deterministically enable the MPS -> CPU fallback path regardless of host GPU.
torch.backends.mps.is_available = lambda: True
if not hasattr(torch, "mps"):
    torch.mps = types.SimpleNamespace()
torch.mps.recommended_max_memory = lambda: 4_000_000_000
torch.mps.set_per_process_memory_fraction = lambda frac: None
torch.mps.empty_cache = lambda: None


class FakeRoPE:
    def __init__(self):
        self.seq_len_cached = None
        self.cos_cached = None
        self.sin_cached = None


class FakeModule:
    def __init__(self):
        self.training = True
        self.rope = FakeRoPE()

    @classmethod
    def from_pretrained(cls, repo_id):
        return cls()

    def eval(self):
        self.training = False
        return self

    def modules(self):
        return [self, self.rope]


Kronos = FakeModule
KronosTokenizer = FakeModule


class KronosPredictor:
    def __init__(self, model, tokenizer, device, max_context):
        assert model.training is False, "model must be in eval() mode"
        assert tokenizer.training is False, "tokenizer must be in eval() mode"
        self.model = model
        self.tokenizer = tokenizer
        self.device = device

    def predict_batch(self, frames, x, y, n, sample_count, T, top_p, verbose):
        assert self.model.training is False
        assert self.tokenizer.training is False
        if self.device == "mps":
            for obj in (self.model, self.tokenizer):
                obj.rope.seq_len_cached = 512
                obj.rope.cos_cached = "mps:0"
                obj.rope.sin_cached = "mps:0"
            secret_url = "https://u:p@example.invalid/weights?sig=" + "leak987"
            raise NotImplementedError(
                f"MPS sdpa failed at {secret_url}\\nsecond line token=" + "hidden123"
            )
        # On CPU fallback, RoPE caches MUST have been cleared to None.
        for obj in (self.model, self.tokenizer):
            if (
                obj.rope.seq_len_cached is not None
                or obj.rope.cos_cached is not None
                or obj.rope.sin_cached is not None
            ):
                raise RuntimeError("Cross-device RoPE cache leaked from mps:0 to cpu")
        return [pd.DataFrame({"close": [100.0 + j] * n}) for j in range(len(frames))]
""",
    )
    proc = _run_kronos_subprocess(_runner_request(vendor, paths=10))
    # stdout must be pure parseable JSON.
    output = json.loads(proc.stdout)
    res = output["results"][CODE]
    assert res["status"] == "OK"
    assert res["device"] == "cpu"
    assert res["paths"] == 10
    assert len(res["points"]) == 1

    # stderr must contain sanitized single-line diagnostics for MPS failures.
    diag_lines = [
        line for line in proc.stderr.splitlines() if line.startswith("[kronos_runner] ")
    ]
    assert len(diag_lines) == 2
    assert (
        f"[kronos_runner] code={CODE} device=mps paths=10 err=NotImplementedError:"
        in diag_lines[0]
    )
    assert (
        f"[kronos_runner] code={CODE} device=mps paths=5 err=NotImplementedError:"
        in diag_lines[1]
    )
    for line in diag_lines:
        assert "[REDACTED_URL]" in line
        assert "example.invalid" not in line
        assert "leak987" not in line
        assert "hidden123" not in line


def test_ac17_kronos_runner_mps_eval_direct_success(storage):
    vendor = _make_vendor(
        storage,
        """
import types
import pandas as pd
import torch

torch.backends.mps.is_available = lambda: True
if not hasattr(torch, "mps"):
    torch.mps = types.SimpleNamespace()
torch.mps.recommended_max_memory = lambda: 4_000_000_000
torch.mps.set_per_process_memory_fraction = lambda frac: None
torch.mps.empty_cache = lambda: None


class FakeModule:
    def __init__(self):
        self.training = True

    @classmethod
    def from_pretrained(cls, repo_id):
        return cls()

    def eval(self):
        self.training = False
        return self


Kronos = FakeModule
KronosTokenizer = FakeModule


class KronosPredictor:
    def __init__(self, model, tokenizer, device, max_context):
        self.model = model
        self.tokenizer = tokenizer
        self.device = device

    def predict_batch(self, frames, x, y, n, sample_count, T, top_p, verbose):
        if self.model.training or self.tokenizer.training:
            raise NotImplementedError("MPS dropout requires eval() mode")
        return [pd.DataFrame({"close": [50.0 + j] * n}) for j in range(len(frames))]
""",
    )
    proc = _run_kronos_subprocess(_runner_request(vendor, paths=8))
    output = json.loads(proc.stdout)
    res = output["results"][CODE]
    assert res["status"] == "OK"
    assert res["device"] == "mps"
    assert res["paths"] == 8
    assert "[kronos_runner]" not in proc.stderr


def test_ac17_kronos_runner_top_level_exception_keeps_clean_json_stdout(storage):
    vendor = _make_vendor(
        storage,
        """
class BrokenModel:
    @classmethod
    def from_pretrained(cls, repo_id):
        url = "https://u:p@example.invalid/repo?token=" + "topsecret77"
        raise RuntimeError(f"load failed {url}\\nextra line")

Kronos = BrokenModel
KronosTokenizer = BrokenModel
KronosPredictor = object
""",
    )
    proc = _run_kronos_subprocess(_runner_request(vendor, paths=10))
    output = json.loads(proc.stdout)
    assert output["results"][CODE] == {"status": "UNAVAILABLE"}
    diag_lines = [
        line for line in proc.stderr.splitlines() if line.startswith("[kronos_runner] ")
    ]
    assert len(diag_lines) == 1
    assert (
        "[kronos_runner] code=ALL device=init paths=10 err=RuntimeError:"
        in diag_lines[0]
    )
    assert "[REDACTED_URL]" in diag_lines[0]
    assert "example.invalid" not in diag_lines[0]
    assert "topsecret77" not in diag_lines[0]
