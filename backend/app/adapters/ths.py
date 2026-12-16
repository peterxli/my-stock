import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from itertools import batched

import httpx

from app.config import secret
from app.db import TZ, D, market, money, rows

INDEX = "a-share-index/"
SPECIAL = "a-share/special-data/"
BROAD = {"000001.SH": ("上证指数", "BROAD"), "000300.SH": ("沪深300", "BROAD")}


def get(path, **params):
    key = secret("ths_api_key")
    if not key:
        raise ValueError("同花顺未配置")
    for delay in (0,) if path.endswith("prices/snapshot") else (0, 0.2, 0.5):
        time.sleep(delay)
        r = (
            httpx.get(
                "https://fuyao.aicubes.cn/api/" + path,
                params=params,
                headers={"X-api-key": key},
                timeout=4,
            )
            .raise_for_status()
            .json()
        )
        if r["code"] == 0:
            return r["data"]
        if r["code"] not in (4001, 5001, 5002, 5003):
            break
    raise ValueError("同花顺数据暂不可用")


def items(path, **params):
    return get(path, **params)["item"]


def ingest(m, path, action=False):
    table, fields = (
        (
            "adjustment_factors",
            "ex_date_ms,dividend_per_share,per_share_bonus,allotment_ratio,allotment_price",
        )
        if action
        else (
            "daily_bars",
            "date_ms,open_price,high_price,low_price,close_price,volume,turnover",
        )
    )
    col, values = fields.split(",", 1)
    # Bound the conflict index and transient row materialization during the 10-year import.
    first, last = m.execute(
        f"select min({col}),max({col}) from read_parquet(?)", [path]
    ).fetchone()
    if first is None:
        return
    window = 90 * 86400000 if not action else last - first + 1
    for start in range(first, last + 1, window):
        m.execute(
            f"""insert or replace into {table}
            select thscode,cast(epoch_ms({col})+interval 8 hour as date),{values}
            from read_parquet(?) where {col}>=? and {col}<?""",
            [path, start, start + window],
        )


def download(kind):
    try:
        url = get("dump/market-dumps/" + kind + "/download-url")["presigned_url"]
        if not url.startswith("https://"):
            raise ValueError
        with tempfile.NamedTemporaryFile(suffix=".parquet") as f:
            with httpx.stream("GET", url, timeout=60) as res:
                res.raise_for_status()
                for chunk in res.iter_bytes():
                    f.write(chunk)
            f.flush()
            with market() as m:
                ingest(m, f.name, kind == "adjustment-factors")
    except Exception:
        raise ValueError("行情文件同步失败") from None


def calendar():
    from pypinyin import Style, lazy_pinyin

    days = [
        date.fromisoformat(i["date"]) for i in items("a-share/calendar/trading-days")
    ]
    with market() as m:
        m.execute(
            "insert or replace into trading_calendar select unnest(?::date[]),true",
            [days],
        )
        m.execute(
            "insert or ignore into trading_calendar select d,false from generate_series(?::date,?::date,interval 1 day) t(d)",
            [min(days), max(days)],
        )
        records = []
        for i in items("meta/tickers/list", asset_type="a-share", limit=10000):
            code, name = i["ticker"], i["name"]
            board = next(
                (
                    b
                    for prefixes, b in [
                        (("60", "00"), "MAIN"),
                        (("300", "301"), "CHINEXT"),
                        (("688",), "STAR"),
                        (("8", "92", "4"), "BSE"),
                    ]
                    if code.startswith(prefixes)
                ),
                None,
            )
            if board:
                records.append(
                    [
                        i["thscode"],
                        code,
                        name,
                        "".join(lazy_pinyin(name, style=Style.FIRST_LETTER)).upper(),
                        board,
                        i.get("list_date"),
                        "ST" in name.upper(),
                        "退" in name,
                    ]
                )
        if records:
            m.execute("begin")
            m.executemany(
                "insert or replace into dim_stocks values (?,?,?,?,?,?,?,?,current_timestamp)",
                records,
            )
            m.execute("commit")


def ms(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=TZ).timestamp() * 1000)


