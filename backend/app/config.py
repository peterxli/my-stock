import base64
import hmac
import json
import os
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx
from cryptography.fernet import Fernet

from .db import D, Error, amount, boards, camel, db, dto, one, settings, stamp, update

KEYS = ("ths_api_key", "llm_api_key", "dingtalk_secret")


def cipher():
    p = Path(
        os.getenv(
            "MY_STOCK_MASTER_KEY_PATH", Path.home() / ".config/my_stock/master.key"
        )
    )
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        with os.fdopen(
            os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
        ) as f:
            f.write(Fernet.generate_key())
    if p.is_symlink():
        raise Error("key", "主密钥路径无效")
    p.chmod(0o600)
    return Fernet(p.read_bytes())


def secret(k):
    with db() as c:
        r = one(
            c, "select ciphertext from encrypted_secrets where secret_key=?", k.upper()
        )
    return cipher().decrypt(r["ciphertext"].encode()).decode() if r else ""


def public(c):
    d = dto(settings(c))
    for k in ("id", "updatedAt", "kronosSamplePaths"):
        d.pop(k)
    for k in KEYS:
        v = one(
            c,
            "select masked_preview from encrypted_secrets where secret_key=?",
            k.upper(),
        )
        d[camel(k)] = dict(
            configured=bool(v), maskedPreview=v.get("masked_preview", "")
        )
    return d


def writable(v):
    try:
        if not v or not Path(v).is_dir() or not Path(v).stat().st_mode & 0o222:
            return False
        with tempfile.TemporaryFile(dir=v):
            return True
    except (ValueError, OSError):
        return False


def urls(s):
    for k in ("llm_base_url", "intranet_base_url", "dingtalk_webhook_url"):
        v = s.get(k)
        if not v:
            continue
        try:
            u = urlsplit(v)
            if (
                not u.hostname
                or u.username
                or u.scheme not in ["http", "https"]
                or re.search(r"\s", v)
                or u.port == 0
                or (k.startswith("ding") and u.scheme != "https")
            ):
                raise ValueError
        except ValueError:
            raise Error(camel(k), "请输入合法的服务地址，钉钉须使用 HTTPS") from None


def save(c, r):
    global llm_ok
    old = settings(c)
    llm_key_changed = False
    for k in KEYS:
        v = r.pop(k + "_plain", None)
        if v == "__CLEAR__":
            c.execute("delete from encrypted_secrets where secret_key=?", (k.upper(),))
            if k == "llm_api_key":
                llm_key_changed = True
        elif v:
            mask = v[:4] + "****" + v[-4:] if len(v) > 8 else "****"
            c.execute(
                "insert or replace into encrypted_secrets(secret_key,ciphertext,masked_preview) values(?,?,?)",
                (k.upper(), cipher().encrypt(v.encode()).decode(), mask),
            )
            if k == "llm_api_key":
                llm_key_changed = True
    s = old | r
    if not boards(s):
        raise Error("boardMainEnabled", "请至少保留开启一个 A 股板块")
    urls(s)
    if not s["llm_base_url"] and (
        s["llm_model_name"]
        or one(c, "select 1 from encrypted_secrets where secret_key='LLM_API_KEY'")
    ):
        raise Error("llmBaseUrl", "请填写大模型地址")
    if not s["dingtalk_webhook_url"] and any(
        s["brief_" + k + "_enabled"] for k in ["premarket", "close", "plan"]
    ):
        raise Error("dingtalkWebhookUrl", "请先配置钉钉机器人地址")
    if s["nas_backup_dir"] and not writable(s["nas_backup_dir"]):
        raise Error("nasBackupDir", "目录不存在或不可写")
    amount(s["total_capital"], "totalCapital")
    for k, v in s.items():
        if k.endswith("_time") and not re.fullmatch("([01][0-9]|2[0-3]):[0-5][0-9]", v):
            raise Error(camel(k), "时间格式应为 HH:mm")
    ranges = dict(
        max_single_position_pct=(10, 50),
        default_stop_loss_pct=(3, 15),
        min_rr_ratio=("1.5", 5),
        trailing_activate_pct=(3, 30),
        trailing_drawdown_pct=(1, 10),
        time_stop_min_pnl_pct=(-100, 100),
        time_stop_max_pnl_pct=(-100, 100),
        commission_rate=(0, 1),
        transfer_fee_rate=(0, 1),
        stamp_duty_rate=(0, 1),
        min_commission=(0, 100000),
        min_avg_turnover_20d=(0, 10**15),
        temp_red_drop_pct=(0, 100),
        temp_intraday_red_drop_pct=(0, 100),
        temp_red_up_ratio_pct=(0, 100),
        temp_green_up_ratio_pct=(0, 100),
        temp_green_turnover_ratio=(0, 10000),
    )
    for k, (lo, hi) in ranges.items():
        if not re.fullmatch(r"-?[0-9]{1,16}(?:\.[0-9]{1,10})?", s[k]) or not D(lo) <= D(
            s[k]
        ) <= D(hi):
            raise Error(camel(k), f"请输入 {lo} 至 {hi} 内的数值")
    for a, b in [
        ("time_stop_min_pnl_pct", "time_stop_max_pnl_pct"),
        ("temp_red_up_ratio_pct", "temp_green_up_ratio_pct"),
    ]:
        if D(s[a]) > D(s[b]):
            raise Error(camel(a), "下限不可超过上限")
    update(c, "system_settings", r | dict(updated_at=stamp()))
    if (
        llm_key_changed
        or s["llm_base_url"] != old["llm_base_url"]
        or s["llm_model_name"] != old["llm_model_name"]
    ):
        llm_ok = None
    return public(c)


def reset(c):
    defaults = {
        x[1]: x[4].strip("'")
        for x in c.execute("pragma table_info(system_settings)")
        if x[1].startswith("temp_")
        or x[1] in ("min_listing_days", "min_avg_turnover_20d")
    }
    update(c, "system_settings", defaults)
    return public(c)


def token(s, k):
    v = s.get(k + "_plain")
    return "" if v == "__CLEAR__" else v or secret(k)


def ding(s, title, text):
    url = s["dingtalk_webhook_url"]
    if not url:
        return False
    key = token(s, "dingtalk_secret")
    if key:
        ts = int(time.time() * 1000)
        sig = base64.b64encode(
            hmac.digest(key.encode(), f"{ts}\n{key}".encode(), "sha256")
        )
        url += ("&" if "?" in url else "?") + urlencode(dict(timestamp=ts, sign=sig))
    res = httpx.post(
        url,
        json=dict(msgtype="markdown", markdown=dict(title=title, text=text)),
        timeout=5,
    )
    return res.raise_for_status().json().get("errcode") == 0


llm_ok: bool | None = None
_JSON_FENCE_RE = re.compile(r"```(?:json|JSON)?\s*(.*?)\s*```", re.DOTALL)
_JSON_WS = " \t\r\n"
_JSON_DECODE_MAX_ATTEMPTS = 256


def _extract_bare_json_object(candidate: str) -> dict | None:
    last_close = candidate.rfind("}")
    if last_close == -1:
        return None
    decoder = json.JSONDecoder()
    n = len(candidate)
    pos = 0
    attempts = 0
    while pos < last_close:
        start = candidate.find("{", pos)
        if start == -1 or start >= last_close:
            break
        nxt = start + 1
        while nxt < n and candidate[nxt] in _JSON_WS:
            nxt += 1
        if nxt >= n or candidate[nxt] not in ('"', "}"):
            pos = start + 1
            continue
        prev = start - 1
        while prev >= 0 and candidate[prev] in _JSON_WS:
            prev -= 1
        if prev >= 0 and candidate[prev] == "{":
            pos = start + 1
            continue
        attempts += 1
        if attempts > _JSON_DECODE_MAX_ATTEMPTS:
            break
        try:
            parsed, _ = decoder.raw_decode(candidate, start)
        except (json.JSONDecodeError, RecursionError):
            pos = start + 1
            continue
        if isinstance(parsed, dict):
            return parsed
        pos = start + 1
    return None