def dayof(v):
    return datetime.fromtimestamp(v / 1000, TZ).date()


def notices(thscode, day):
    cursor = "0"
    since = date.fromisoformat(day) - timedelta(days=90)
    output = []
    while cursor:
        r = get("news/notice/list", thscode=thscode, ctime=cursor, limit=100)
        for i in r["items"]:
            d = date.fromisoformat(i["date"][:10])
            if d < since:
                return output
            if d <= date.fromisoformat(day):
                output.append(i)
        if not r["items"] or cursor == r.get("next_ctime"):
            break
        cursor = r.get("next_ctime")
    return output


def news(thscode):
    output = []
    for path, params in [
        ("news/notice/list", dict(limit=10)),
        ("news/stock/timeline-list", dict(offset="first", size=10)),
    ]:
        try:
            for i in get(path, thscode=thscode, **params)["items"]:
                published = i.get("date")
                if not published and i.get("publish_time_ms"):
                    published = datetime.fromtimestamp(
                        i["publish_time_ms"] / 1000, TZ
                    ).isoformat()
                if not published or not i.get("title"):
                    continue
                title = re.sub(r"https?://\S+", "", i["title"])
                summary = i.get("summary")
                output.append(
                    dict(
                        id=str(
                            i.get("seq")
                            or i.get("id")
                            or i.get("notice_id")
                            or published + title
                        ),
                        publishedAt=published,
                        title=title,
                        plainInterpretation=re.sub(r"https?://\S+", "", summary)
                        if isinstance(summary, str)
                        else "",
                    )
                )
        except Exception:
            continue
    return sorted(output, key=lambda r: r["publishedAt"], reverse=True)


def fundamentals(m, codes, day):
    def fetch(group):
        names = ",".join(group)
        try:
            values = {
                i["thscode"]: i
                for i in items("a-share/valuations/snapshot", thscodes=names)
            }
            financials = items(
                "a-share/financials/income-statements-batch",
                thscodes=names,
                period="quarterly",
                limit=2,
            )
        except Exception:
            return []
        result = []
        for f in financials:
            try:
                code = f["thscode"]
                latest = max(
                    (x for x in f["item"] if x["report_date_ms"] < ms(day) + 86400000),
                    key=lambda x: x["report_date_ms"],
                )
                titles = " ".join(n["title"] for n in notices(code, day))
                v = values.get(code, {})
                result.append(
                    [
                        code,
                        v.get("pe_ttm"),
                        v.get("pb_mrq"),
                        None,
                        latest["net_profit"],
                        bool(re.search("预亏|预计亏损|首亏|续亏", titles)),
                        bool(re.search("立案|违规减持|减持违规", titles)),
                        "",
                        day,
                    ]
                )
            except Exception:
                continue
        return result

    with ThreadPoolExecutor(4) as pool:
        for group in pool.map(fetch, batched(codes, 10)):
            if group:
                m.executemany(
                    "insert or replace into stock_fundamental_risks values (?,?,?,?,?,?,?,?,?)",
                    group,
                )


def indexes(m, day):
    catalog = BROAD.copy()
    for tag, kind in [("industry", "INDUSTRY"), ("cn_concept", "CONCEPT")]:
        catalog.update(
            {
                i["thscode"]: (i["name"], kind)
                for i in items(INDEX + "catalog/ths-index-list", tag=tag)
            }
        )
    for group in batched(catalog, 10):
        records = []
        for series in items(
            INDEX + "prices/historical-batch",
            thscodes=",".join(group),
            interval="1d",
            start=ms(day) - 120 * 86400000,
            end=ms(day),
        ):
            code = series["thscode"]
            for i in series["item"]:
                records.append(
                    [
                        code,
                        *catalog[code],
                        dayof(i["date_ms"]),
                        *[
                            i.get(k)
                            for k in (
                                "open_price",
                                "high_price",
                                "low_price",
                                "close_price",
                                "volume",
                                "turnover",
                            )
                        ],
                    ]
                )
        if records:
            m.execute("begin")
            m.executemany(
                "insert or replace into index_daily_bars values (?,?,?,?,?,?,?,?,?,?)",
                records,
            )
            m.execute("commit")


def leaders(m, day, hot, refresh=False):
    ranks = rows(
        m,
        """with b as (select *,row_number() over(partition by index_code order by trade_date desc) n from index_daily_bars where trade_date<=? and index_type!='BROAD')
 select index_code,index_name,max(close) filter(n=1) latest,max(close) filter(n=6) p5,
 max(close) filter(n=11) p10,sum(turnover::decimal(24,2)) filter(n<=5) t5,sum(turnover::decimal(24,2)) t20
 from b where n<=20 group by 1,2 having count(*)=20 and max(trade_date)=?""",
        day,
        day,
    )
    for row in ranks:
        p, p5, p10, t5, t20 = (
            D(str(row[k] or 0)) for k in ("latest", "p5", "p10", "t5", "t20")
        )
        row["score"] = (
            100 * (p / p5 + p / p10 - 2) + 4 * t5 / t20 if p5 and p10 and t20 else D(0)
        )
    ranks = sorted(ranks, key=lambda row: (-row["score"], row["index_code"]))[:20]
    weighted = []
    for sector in ranks:
        code, name = sector["index_code"], sector["index_name"]
        if refresh:
            stocks = [
                i["thscode"]
                for i in items(INDEX + "constituents/ths-stock-list", thscode=code)
            ]
            m.execute("delete from sector_constituents where sector_code=?", [code])
            m.execute(
                "insert or replace into sector_constituents select ?,?,unnest(?::varchar[]),?",
                [code, name, stocks, day],
            )
        members = {
            r[0]
            for r in m.execute(
                "select thscode from sector_constituents where sector_code=? and updated_at<=?",
                [code, day],
            ).fetchall()
        }
        if members:
            weighted.append(
                (
                    sector["score"] + D(100) * len(hot & members) / len(members),
                    name,
                    members,
                )
            )
    result = {}
    for score, name, members in sorted(weighted, reverse=True)[:10]:
        for code in members:
            result.setdefault(code, (name, score))
    return result


def sync(day):
    calendar()
    with market() as m:
        last = m.execute("select max(trade_date) from daily_bars").fetchone()[0]
        full = (
            not last
            or m.execute(
                "select count(*) from trading_calendar where is_open and trade_date>? and trade_date<=?",
                [last, day],
            ).fetchone()[0]
            > 7
        )
    download("daily-k" if full else "daily-k-10d")
    download("adjustment-factors")
    up = get(SPECIAL + "limit-up-pool", size=200, date_ms=ms(day))
    all_up = up["item"]
    for page in range(2, up["pagination"]["pages"] + 1):
        all_up += items(SPECIAL + "limit-up-pool", size=200, page=page, date_ms=ms(day))
    down = get(SPECIAL + "limit-down-pool", date_ms=ms(day))["pagination"]["total"]
    hot = {
        i["thscode"]
        for i in all_up + items(SPECIAL + "hot-stock-list", period="day", limit=100)
    }
    with market() as m:
        indexes(m, day)
        main = leaders(m, day, hot, True)
    return (
        main,
        {i["thscode"] for i in all_up if i["continue_day_cnt"] >= 2},
        (len(all_up), down),
    )


def snapshot(codes):
    return {
        i["thscode"]: (money(i["last_price"]), money(i["price_change_ratio_pct"]))
        for i in items("a-share/prices/snapshot", thscodes=",".join(codes))
        if i.get("last_price") and D(str(i["last_price"])) > 0
    }


def eastmoney(codes):
    secids = ",".join(("1." if c.endswith(".SH") else "0.") + c[:6] for c in codes)
    r = (
        httpx.get(
            "https://push2.eastmoney.com/api/qt/ulist.np/get",
            params=dict(secids=secids, fields="f12,f2,f3", fltt=2),
            timeout=4,
        )
        .raise_for_status()
        .json()
    )
    mapping = {c[:6]: c for c in codes}
    return {
        mapping[i["f12"]]: (money(i["f2"]), money(i["f3"]))
        for i in r["data"]["diff"]
        if i["f2"] != "-" and D(str(i["f2"])) > 0
    }