def extract_json_object(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty json text")
    cleaned = text.strip()
    try:
        parsed = json.loads(cleaned)
    except (json.JSONDecodeError, RecursionError):
        pass
    else:
        if isinstance(parsed, dict):
            return parsed
        raise ValueError("expected json object")
    non_dict_spans = []
    for match in _JSON_FENCE_RE.finditer(cleaned):
        block = match.group(1).strip()
        if not block:
            continue
        try:
            parsed = json.loads(block)
        except (json.JSONDecodeError, RecursionError):
            if block.startswith("[") and block.endswith("]"):
                non_dict_spans.append(match.span())
                continue
            extracted = _extract_bare_json_object(block)
            if extracted is not None:
                return extracted
        else:
            if isinstance(parsed, dict):
                return parsed
            non_dict_spans.append(match.span())
    if non_dict_spans:
        parts = []
        cursor = 0
        for span_start, span_end in non_dict_spans:
            parts.append(cleaned[cursor:span_start])
            cursor = span_end
        parts.append(cleaned[cursor:])
        remainder = "\n".join(parts).strip()
        if not remainder:
            raise ValueError("expected json object")
        try:
            parsed = json.loads(remainder)
        except (json.JSONDecodeError, RecursionError):
            pass
        else:
            if isinstance(parsed, dict):
                return parsed
            raise ValueError("expected json object")
    else:
        remainder = cleaned
    extracted = _extract_bare_json_object(remainder)
    if extracted is not None:
        return extracted
    raise ValueError("no valid json object found")


def llm(s, prompt):
    global llm_ok
    base_url = (s.get("llm_base_url") or "").strip()
    model_name = (s.get("llm_model_name") or "").strip()
    if not base_url or not model_name:
        raise ValueError("llm unconfigured")
    try:
        key = token(s, "llm_api_key")
        headers = {"Authorization": "Bearer " + key} if key else {}
        payload = dict(model=model_name, messages=[dict(role="user", content=prompt)])
        timeout = min(s["llm_timeout_sec"], 20)
        base = base_url.rstrip("/")
        r = httpx.post(
            base + "/chat/completions",
            headers=headers,
            json=payload,
            timeout=timeout,
        )
        if r.status_code == 404 and not base.endswith("/v1") and not s.get("committee"):
            r = httpx.post(
                base + "/v1/chat/completions",
                headers=headers,
                json=payload,
                timeout=timeout,
            )
        answer = r.raise_for_status().json()["choices"][0]["message"]["content"]
        if not answer or (key and key in answer):
            raise ValueError
        llm_ok = True
        return answer
    except Exception:
        llm_ok = False
        raise


def summary(s, item):
    try:
        result = extract_json_object(
            llm(
                s,
                "用三句中文大白话点评，仅返回JSON字段 why_focus,risk_tips,tomorrow_plan。"
                + json.dumps(item, ensure_ascii=False),
            )
        )
        a, b, d = (result[k] for k in ["why_focus", "risk_tips", "tomorrow_plan"])
        if not all(isinstance(x, str) and x.strip() for x in [a, b, d]):
            raise ValueError
        source = "LLM"
    except Exception:
        a = f"{item['name']}属于{item['sector_name'] or '待确认板块'}，最近收盘价为 {item['latest_close']} 元。"
        b = "请核对财报和公告，预测存在偏差。"
        d = (
            f"关注 {item['buy_low']} 至 {item['buy_high']} 元，止损 {item['stop_loss_price']} 元，目标 {item['target_price']} 元。"
            if item["tier"] == "TOP_PICK"
            else "暂未入选，建议观望。"
        )
        source = "RULE_TEMPLATE"
    return dict(
        summary_source=source,
        plain_why_focus=a,
        plain_risk_tips=b,
        plain_tomorrow_plan=d,
    )
