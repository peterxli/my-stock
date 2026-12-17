import json
import logging
import re
import threading
import time
import uuid
from datetime import date, timedelta
from decimal import InvalidOperation
from urllib.parse import urlsplit

from . import config, funnel, predict
from .adapters import radar_sources
from .db import (
    D,
    Error,
    boards,
    db,
    dumps,
    future_trading_days,
    insert,
    market,
    money,
    one,
    require,
    rows,
    sanitize,
    settings,
    stamp,
    stock,
    today,
    update,
)

_LOG = logging.getLogger("my_stock")

# =============================================================================
# Built-in Domain Mapping Dictionaries (Commodities, US Tech, Sector Synonyms)
# =============================================================================

COMMODITY_META: dict[str, dict] = {
    "ALI=F": dict(
        name="外盘铝",
        unit="美元/吨",
        benefit=["工业金属", "铝"],
        pressure=["铝加工", "汽车轻量化"],
        keywords=["铝", "电解铝", "氧化铝", "aluminum", "alumina"],
    ),
    "AL0": dict(
        name="沪铝主连",
        unit="元/吨",
        benefit=["工业金属", "铝"],
        pressure=["铝加工", "汽车轻量化"],
        keywords=["铝", "电解铝", "铝业", "aluminum"],
    ),
    "AO0": dict(
        name="氧化铝主连",
        unit="元/吨",
        benefit=["工业金属", "铝"],
        pressure=["铝加工", "汽车轻量化"],
        keywords=["氧化铝", "铝土矿", "铝", "alumina"],
    ),
    "GC=F": dict(
        name="纽约黄金",
        unit="美元/盎司",
        benefit=["贵金属", "黄金"],
        pressure=["珠宝首饰"],
        keywords=["黄金", "金价", "gold"],
    ),
    "AU0": dict(
        name="沪金主连",
        unit="元/克",
        benefit=["贵金属", "黄金"],
        pressure=["珠宝首饰"],
        keywords=["黄金", "沪金", "金矿"],
    ),
    "SI=F": dict(
        name="纽约白银",
        unit="美元/盎司",
        benefit=["贵金属", "白银"],
        pressure=["光伏银浆"],
        keywords=["白银", "银价", "silver"],
    ),
    "AG0": dict(
        name="沪银主连",
        unit="元/千克",
        benefit=["贵金属", "白银"],
        pressure=["光伏银浆"],
        keywords=["白银", "沪银"],
    ),
    "HG=F": dict(
        name="美铜",
        unit="美元/磅",
        benefit=["工业金属", "铜"],
        pressure=["电网线缆", "家用电器"],
        keywords=["铜", "铜矿", "copper"],
    ),
    "CU0": dict(
        name="沪铜主连",
        unit="元/吨",
        benefit=["工业金属", "铜"],
        pressure=["电网线缆", "家用电器"],
        keywords=["铜", "沪铜", "铜矿"],
    ),
    "LC0": dict(
        name="碳酸锂主连",
        unit="元/吨",
        benefit=["锂矿", "能源金属"],
        pressure=["锂电池", "储能中游"],
        keywords=["碳酸锂", "锂矿", "锂电", "lithium"],
    ),
    "CL=F": dict(
        name="WTI原油",
        unit="美元/桶",
        benefit=["油气开采及服务", "油气开采", "油服工程"],
        pressure=["航空运输", "基础化工下游"],
        keywords=["原油", "油价", "石油", "crude", "oil"],
    ),
    "BZ=F": dict(
        name="布伦特原油",
        unit="美元/桶",
        benefit=["油气开采及服务", "油气开采", "油服工程"],
        pressure=["航空运输", "基础化工下游"],
        keywords=["原油", "布伦特", "brent"],
    ),
    "SC0": dict(
        name="原油主连",
        unit="元/桶",
        benefit=["油气开采及服务", "油气开采", "油服工程"],
        pressure=["航空运输", "基础化工下游"],
        keywords=["原油", "油气"],
    ),
    "NG=F": dict(
        name="天然气",
        unit="美元/百万英热",
        benefit=["燃气", "油气开采及服务", "油气开采"],
        pressure=["化肥化工"],
        keywords=["天然气", "燃气", "natural gas"],
    ),
    "EC0": dict(
        name="集运欧线主连",
        unit="点",
        benefit=["航运港口"],
        pressure=["出口外贸"],
        keywords=["集运", "航运", "运价", "海运", "shipping"],
    ),
    "RB0": dict(
        name="螺纹钢主连",
        unit="元/吨",
        benefit=["钢铁"],
        pressure=["建筑施工"],
        keywords=["螺纹钢", "钢铁", "steel"],
    ),
    "SA0": dict(
        name="纯碱主连",
        unit="元/吨",
        benefit=["化学原料", "化学制品", "基础化工", "纯碱"],
        pressure=["玻璃制造"],
        keywords=["纯碱", "化工"],
    ),
    "FG0": dict(
        name="玻璃主连",
        unit="元/吨",
        benefit=["玻璃玻纤"],
        pressure=["汽车配件"],
        keywords=["玻璃"],
    ),
    "RU0": dict(
        name="橡胶主连",
        unit="元/吨",
        benefit=["橡胶"],
        pressure=["轮胎制造"],
        keywords=["橡胶"],
    ),
    "LH0": dict(
        name="生猪主连",
        unit="元/吨",
        benefit=["养殖业", "猪肉"],
        pressure=["肉制品加工"],
        keywords=["生猪", "猪价", "猪肉"],
    ),
    "DRAM_SPOT": dict(
        name="存储芯片现货",
        unit="美元",
        benefit=["存储芯片", "半导体"],
        pressure=["消费电子终端"],
        keywords=["存储", "dram", "nand", "hbm", "美光", "memory"],
    ),
}

US_TECH_META: dict[str, tuple[str, list[str]]] = {
    "^SOX": ("费城半导体", ["半导体", "集成电路"]),
    "NVDA": ("英伟达", ["算力", "光模块", "服务器", "半导体"]),
    "AAPL": ("苹果", ["消费电子", "果链"]),
    "TSLA": ("特斯拉", ["人形机器人", "新能源汽车", "自动驾驶"]),
    "MU": ("美光科技", ["存储芯片", "半导体"]),
    "TSM": ("台积电", ["半导体", "半导体设备", "先进封装"]),
    "MSFT": ("微软", ["算力", "云计算", "人工智能"]),
    "META": ("Meta", ["算力", "光模块", "AI眼镜"]),
    "AMZN": ("亚马逊", ["云计算", "算力", "光模块"]),
}

SECTOR_SYNONYMS: dict[str, list[str]] = {
    "氧化铝": ["工业金属", "有色金属", "铝"],
    "电解铝": ["工业金属", "有色金属", "铝"],
    "铝业": ["工业金属", "有色金属", "铝"],
    "铝": ["工业金属", "有色金属", "铝"],
    "工业金属": ["工业金属", "有色金属"],
    "有色铝": ["工业金属", "有色金属", "铝"],
    "铝土矿": ["工业金属", "有色金属", "铝"],
    "黄金": ["贵金属", "黄金"],
    "白银": ["贵金属", "白银"],
    "贵金属": ["贵金属"],
    "铜": ["工业金属", "有色金属", "铜"],
    "碳酸锂": ["能源金属", "锂矿"],
    "石油": ["油气开采及服务", "油气开采", "石油石化"],
    "原油": ["油气开采及服务", "油气开采", "石油石化"],
    "油气": ["油气开采及服务", "油气开采", "石油石化"],
    "化工": ["化学原料", "化学制品", "基础化工"],
    "化学": ["化学原料", "化学制品", "基础化工"],
    "算力": [
        "算力",
        "人工智能",
        "算力租赁",
        "东数西算(算力)",
        "IT服务",
        "计算机设备",
        "光模块",
        "服务器",
        "通信设备",
        "半导体",
    ],
    "ai": [
        "人工智能",
        "算力",
        "算力租赁",
        "东数西算(算力)",
        "IT服务",
        "计算机设备",
        "半导体",
    ],
    "人工智能": [
        "人工智能",
        "算力",
        "算力租赁",
        "东数西算(算力)",
        "IT服务",
        "计算机设备",
    ],
    "算力中心": [
        "算力",
        "算力租赁",
        "东数西算(算力)",
        "IT服务",
        "计算机设备",
        "光模块",
        "服务器",
        "通信设备",
    ],
    "数据中心": [
        "算力",
        "东数西算(算力)",
        "IT服务",
        "计算机设备",
        "光模块",
        "服务器",
        "通信设备",
    ],
    "ai算力": [
        "算力",
        "人工智能",
        "算力租赁",
        "东数西算(算力)",
        "IT服务",
        "计算机设备",
        "光模块",
        "服务器",
        "半导体",
    ],
    "半导体": ["半导体", "存储芯片", "集成电路"],
    "芯片": ["半导体", "存储芯片", "集成电路"],
    "存储芯片": ["存储芯片", "半导体"],
    "集成电路": ["半导体", "集成电路", "存储芯片"],
    "光模块": ["光模块", "通信设备", "算力"],
    "航运": ["航运港口"],
    "白酒": ["白酒", "食品饮料"],
}

LOCAL_FALLBACK_RULES = (
    (
        ("氧化铝", "alumina", "bauxite", "铝土矿"),
        "氧化铝供需偏紧与涨价传导",
        "上游铝土矿及氧化铝生产企业盈利弹性放大，下游外购氧化铝的加工环节面临成本承压。",
        [
            dict(
                segment="上游铝土矿与一体化铝企",
                logic="掌握上游矿石与氧化铝产能的企业直接受益于涨价与库存去化",
                sectors=["工业金属", "铝"],
            )
        ],
        [
            dict(
                segment="下游铝加工与轻量化厂商",
                logic="外购高价氧化铝及电解铝原料推高生产成本，挤压加工费毛利",
                sectors=["铝加工", "汽车轻量化"],
            )
        ],
    ),
    (
        ("沪铝", "外盘铝", "电解铝", "aluminum"),
        "铝价上涨与去库共振催化",
        "内外盘铝价走强并伴随库存下降，上游电解铝与工业金属板块景气度回升。",
        [
            dict(
                segment="上游电解铝与工业金属",
                logic="铝价抬升叠加低库存放大吨铝盈利空间",
                sectors=["工业金属", "铝"],
            )
        ],
        [
            dict(
                segment="下游铝型材与汽车轻量化",
                logic="原料采购成本上升，短期毛利率承压",
                sectors=["铝加工", "汽车轻量化"],
            )
        ],
    ),
    (
        (
            "data center",
            "ai infrastructure",
            "capex",
            "capital expenditure",
            "gpu",
            "nvidia",
            "openai",
            "算力",
            "数据中心",
            "光模块",
            "大模型资本开支",
        ),
        "海外科技巨头加码 AI 算力资本开支催化",
        "头部科技巨头扩建 AI 数据中心与算力基础设施，直接拉动高速光模块、服务器与半导体供应链订单预期。",
        [
            dict(
                segment="AI 算力基础设施（光模块/服务器/半导体）",
                logic="资本开支上修直接转化为高速光互联、AI 服务器及芯片核心供应链需求",
                sectors=["算力", "光模块", "服务器", "半导体"],
            )
        ],
        [
            dict(
                segment="传统通用 IT 硬件与高耗能配套外包",
                logic="客户资本开支向 AI 算力倾斜，传统非 AI 服务器预算受到挤出",
                sectors=["传统IT硬件"],
            )
        ],
    ),
    (
        ("hbm", "dram", "nand", "memory", "micron", "存储芯片", "存储涨价", "美光"),
        "全球存储芯片周期涨价与 AI HBM 需求催化",
        "AI 服务器拉动 HBM 与高端存储芯片涨价，国内存储设计及半导体产业链迎来景气传导。",
        [
            dict(
                segment="存储芯片与半导体供应链",
                logic="存储合约价与现货价同步上行，改善行业盈利周期",
                sectors=["存储芯片", "半导体"],
            )
        ],
        [
            dict(
                segment="下游消费电子整机组装",
                logic="存储器件 BOM 成本上升，低端终端利润率承压",
                sectors=["消费电子终端"],
            )
        ],
    ),
    (
        ("黄金", "金价", "gold", "贵金属"),
        "国际金价走强催化贵金属板块",
        "外盘金价与避险/降息预期共振走强，上游金矿企业量价齐升。",
        [
            dict(
                segment="上游黄金开采与贵金属",
                logic="矿产金成本相对刚性，金价上涨直接增厚归母净利",
                sectors=["贵金属", "黄金"],
            )
        ],
        [
            dict(
                segment="下游黄金珠宝零售",
                logic="高金价阶段性抑制终端克重消费意愿",
                sectors=["珠宝首饰"],
            )
        ],
    ),
    (
        ("铜", "copper", "沪铜", "美铜"),
        "铜矿供给偏紧与铜价上涨催化",
        "全球铜供需缺口与电网/算力耗铜需求共振，利好上游铜矿冶炼。",
        [
            dict(
                segment="上游铜矿与工业金属",
                logic="铜价上涨直接增厚拥有自有矿山资源的企业盈利",
                sectors=["工业金属", "铜"],
            )
        ],
        [
            dict(
                segment="下游线缆与家电制造",
                logic="铜材成本占比高，原材料涨价短期挤压加工利润",
                sectors=["电网线缆", "家用电器"],
            )
        ],
    ),
    (
        ("原油", "油价", "crude", "brent", "opec"),
        "国际油价上行催化油气开采链",
        "原油价格抬升增厚上游油气开采现金流，同时抬高航空与下游炼化燃料成本。",
        [
            dict(
                segment="上游油气开采与油服",
                logic="油价中枢上移直接提升桶油盈利与资本开支景气",
                sectors=["油气开采", "油服工程"],
            )
        ],
        [
            dict(
                segment="航空运输与下游化工",
                logic="航油与石化原料成本上升，盈利阶段性承压",
                sectors=["航空运输", "基础化工下游"],
            )
        ],
    ),
)

NOISE_BLACKLIST = (
    "早安",
    "晚安",
    "午评",
    "收评",
    "收盘点评",
    "主力资金流向",
    "资金流向",
    "互动易",
    "投资者提问",
    "股民热议",
    "券商晨会",
    "大宗交易明细",
    "每日一句",
    "行情速递",
    "市场综述",
    "免责声明",
    "闲聊",
    "广告推广",
    "早盘播报",
    "尾盘播报",
)

HIGH_VALUE_KEYWORDS = (
    "涨价",
    "提价",
    "去库",
    "仓单",
    "减产",
    "停产",
    "扩产",
    "缺口",
    "供需",
    "算力",
    "数据中心",
    "光模块",
    "半导体",
    "存储",
    "芯片",
    "氧化铝",
    "电解铝",
    "沪铝",
    "铝",
    "黄金",
    "铜",
    "碳酸锂",
    "原油",
    "集运",
    "机器人",
    "固态电池",
    "政策",
    "补贴",
    "关税",
    "回购",
    "增持",
    "解禁",
    "减持",
    "业绩",
    "并购",
    "8-k",
    "capex",
    "capital expenditure",
    "data center",
    "gpu",
    "nvidia",
    "openai",
    "amd",
    "tsmc",
    "micron",
    "apple",
    "tesla",
    "shortage",
    "price hike",
    "supply agreement",
    "expansion",
    "aluminum",
    "alumina",
    "copper",
    "gold",
)

REGIME_LABELS = {
    "TAILWIND": "外围顺风",
    "NEUTRAL": "外围中性",
    "HEADWIND": "外围逆风",
}
CNH_LABELS = {
    "APPRECIATION": "人民币升值（利好外资）",
    "DEPRECIATION": "人民币贬值（外资承压）",
    "FLAT": "人民币平稳",
    "UNKNOWN": "汇率暂缺",
}
MARKET_SOURCE_LABELS = {
    "YAHOO_GLOBAL": "外盘 Yahoo",
    "THS_FUTURES": "国内期货主连",
    "AKSHARE_SPOT": "细分现货",
}
BASIS_LABELS = {
    "PREMIUM": "现货升水",
    "DISCOUNT": "现货贴水",
    "FLAT": "平水",
    "UNKNOWN": "暂无基差",
}
RESONANCE_LABELS = {
    "STRONG_RESONANCE": "强共振",
    "PRICE_WATCH": "涨价关注",
    "DESTOCK_LURK": "去库潜伏",
    "DROP_WARN": "跌价警示",
    "NORMAL": "常规",
}
RESONANCE_PRIORITY = {
    "STRONG_RESONANCE": 0,
    "DROP_WARN": 1,
    "PRICE_WATCH": 2,
    "DESTOCK_LURK": 3,
    "NORMAL": 4,
}
CROWDING_LABELS = {
    "LURKING": "萌芽潜伏期",
    "MAIN_DIVERGENCE": "主升分歧期",
    "OVERHEATED": "极度拥挤过热预警（只卖不买）",
    "NEW_CONCEPT": "新概念·暂无历史分位",
}
SOURCE_TYPE_LABELS = {
    "THS_FLASH": "同花顺快讯",
    "THS_TOPIC": "同花顺热门专题",
    "THS_ANOMALY": "同花顺异动解读",
    "SEC_8K": "SEC 8-K",
    "GLOBAL_RSS": "全球 RSS",
    "COMMODITY": "商品涨价链",
}
BOARD_LABELS = {
    "MAIN": "沪深主板",
    "CHINEXT": "创业板",
    "STAR": "科创板",
    "BSE": "北交所",
}

_STOCK_CODE_RE = re.compile(
    r"(?<![0-9])(?:[036][0-9]{5}|[489][0-9]{5})(?:\.(?:SH|SZ|BJ))?(?![0-9])", re.I
)

# Concurrency guards & batch limits
_RUN_LOCK = threading.Lock()
_SANDBOX_LOCK = threading.Lock()
_SANDBOX_INFLIGHT = False
_SANDBOX_LAST_TS: float | None = None
SANDBOX_COOLDOWN_SEC = 15.0
_sandbox_clock = time.monotonic
MAX_LLM_CALLS_PER_BATCH = 12
RADAR_BATCH_TIMEOUT_SEC = 180.0
MIN_CROWDING_HISTORY_DAYS = 5


def try_acquire_run_lock() -> bool:
    """Non-blocking acquisition of the global radar single-flight run lock."""
    return _RUN_LOCK.acquire(blocking=False)


def release_run_lock() -> None:
    """Safely release the global radar single-flight run lock."""
    try:
        _RUN_LOCK.release()
    except RuntimeError:
        pass


def is_run_locked() -> bool:
    """Return True if a radar batch run currently holds the single-flight lock."""
    return _RUN_LOCK.locked()


def reset_sandbox_lock():
    """Reset sandbox cooldown state (used by deterministic tests)."""
    global _SANDBOX_INFLIGHT, _SANDBOX_LAST_TS
    with _SANDBOX_LOCK:
        _SANDBOX_INFLIGHT = False
        _SANDBOX_LAST_TS = None


# =============================================================================
# Settings & DTO Serializers (100% aligned with OpenAPI v2.0.0)
# =============================================================================


def radar_settings_row(c) -> dict:
    row = one(c, "select * from radar_settings where id=1")
    if not row:
        c.execute("insert or ignore into radar_settings (id) values (1)")
        row = one(c, "select * from radar_settings where id=1")
    return row


def rss_dto(r: dict) -> dict:
    return dict(
        id=int(r["id"]),
        name=r["name"],
        url=r["url"],
        category=r["category"],
        isPreset=bool(r["is_preset"]),
        enabled=bool(r["enabled"]),
        consecutiveFailures=int(r["consecutive_failures"] or 0),
        lastOkAt=r.get("last_ok_at"),
        lastErrorAt=r.get("last_error_at"),
        lastErrorMsg=r.get("last_error_msg"),
    )


def source_health_dto(r: dict) -> dict:
    return dict(
        sourceKey=r["source_key"],
        displayName=r["display_name"],
        status=r["status"],
        lastOkAt=r.get("last_ok_at"),
        lastErrorAt=r.get("last_error_at"),
        consecutiveFailures=int(r["consecutive_failures"] or 0),
        latencyMs=r.get("latency_ms"),
        message=r.get("message") or "",
    )


def run_dto(r: dict | None) -> dict | None:
    if not r:
        return None
    return dict(
        id=int(r["id"]),
        mode=r["mode"],
        status=r["status"],
        rawItemsCount=int(r["raw_items_count"] or 0),
        filteredItemsCount=int(r["filtered_items_count"] or 0),
        noiseReductionPct=str(r["noise_reduction_pct"] or "0.00"),
        llmCallsCount=int(r["llm_calls_count"] or 0),
        eventsCreatedCount=int(r["events_created_count"] or 0),
        alertsSentCount=int(r["alerts_sent_count"] or 0),
        errorMessage=r.get("error_message"),
        startedAt=r["started_at"],
        finishedAt=r.get("finished_at"),
    )


def macro_dto(r: dict | None) -> dict | None:
    if not r:
        return None
    return dict(
        tradeDate=r["trade_date"],
        capturedAt=r["captured_at"],
        regime=r["regime"],
        regimeLabel=REGIME_LABELS.get(r["regime"], "外围中性"),
        totalScore=int(r["total_score"]),
        cnhRate=r.get("cnh_rate"),
        cnhChangePct=r.get("cnh_change_pct"),
        cnhDirection=r["cnh_direction"],
        cnhDirectionLabel=CNH_LABELS.get(r["cnh_direction"], "汇率暂缺"),
        tnxYield=r.get("tnx_yield"),
        tnxChangeBp=r.get("tnx_change_bp"),
        dxyValue=r.get("dxy_value"),
        dxyChangePct=r.get("dxy_change_pct"),
        hxcChangePct=r.get("hxc_change_pct"),
        hstechChangePct=r.get("hstech_change_pct"),
        soxChangePct=r.get("sox_change_pct"),
        usMarketClosed=bool(r["us_market_closed"]),
        plainSummary=r.get("plain_summary") or "",
        usTechBenchmarks=json.loads(r.get("us_tech_json") or "[]"),
        sourceNotes=json.loads(r.get("source_notes_json") or "[]"),
    )


def commodity_dto(r: dict) -> dict:
    return dict(
        id=int(r["id"]),
        tradeDate=r["trade_date"],
        symbol=r["symbol"],
        name=r["name"],
        marketSource=r["market_source"],
        marketSourceLabel=MARKET_SOURCE_LABELS.get(
            r["market_source"], r["market_source"]
        ),
        latestPrice=r.get("latest_price"),
        unit=r.get("unit") or "",
        change1dPct=r.get("change_1d_pct"),
        change5dPct=r.get("change_5d_pct"),
        is60dHigh=bool(r["is_60d_high"]),
        receipt5dChangePct=r.get("receipt_5d_change_pct"),
        basisValue=r.get("basis_value"),
        basisStatus=r["basis_status"],
        basisLabel=BASIS_LABELS.get(r["basis_status"], "暂无基差"),
        resonanceLevel=r["resonance_level"],
        resonanceLabel=RESONANCE_LABELS.get(r["resonance_level"], "常规"),
        benefitSectors=json.loads(r.get("benefit_sectors_json") or "[]"),
        pressureSectors=json.loads(r.get("pressure_sectors_json") or "[]"),
        holdingRelated=bool(r["holding_related"]),
        dataDelayed=bool(r["data_delayed"]),
        updatedAt=r["updated_at"],
    )


def crowding_dto(r: dict, window_days: int = 120) -> dict:
    active = (
        r.get("percentile_250d")
        if window_days == 250 and r.get("percentile_250d") is not None
        else r.get("percentile_120d")
    )
    return dict(
        tradeDate=r["trade_date"],
        sectorCode=r["sector_code"],
        sectorName=r["sector_name"],
        change1dPct=r.get("change_1d_pct"),
        turnover=str(r["turnover"] or "0.00"),
        marketTotalTurnover=str(r["market_total_turnover"] or "0.00"),
        turnoverSharePct=str(r["turnover_share_pct"] or "0.00"),
        percentile120d=r.get("percentile_120d"),
        percentile250d=r.get("percentile_250d"),
        activePercentile=active,
        volumeRatio5To20=r.get("volume_ratio_5_20"),
        historyDays=int(r["history_days"] or 0),
        crowdingStage=r["crowding_stage"],
        crowdingLabel=CROWDING_LABELS.get(r["crowding_stage"], r["crowding_stage"]),
        catalystCount=int(r["catalyst_count"] or 0),
    )


def event_summary_dto(r: dict) -> dict:
    return dict(
        id=int(r["id"]),
        tradeDate=r["trade_date"],
        publishedAt=r["published_at"],
        tier=r["tier"],
        sourceType=r["source_type"],
        sourceTypeLabel=SOURCE_TYPE_LABELS.get(r["source_type"], r["source_type"]),
        sourceName=r["source_name"],
        originalTitle=r["original_title"],
        zhTitle=r["zh_title"],
        sourceUrl=r.get("source_url"),
        anchoredSectors=json.loads(r.get("anchored_sectors_json") or "[]"),
        crowdingStage=r["crowding_stage"],
        crowdingLabel=CROWDING_LABELS.get(r["crowding_stage"], r["crowding_stage"]),
        holdingRelated=bool(r["holding_related"]),
        bookmarked=bool(r["bookmarked"]),
        riskFoldedCount=int(r["risk_folded_count"] or 0),
        llmUsed=bool(r["llm_used"]),
        llmDegraded=bool(r["llm_degraded"]),
        pushStatus=r["push_status"],
    )


def event_detail_dto(
    r: dict,
    *,
    hide_unallowed_boards: bool = False,
    watchlist_codes: set[str] | None = None,
) -> dict:
    benchmarks = json.loads(r.get("benchmark_leaders_json") or "[]")
    core = json.loads(r.get("candidates_json") or "[]")
    folded = json.loads(r.get("risk_folded_json") or "[]")
    if watchlist_codes is not None:
        for group in (benchmarks, core, folded):
            for item in group:
                item["inWatchlist"] = item.get("code") in watchlist_codes
    if hide_unallowed_boards:
        benchmarks = []
        core = [x for x in core if x.get("boardAllowed", True)]
        folded = [x for x in folded if x.get("boardAllowed", True)]
    return event_summary_dto(r) | dict(
        originalSnippet=r.get("original_snippet") or "",
        plainEssence=r.get("plain_essence") or "",
        benefitChain=json.loads(r.get("benefit_chain_json") or "[]"),
        pressureChain=json.loads(r.get("pressure_chain_json") or "[]"),
        benchmarkLeaders=benchmarks,
        coreCandidates=core,
        riskFoldedCandidates=folded,
        riskFoldedCount=len(folded),
    )


def sandbox_dto(r: dict, *, watchlist_codes: set[str] | None = None) -> dict:
    benchmarks = json.loads(r.get("benchmark_leaders_json") or "[]")
    core = json.loads(r.get("candidates_json") or "[]")
    folded = json.loads(r.get("risk_folded_json") or "[]")
    if watchlist_codes is not None:
        for group in (benchmarks, core, folded):
            for item in group:
                item["inWatchlist"] = item.get("code") in watchlist_codes
    inp = r["input_text"] or ""
    preview = inp[:80] + ("…" if len(inp) > 80 else "")
    return dict(
        id=int(r["id"]),
        createdTradeDate=r["created_trade_date"],
        createdAt=r["created_at"],
        inputText=inp,
        inputPreview=preview,
        onlyAllowedBoards=bool(r["only_allowed_boards"]),
        foldRiskStocks=bool(r["fold_risk_stocks"]),
        llmUsed=bool(r["llm_used"]),
        llmDegraded=bool(r["llm_degraded"]),
        zhTitle=r["zh_title"],
        plainEssence=r["plain_essence"],
        benefitChain=json.loads(r.get("benefit_chain_json") or "[]"),
        pressureChain=json.loads(r.get("pressure_chain_json") or "[]"),
        anchoredSectors=json.loads(r.get("anchored_sectors_json") or "[]"),
        crowdingStage=r["crowding_stage"],
        crowdingLabel=CROWDING_LABELS.get(r["crowding_stage"], r["crowding_stage"]),
        benchmarkLeaders=benchmarks,
        coreCandidates=core,
        riskFoldedCandidates=folded,
        riskFoldedCount=int(r["risk_folded_count"] or 0),
        top3Stocks=json.loads(r.get("top3_codes_json") or "[]"),
        ret1dSector=r.get("ret_1d_sector"),
        ret1dTop3=r.get("ret_1d_top3"),
        ret3dSector=r.get("ret_3d_sector"),
        ret3dTop3=r.get("ret_3d_top3"),
        ret5dSector=r.get("ret_5d_sector"),
        ret5dTop3=r.get("ret_5d_top3"),
        ret10dSector=r.get("ret_10d_sector"),
        ret10dTop3=r.get("ret_10d_top3"),
    )


def get_radar_settings(c) -> dict:
    cfg = radar_settings_row(c)
    rss_list = [
        rss_dto(x) for x in rows(c, "select * from radar_rss_sources order by id asc")
    ]
    health_list = [
        source_health_dto(x)
        for x in rows(c, "select * from radar_source_health order by source_key asc")
    ]
    return dict(
        yahooEnabled=bool(cfg["yahoo_enabled"]),
        secEnabled=bool(cfg["sec_enabled"]),
        secUserAgent=cfg["sec_user_agent"],
        rssEnabled=bool(cfg["rss_enabled"]),
        akshareEnabled=bool(cfg["akshare_enabled"]),
        usTechSymbols=json.loads(cfg["us_tech_symbols_json"] or "[]"),
        premarketBatchTime=cfg["premarket_batch_time"],
        postmarketBatchTime=cfg["postmarket_batch_time"],
        intradayIntervalMin=int(cfg["intraday_interval_min"]),
        sTierPushEnabled=bool(cfg["s_tier_push_enabled"]),
        sTierDailyLimit=int(cfg["s_tier_daily_limit"]),
        commodity1dPctThreshold=str(cfg["commodity_1d_pct_threshold"]),
        commodity5dPctThreshold=str(cfg["commodity_5d_pct_threshold"]),
        receipt5dDropThreshold=str(cfg["receipt_5d_drop_threshold"]),
        crowdingOverheatPct=int(cfg["crowding_overheat_pct"]),
        crowdingWindowDays=int(cfg["crowding_window_days"]),
        highPos10dPct=int(cfg["high_pos_10d_pct"]),
        highPos20dPct=int(cfg["high_pos_20d_pct"]),
        unlockRatioThresholdPct=str(cfg["unlock_ratio_threshold_pct"]),
        earningsBlindboxDays=int(cfg["earnings_blindbox_days"]),
        rssSources=rss_list,
        sourceHealth=health_list,
    )


# =============================================================================
# 1. Global Macro & CNH Direction Guard (AC-18)
# =============================================================================


def compute_macro_snapshot(
    yahoo_data: dict[str, dict],
    us_tech_symbols: list[str],
    *,
    trade_date: str | None = None,
    us_market_closed: bool = False,
) -> dict:
    """Compute global overnight macro regime with strict CNH=X direction guard.

    NEVER touches V1.0 market_temperature_snapshots.
    """
    day = trade_date or today()
    notes: list[str] = []
    score = 0

    # 1. CNH=X (USD per 1 CNH): falling value (negative pct) = RMB APPRECIATION (+1)
    cnh = yahoo_data.get("CNH=X")
    cnh_rate = (
        money(cnh["latest_price"], "0.0001")
        if cnh and cnh.get("latest_price") is not None
        else None
    )
    cnh_chg = cnh.get("change_1d_pct") if cnh else None
    if cnh_chg is None:
        cnh_dir = "UNKNOWN"
        notes.append("离岸人民币 CNH=X 数据暂缺")
    elif cnh_chg <= -0.30:
        cnh_dir = "APPRECIATION"
        score += 1
    elif cnh_chg >= 0.30:
        cnh_dir = "DEPRECIATION"
        score -= 1
    else:
        cnh_dir = "FLAT"

    # 2. 10Y US Treasury Yield ^TNX
    tnx = yahoo_data.get("^TNX")
    tnx_yield = (
        money(tnx["latest_price"])
        if tnx and tnx.get("latest_price") is not None
        else None
    )
    tnx_bp = tnx.get("change_bp") if tnx else None
    if tnx_bp is None:
        notes.append("10年期美债收益率 ^TNX 暂缺")
    elif tnx_bp <= -5.0:
        score += 1
    elif tnx_bp >= 8.0:
        score -= 1

    # 3. China Assets (^HXC / HSTECH.HK average of available, compatible with legacy ^HSTECH)
    hxc = yahoo_data.get("^HXC")
    hstech = yahoo_data.get("HSTECH.HK") or yahoo_data.get("^HSTECH")
    hxc_chg = hxc.get("change_1d_pct") if hxc else None
    hstech_chg = hstech.get("change_1d_pct") if hstech else None
    china_vals = [v for v in (hxc_chg, hstech_chg) if v is not None]
    if china_vals:
        china_avg = sum(china_vals) / len(china_vals)
        if china_avg >= 1.5:
            score += 1
        elif china_avg <= -1.5:
            score -= 1
    else:
        notes.append("金龙/恒科指数暂缺（或休市）")

    # 4. Global Semiconductor Risk Appetite ^SOX
    sox = yahoo_data.get("^SOX")
    sox_chg = sox.get("change_1d_pct") if sox else None
    if sox_chg is None:
        notes.append("费城半导体 ^SOX 暂缺（美股昨夜休市或数据延迟）")
    elif sox_chg >= 1.5:
        score += 1
    elif sox_chg <= -1.5:
        score -= 1

    # DXY optional display
    dxy = yahoo_data.get("DX-Y.NYB")
    dxy_val = (
        money(dxy["latest_price"])
        if dxy and dxy.get("latest_price") is not None
        else None
    )
    dxy_chg = (
        money(dxy["change_1d_pct"])
        if dxy and dxy.get("change_1d_pct") is not None
        else None
    )

    if not us_market_closed and (sox_chg is None and hxc_chg is None):
        us_market_closed = True

    if score >= 2:
        regime = "TAILWIND"
    elif score <= -2:
        regime = "HEADWIND"
    else:
        regime = "NEUTRAL"

    # Build US 9 tech benchmarks
    benchmarks = []
    for sym in us_tech_symbols:
        item = yahoo_data.get(sym)
        meta_name, mapped = US_TECH_META.get(sym, (sym, ["科技"]))
        chg = item.get("change_1d_pct") if item else None
        benchmarks.append(
            dict(
                symbol=sym,
                name=meta_name,
                latestPrice=money(item["latest_price"])
                if item and item.get("latest_price") is not None
                else None,
                changePct=money(chg) if chg is not None else None,
                highlight=bool(chg is not None and abs(chg) >= 3.0),
                mappedSectors=mapped,
                updatedAt=item.get("updated_at") if item else None,
            )
        )

    # Plain Chinese summary
    parts = []
    if cnh_dir == "APPRECIATION":
        parts.append("离岸人民币升值利好外资偏好")
    elif cnh_dir == "DEPRECIATION":
        parts.append("离岸人民币贬值带来短期外资承压")
    elif cnh_dir == "FLAT":
        parts.append("离岸人民币汇率总体平稳")
    if tnx_bp is not None:
        if tnx_bp <= -5.0:
            parts.append("10年美债收益率明显回落")
        elif tnx_bp >= 8.0:
            parts.append("10年美债收益率上行施压估值")
    if us_market_closed:
        parts.append("美股昨夜休市（仅按有效因子计分）")
    elif notes:
        parts.append("部分外盘因子暂缺（仅按有效因子计分）")

    advice = {
        "TAILWIND": "今日外围环境偏顺风，早盘若遇回调可按纪律关注低吸机会。",
        "HEADWIND": "今日外围环境偏逆风，早盘切忌盲目追高，优先防范持仓风险。",
        "NEUTRAL": "今日外围情绪中性，重点关注国内盘面结构与低拥挤风口。",
    }[regime]
    plain_summary = ("，".join(parts) + "；" if parts else "") + advice

    return dict(
        trade_date=day,
        captured_at=stamp(),
        regime=regime,
        total_score=score,
        cnh_rate=cnh_rate,
        cnh_change_pct=money(cnh_chg) if cnh_chg is not None else None,
        cnh_direction=cnh_dir,
        tnx_yield=tnx_yield,
        tnx_change_bp=money(tnx_bp) if tnx_bp is not None else None,
        dxy_value=dxy_val,
        dxy_change_pct=dxy_chg,
        hxc_change_pct=money(hxc_chg) if hxc_chg is not None else None,
        hstech_change_pct=money(hstech_chg) if hstech_chg is not None else None,
        sox_change_pct=money(sox_chg) if sox_chg is not None else None,
        us_market_closed=1 if us_market_closed else 0,
        us_tech_json=dumps(benchmarks),
        plain_summary=plain_summary,
        source_notes_json=dumps(notes),
    )


def save_macro_snapshot(c, snap: dict) -> dict:
    insert(c, "radar_macro_snapshots", snap)
    return macro_dto(snap)


# =============================================================================
# 2. Commodity Price & Destocking Resonance + Holding Binding (AC-19)
# =============================================================================


def _get_user_exposure(c) -> tuple[set[str], set[str], set[str], set[str]]:
    """Return (codes, names, sectors, commodity_keywords) for V1.0 portfolio_positions & watchlist_items."""
    held = rows(
        c, "select code, thscode, name from portfolio_positions where total_shares > 0"
    )
    watched = rows(c, "select code, thscode, name from watchlist_items")
    combined = held + watched
    codes = {r["code"] for r in combined}
    thscodes = [r["thscode"] for r in combined]
    names = {r["name"] for r in combined}
    sectors: set[str] = set()
    if thscodes:
        with market() as m:
            for r in rows(
                m,
                "select distinct sector_name from sector_constituents where thscode in (select unnest(?::varchar[]))",
                thscodes,
            ):
                sectors.add(r["sector_name"])
    # Infer extra sector/commodity keywords from stock names (e.g. 南山铝业 -> 铝 / 工业金属)
    comm_keywords: set[str] = set()
    for n in names:
        for meta in COMMODITY_META.values():
            if any(kw in n.lower() for kw in meta["keywords"]):
                sectors.update(meta["benefit"])
                comm_keywords.update(meta["keywords"])
    for sec in list(sectors):
        for meta in COMMODITY_META.values():
            if any(s in sec or sec in s for s in meta["benefit"]):
                comm_keywords.update(meta["keywords"])
    return codes, names, sectors, comm_keywords


def evaluate_commodity_signal(
    raw: dict,
    cfg: dict,
    user_sectors: set[str],
    user_names: set[str],
) -> dict:
    """Classify commodity resonance level & bind user holdings."""
    symbol = raw["symbol"]
    meta = COMMODITY_META.get(
        symbol,
        dict(
            name=raw.get("name") or symbol,
            unit=raw.get("unit") or "",
            benefit=raw.get("benefit_sectors") or [],
            pressure=raw.get("pressure_sectors") or [],
            keywords=[],
        ),
    )
    benefit = list(raw.get("benefit_sectors") or meta["benefit"])
    pressure = list(raw.get("pressure_sectors") or meta["pressure"])

    t1d = float(D(str(cfg["commodity_1d_pct_threshold"])))
    t5d = float(D(str(cfg["commodity_5d_pct_threshold"])))
    trec = float(D(str(cfg["receipt_5d_drop_threshold"])))

    chg1d = (
        float(raw["change_1d_pct"]) if raw.get("change_1d_pct") is not None else None
    )
    chg5d = (
        float(raw["change_5d_pct"]) if raw.get("change_5d_pct") is not None else None
    )
    is60 = bool(raw.get("is_60d_high"))
    rec5d = (
        float(raw["receipt_5d_change_pct"])
        if raw.get("receipt_5d_change_pct") is not None
        else None
    )
    basis_val = (
        float(raw["basis_value"]) if raw.get("basis_value") is not None else None
    )
    basis_strengthened = bool(raw.get("basis_strengthened"))

    if basis_val is None:
        basis_status = "UNKNOWN"
    elif basis_val > 0:
        basis_status = "PREMIUM"
    elif basis_val < 0:
        basis_status = "DISCOUNT"
    else:
        basis_status = "FLAT"

    holding_related = bool(raw.get("holding_related"))
    if not holding_related:
        all_mapped = set(benefit) | set(pressure)
        for us in user_sectors:
            if any(s in us or us in s for s in all_mapped):
                holding_related = True
                break
    if not holding_related:
        for nm in user_names:
            if any(kw in nm.lower() for kw in meta.get("keywords", [])):
                holding_related = True
                break

    price_anomaly = (
        (chg1d is not None and chg1d >= t1d)
        or (chg5d is not None and chg5d >= t5d)
        or is60
    )
    destock_or_premium = (rec5d is not None and rec5d <= -trec) or (
        basis_val is not None and basis_val > 0 and basis_strengthened
    )

    if price_anomaly and destock_or_premium:
        level = "STRONG_RESONANCE"
    elif price_anomaly:
        level = "PRICE_WATCH"
    elif destock_or_premium:
        level = "DESTOCK_LURK"
    elif chg1d is not None and chg1d <= -t1d and holding_related:
        level = "DROP_WARN"
    else:
        level = "NORMAL"

    return dict(
        trade_date=raw.get("trade_date") or today(),
        symbol=symbol,
        name=raw.get("name") or meta["name"],
        market_source=raw.get("market_source") or "THS_FUTURES",
        latest_price=str(raw["latest_price"])
        if raw.get("latest_price") is not None
        else None,
        unit=raw.get("unit") or meta["unit"],
        change_1d_pct=money(chg1d) if chg1d is not None else None,
        change_5d_pct=money(chg5d) if chg5d is not None else None,
        is_60d_high=1 if is60 else 0,
        receipt_5d_change_pct=money(rec5d) if rec5d is not None else None,
        basis_value=money(basis_val) if basis_val is not None else None,
        basis_status=basis_status,
        resonance_level=level,
        benefit_sectors_json=dumps(benefit),
        pressure_sectors_json=dumps(pressure),
        holding_related=1 if holding_related else 0,
        data_delayed=1 if raw.get("data_delayed") else 0,
        updated_at=stamp(),
    )


def save_commodity_signals(c, signals: list[dict]) -> list[dict]:
    saved = []
    for sig in signals:
        c.execute(
            """insert or replace into radar_commodity_signals (
                trade_date, symbol, name, market_source, latest_price, unit,
                change_1d_pct, change_5d_pct, is_60d_high, receipt_5d_change_pct,
                basis_value, basis_status, resonance_level, benefit_sectors_json,
                pressure_sectors_json, holding_related, data_delayed, updated_at
            ) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                sig["trade_date"],
                sig["symbol"],
                sig["name"],
                sig["market_source"],
                sig["latest_price"],
                sig["unit"],
                sig["change_1d_pct"],
                sig["change_5d_pct"],
                sig["is_60d_high"],
                sig["receipt_5d_change_pct"],
                sig["basis_value"],
                sig["basis_status"],
                sig["resonance_level"],
                sig["benefit_sectors_json"],
                sig["pressure_sectors_json"],
                sig["holding_related"],
                sig["data_delayed"],
                sig["updated_at"],
            ),
        )
        row = one(
            c,
            "select * from radar_commodity_signals where trade_date=? and symbol=?",
            sig["trade_date"],
            sig["symbol"],
        )
        if row:
            saved.append(commodity_dto(row))
    return saved


# =============================================================================
# 3. Sector Crowding Cycle Thermometer (AC-20)
# =============================================================================


def compute_sector_crowding(
    c,
    m,
    *,
    trade_date: str,
    sector_code: str,
    sector_name: str,
    sector_turnover: float,
    market_total_turnover: float,
    close: float | None = None,
    change_1d_pct: float | None = None,
    upper_shadow_pullback_pct: float = 0.0,
    catalyst_count: int = 0,
) -> dict:
    """Compute crowding percentile (120d/250d) & stage, persisting to DuckDB & SQLite."""
    cfg = radar_settings_row(c)
    overheat_pct = float(cfg["crowding_overheat_pct"])
    window_days = int(cfg["crowding_window_days"])

    share_dec = (
        D(str(sector_turnover)) * D("100") / D(str(market_total_turnover))
        if market_total_turnover and market_total_turnover > 0
        else D("0")
    )
    share_str = money(share_dec)
    share_val = float(share_str)

    m.execute(
        """insert or replace into sector_turnover_history
        (sector_code, sector_name, trade_date, close, change_1d_pct,
         turnover, market_total_turnover, turnover_share_pct)
        values (?,?,?,?,?,?,?,?)""",
        [
            sector_code,
            sector_name,
            trade_date,
            close,
            change_1d_pct,
            float(sector_turnover),
            float(market_total_turnover),
            share_val,
        ],
    )

    hist = rows(
        m,
        """select trade_date, turnover, turnover_share_pct
        from sector_turnover_history
        where sector_code=? and trade_date<=?
        order by trade_date desc limit 250""",
        sector_code,
        trade_date,
    )
    history_days = len(hist)

    def _percentile(window: int) -> float | None:
        if history_days < MIN_CROWDING_HISTORY_DAYS:
            return None
        sample = hist[:window]
        le_count = sum(
            1 for row in sample if float(row["turnover_share_pct"]) <= share_val
        )
        return round(le_count * 100.0 / len(sample), 2)

    p120 = _percentile(120)
    p250 = _percentile(250)

    vol_ratio = None
    if len(hist) >= 5:
        avg5 = sum(float(r["turnover"]) for r in hist[:5]) / 5.0
        w20 = hist[: min(20, len(hist))]
        avg20 = sum(float(r["turnover"]) for r in w20) / len(w20)
        if avg20 > 0:
            vol_ratio = round(avg5 / avg20, 2)

    active_p = p250 if window_days == 250 and p250 is not None else p120
    if history_days < MIN_CROWDING_HISTORY_DAYS or active_p is None:
        stage = "NEW_CONCEPT"
    elif active_p >= overheat_pct or (
        active_p >= 75.0 and upper_shadow_pullback_pct >= 2.0
    ):
        stage = "OVERHEATED"
    elif active_p < 50.0 and vol_ratio is not None and vol_ratio >= 1.15:
        stage = "LURKING"
    else:
        stage = "MAIN_DIVERGENCE"

    rec = dict(
        trade_date=trade_date,
        sector_code=sector_code,
        sector_name=sector_name,
        change_1d_pct=money(change_1d_pct) if change_1d_pct is not None else None,
        turnover=money(sector_turnover),
        market_total_turnover=money(market_total_turnover),
        turnover_share_pct=share_str,
        percentile_120d=money(p120) if p120 is not None else None,
        percentile_250d=money(p250) if p250 is not None else None,
        volume_ratio_5_20=money(vol_ratio) if vol_ratio is not None else None,
        history_days=history_days,
        crowding_stage=stage,
        catalyst_count=catalyst_count,
        updated_at=stamp(),
    )
    c.execute(
        """insert or replace into radar_sector_crowding (
            trade_date, sector_code, sector_name, change_1d_pct, turnover,
            market_total_turnover, turnover_share_pct, percentile_120d,
            percentile_250d, volume_ratio_5_20, history_days, crowding_stage,
            catalyst_count, updated_at
        ) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        tuple(rec.values()),
    )
    return crowding_dto(rec, window_days=window_days)


def sync_sector_crowding_from_duckdb(
    c,
    m,
    *,
    trade_date: str | None = None,
) -> int:
    """Vectorized DuckDB sync: backfill sector_turnover_history from index_daily_bars + daily_bars
    and compute crowding metrics for all real THS industry/concept sectors into SQLite radar_sector_crowding.
    Works seamlessly even when available history < 120 days (e.g. 82 trading days) as long as >= 5 days.
    """
    day = trade_date or today()

    def _as_date(val) -> date | None:
        if val is None:
            return None
        if isinstance(val, date):
            return val
        return date.fromisoformat(str(val)[:10])

    idx_bounds = m.execute(
        """
        SELECT MIN(trade_date), MAX(trade_date)
        FROM index_daily_bars
        WHERE index_type != 'BROAD'
          AND turnover IS NOT NULL
          AND turnover > 0
        """
    ).fetchone()
    min_idx_d = _as_date(idx_bounds[0]) if idx_bounds else None
    max_idx_d = _as_date(idx_bounds[1]) if idx_bounds else None

    if min_idx_d is not None and max_idx_d is not None:
        hist_bounds = m.execute(
            "SELECT MIN(trade_date), MAX(trade_date) FROM sector_turnover_history"
        ).fetchone()
        min_hist_d = _as_date(hist_bounds[0]) if hist_bounds else None
        max_hist_d = _as_date(hist_bounds[1]) if hist_bounds else None

        if (
            min_hist_d is not None
            and max_hist_d is not None
            and min_hist_d <= min_idx_d
        ):
            cand_start_d = max(min_idx_d, max_hist_d - timedelta(days=15))
            if cand_start_d > min_idx_d:
                has_gap = (
                    m.execute(
                        """
                        SELECT 1
                        FROM index_daily_bars i
                        JOIN (
                            SELECT DISTINCT trade_date
                            FROM daily_bars
                            WHERE trade_date >= ? AND trade_date < ?
                              AND turnover IS NOT NULL AND turnover > 0
                        ) d ON d.trade_date = i.trade_date
                        LEFT JOIN sector_turnover_history h
                          ON h.sector_code = i.index_code AND h.trade_date = i.trade_date
                        WHERE i.index_type != 'BROAD'
                          AND i.turnover IS NOT NULL AND i.turnover > 0
                          AND i.trade_date >= ? AND i.trade_date < ?
                          AND h.sector_code IS NULL
                        LIMIT 1
                        """,
                        [
                            min_idx_d.isoformat(),
                            cand_start_d.isoformat(),
                            min_idx_d.isoformat(),
                            cand_start_d.isoformat(),
                        ],
                    ).fetchone()
                    is not None
                )
                scan_start_d = min_idx_d if has_gap else cand_start_d
            else:
                scan_start_d = min_idx_d
        else:
            scan_start_d = min_idx_d

        lag_start_d = scan_start_d
        if scan_start_d > min_idx_d:
            lag_start_d = max(min_idx_d, scan_start_d - timedelta(days=15))
            prev_idx_row = m.execute(
                """
                SELECT MAX(trade_date)
                FROM index_daily_bars
                WHERE index_type != 'BROAD'
                  AND turnover IS NOT NULL
                  AND turnover > 0
                  AND trade_date < ?
                """,
                [scan_start_d.isoformat()],
            ).fetchone()
            prev_idx_d = _as_date(prev_idx_row[0]) if prev_idx_row else None
            if prev_idx_d is not None and prev_idx_d < lag_start_d:
                lag_start_d = max(min_idx_d, prev_idx_d)

        scan_start = scan_start_d.isoformat()
        lag_start = lag_start_d.isoformat()
        scan_end = max_idx_d.isoformat()

        # 1. Bounded vectorized backfill / incremental refresh of sector_turnover_history
        m.execute(
            """
            INSERT OR REPLACE INTO sector_turnover_history
              (sector_code, sector_name, trade_date, close, change_1d_pct,
               turnover, market_total_turnover, turnover_share_pct)
            WITH mkt AS (
              SELECT trade_date, SUM(turnover) AS market_total_turnover
              FROM daily_bars
              WHERE trade_date BETWEEN ? AND ?
                AND turnover IS NOT NULL AND turnover > 0
              GROUP BY trade_date
            ),
            idx_bars AS (
              SELECT
                i.index_code AS sector_code,
                i.index_name AS sector_name,
                i.trade_date,
                i.close,
                LAG(i.close) OVER (PARTITION BY i.index_code ORDER BY i.trade_date) AS prev_close,
                i.turnover,
                COALESCE(m.market_total_turnover, 0.0) AS market_total_turnover
              FROM index_daily_bars i
              LEFT JOIN mkt m ON m.trade_date = i.trade_date
              WHERE i.trade_date BETWEEN ? AND ?
                AND i.index_type != 'BROAD'
                AND i.turnover IS NOT NULL
                AND i.turnover > 0
            )
            SELECT
              b.sector_code,
              b.sector_name,
              b.trade_date,
              b.close,
              CASE WHEN b.prev_close IS NOT NULL AND b.prev_close > 0 AND b.close IS NOT NULL
                   THEN ROUND(((b.close / b.prev_close) - 1.0) * 100.0, 4)
                   ELSE NULL END AS change_1d_pct,
              b.turnover,
              b.market_total_turnover,
              CASE WHEN b.market_total_turnover > 0
                   THEN ROUND(b.turnover * 100.0 / b.market_total_turnover, 4)
                   ELSE 0.0 END AS turnover_share_pct
            FROM idx_bars b
            WHERE b.trade_date >= ?
              AND b.market_total_turnover > 0
            """,
            [scan_start, scan_end, lag_start, scan_end, scan_start],
        )

    target_row = m.execute(
        "SELECT MAX(trade_date) FROM sector_turnover_history WHERE trade_date <= ?",
        [day],
    ).fetchone()
    target_day = str(target_row[0]) if target_row and target_row[0] else None
    if not target_day:
        fallback_row = m.execute(
            "SELECT MAX(trade_date) FROM sector_turnover_history"
        ).fetchone()
        target_day = str(fallback_row[0]) if fallback_row and fallback_row[0] else None
    if not target_day:
        return 0

    # 2. Vectorized crowding percentile & 5d/20d volume ratio across all sectors on target_day
    metric_rows = rows(
        m,
        """
        WITH ranked AS (
          SELECT
            s.sector_code,
            s.sector_name,
            s.trade_date,
            s.close,
            s.change_1d_pct,
            s.turnover,
            s.market_total_turnover,
            s.turnover_share_pct,
            ROW_NUMBER() OVER (PARTITION BY s.sector_code ORDER BY s.trade_date DESC) AS rn
          FROM sector_turnover_history s
          WHERE s.trade_date <= ?
        ),
        cur AS (
          SELECT
            r.sector_code,
            r.sector_name,
            r.trade_date,
            r.close,
            r.change_1d_pct,
            r.turnover,
            r.market_total_turnover,
            r.turnover_share_pct,
            i.high AS cur_high
          FROM ranked r
          LEFT JOIN index_daily_bars i
            ON i.index_code = r.sector_code AND i.trade_date = r.trade_date
          WHERE r.trade_date = ?
        ),
        agg AS (
          SELECT
            c.sector_code,
            COUNT(*) AS history_days,
            SUM(CASE WHEN r.rn <= 120 THEN 1 ELSE 0 END) AS cnt_120,
            SUM(CASE WHEN r.rn <= 120 AND r.turnover_share_pct <= c.turnover_share_pct THEN 1 ELSE 0 END) AS le_120,
            SUM(CASE WHEN r.rn <= 250 THEN 1 ELSE 0 END) AS cnt_250,
            SUM(CASE WHEN r.rn <= 250 AND r.turnover_share_pct <= c.turnover_share_pct THEN 1 ELSE 0 END) AS le_250,
            AVG(CASE WHEN r.rn <= 5 THEN r.turnover END) AS avg5_turn,
            AVG(CASE WHEN r.rn <= 20 THEN r.turnover END) AS avg20_turn
          FROM cur c
          JOIN ranked r ON r.sector_code = c.sector_code AND r.rn <= 250
          GROUP BY c.sector_code
        )
        SELECT
          c.sector_code,
          c.sector_name,
          c.trade_date,
          c.close,
          c.change_1d_pct,
          c.turnover,
          c.market_total_turnover,
          c.turnover_share_pct,
          c.cur_high,
          a.history_days,
          a.cnt_120,
          a.le_120,
          a.cnt_250,
          a.le_250,
          a.avg5_turn,
          a.avg20_turn
        FROM cur c
        JOIN agg a ON a.sector_code = c.sector_code
        ORDER BY c.turnover_share_pct DESC, c.sector_code ASC
        """,
        target_day,
        target_day,
    )
    if not metric_rows:
        return 0

    cfg = radar_settings_row(c)
    overheat_pct = float(cfg["crowding_overheat_pct"])
    window_days = int(cfg["crowding_window_days"])

    # Count recent 3-day catalyst events per sector name
    since_day = (date.fromisoformat(target_day) - timedelta(days=3)).isoformat()
    cat_counts: dict[str, int] = {}
    for ev in rows(
        c,
        "SELECT anchored_sectors_json FROM radar_catalyst_events WHERE trade_date >= ?",
        since_day,
    ):
        for s_name in json.loads(ev.get("anchored_sectors_json") or "[]"):
            if s_name:
                cat_counts[s_name] = cat_counts.get(s_name, 0) + 1

    # Also preserve existing catalyst_count on target_day if higher
    for existing in rows(
        c,
        "SELECT sector_name, catalyst_count FROM radar_sector_crowding WHERE trade_date = ?",
        target_day,
    ):
        s_name = existing["sector_name"]
        cat_counts[s_name] = max(
            cat_counts.get(s_name, 0), int(existing.get("catalyst_count") or 0)
        )

    ts = stamp()
    batch_params = []
    for row in metric_rows:
        hist_days = int(row["history_days"] or 0)
        p120 = (
            round(int(row["le_120"]) * 100.0 / int(row["cnt_120"]), 2)
            if hist_days >= MIN_CROWDING_HISTORY_DAYS and int(row["cnt_120"] or 0) > 0
            else None
        )
        p250 = (
            round(int(row["le_250"]) * 100.0 / int(row["cnt_250"]), 2)
            if hist_days >= MIN_CROWDING_HISTORY_DAYS and int(row["cnt_250"] or 0) > 0
            else None
        )
        vol_ratio = None
        if (
            hist_days >= 5
            and row.get("avg5_turn") is not None
            and row.get("avg20_turn")
            and float(row["avg20_turn"]) > 0
        ):
            vol_ratio = round(float(row["avg5_turn"]) / float(row["avg20_turn"]), 2)

        upper_shadow_pct = 0.0
        cur_high = row.get("cur_high")
        cur_close = row.get("close")
        if cur_high and cur_close and float(cur_high) > float(cur_close) > 0:
            upper_shadow_pct = (
                (float(cur_high) - float(cur_close)) / float(cur_high)
            ) * 100.0

        active_p = p250 if window_days == 250 and p250 is not None else p120
        if hist_days < MIN_CROWDING_HISTORY_DAYS or active_p is None:
            stage = "NEW_CONCEPT"
        elif active_p >= overheat_pct or (active_p >= 75.0 and upper_shadow_pct >= 2.0):
            stage = "OVERHEATED"
        elif active_p < 50.0 and vol_ratio is not None and vol_ratio >= 1.15:
            stage = "LURKING"
        else:
            stage = "MAIN_DIVERGENCE"

        chg1d = row.get("change_1d_pct")
        sec_name = row["sector_name"]
        batch_params.append(
            (
                target_day,
                row["sector_code"],
                sec_name,
                money(chg1d) if chg1d is not None else None,
                money(row["turnover"]),
                money(row["market_total_turnover"]),
                money(row["turnover_share_pct"]),
                money(p120) if p120 is not None else None,
                money(p250) if p250 is not None else None,
                money(vol_ratio) if vol_ratio is not None else None,
                hist_days,
                stage,
                cat_counts.get(sec_name, 0),
                ts,
            )
        )

    c.executemany(
        """INSERT OR REPLACE INTO radar_sector_crowding (
            trade_date, sector_code, sector_name, change_1d_pct, turnover,
            market_total_turnover, turnover_share_pct, percentile_120d,
            percentile_250d, volume_ratio_5_20, history_days, crowding_stage,
            catalyst_count, updated_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        batch_params,
    )
    return len(batch_params)


# =============================================================================
# 4. Local Noise Filter (>=85% Token Saving) + Zero-Hallucination Two-Stage Engine
# =============================================================================


def _normalize_title_tokens(title: str) -> set[str]:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", " ", (title or "").lower())
    cleaned = re.sub(r"\b\d+(?:\.\d+)?\b", "", cleaned)
    tokens = set()
    for part in cleaned.split():
        if len(part) >= 2:
            tokens.add(part)
        # Also add 2-char Chinese bigrams for Chinese headline similarity
        if re.search(r"[\u4e00-\u9fff]", part) and len(part) >= 2:
            for idx in range(len(part) - 1):
                tokens.add(part[idx : idx + 2])
    return tokens


def filter_raw_news(
    raw_items: list[dict],
    *,
    held_codes: set[str] | None = None,
    held_names: set[str] | None = None,
    held_sectors: set[str] | None = None,
    held_commodity_keywords: set[str] | None = None,
) -> tuple[list[dict], dict]:
    """Filter >=85% noise locally while NEVER filtering held/watched stocks/industries/commodities."""
    held_codes = held_codes or set()
    held_names = held_names or set()
    held_sectors = held_sectors or set()
    held_commodity_keywords = held_commodity_keywords or set()

    kept: list[dict] = []
    seen_token_sets: list[set[str]] = []

    for item in raw_items:
        title = str(item.get("original_title") or "").strip()
        snippet = str(item.get("original_snippet") or "").strip()
        full_text = f"{title} {snippet}"
        low_text = full_text.lower()

        # Exemption Iron Rule: holdings / watchlist / their sectors / upstream commodities
        is_holding_related = (
            any(code in full_text for code in held_codes)
            or any(name in full_text for name in held_names if len(name) >= 2)
            or any(sec in full_text for sec in held_sectors if len(sec) >= 2)
            or any(kw in low_text for kw in held_commodity_keywords if len(kw) >= 2)
        )

        # Deduplicate near-identical headlines (still exempt if holding-related and title differs)
        tokens = _normalize_title_tokens(title)
        is_dup = False
        if tokens:
            for prev in seen_token_sets:
                union = len(tokens | prev)
                if union and (len(tokens & prev) / union) >= 0.75:
                    is_dup = True
                    break
        if is_dup and not is_holding_related:
            continue

        if not is_holding_related:
            if any(bad in low_text for bad in NOISE_BLACKLIST):
                continue
            if not any(kw in low_text for kw in HIGH_VALUE_KEYWORDS):
                continue

        if tokens:
            seen_token_sets.append(tokens)
        enriched = dict(item)
        enriched["holding_related"] = bool(
            is_holding_related or item.get("holding_related")
        )
        kept.append(enriched)

    raw_count = len(raw_items)
    kept_count = len(kept)
    reduction_pct = (
        money(D(raw_count - kept_count) * D("100") / D(raw_count))
        if raw_count > 0
        else "0.00"
    )
    return kept, dict(
        raw_items_count=raw_count,
        filtered_items_count=kept_count,
        noise_reduction_pct=reduction_pct,
    )


def _strip_stock_codes(text: str) -> str:
    """Zero-hallucination hard sanitizer: remove any 6-digit stock codes emitted by LLM."""
    if not isinstance(text, str):
        return ""
    cleaned = _STOCK_CODE_RE.sub("", text)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def _get_real_local_sectors(m) -> dict[str, str]:
    """Return {sector_name: sector_code} from DuckDB real THS index_daily_bars + sector_constituents."""
    catalog: dict[str, str] = {}
    for r in rows(
        m,
        "select distinct index_code as sector_code, index_name as sector_name from index_daily_bars where index_type != 'BROAD'",
    ):
        if r.get("sector_name") and r.get("sector_code"):
            catalog[r["sector_name"]] = r["sector_code"]
    for r in rows(
        m, "select distinct sector_code, sector_name from sector_constituents"
    ):
        if r.get("sector_name") and r.get("sector_code"):
            catalog[r["sector_name"]] = r["sector_code"]
    return catalog


def ensure_sector_constituents(
    m,
    sector_names: list[str],
    *,
    http_get=None,
    max_sectors: int = 3,
) -> int:
    """On-demand sync of real THS sector constituents into DuckDB sector_constituents (offline safe)."""
    if not sector_names:
        return 0
    if not config.secret("ths_api_key") and http_get is None:
        return 0
    real_sectors = _get_real_local_sectors(m)
    synced = 0
    attempted = 0
    day_str = today()

    for sec_name in dict.fromkeys(sector_names):
        if attempted >= max_sectors:
            break
        existing_cnt = m.execute(
            "select count(*) from sector_constituents where sector_name=?",
            [sec_name],
        ).fetchone()
        if existing_cnt and int(existing_cnt[0]) > 0:
            continue
        sec_code = real_sectors.get(sec_name)
        if not sec_code:
            continue
        attempted += 1
        try:
            members = radar_sources.fetch_ths_index_constituents(
                sec_code,
                http_get=http_get,
                sleep_fn=lambda _: None,
            )
        except Exception as exc:
            _LOG.warning(
                "[radar:constituents] 按需同步板块 %s(%s) 成分股降级: %s",
                sec_name,
                sec_code,
                sanitize(str(exc)),
            )
            continue
        if not members:
            continue
        m.executemany(
            "insert or replace into sector_constituents (sector_code, sector_name, thscode, updated_at) values (?,?,?,?)",
            [(sec_code, sec_name, item["thscode"], day_str) for item in members],
        )
        synced += len(members)
    return synced


def resolve_real_sectors(
    candidate_names: list[str], real_sectors: dict[str, str]
) -> list[str]:
    """Anchor sector names strictly against local real THS sector catalog; discard hallucinated ones."""
    resolved: list[str] = []
    seen: set[str] = set()
    real_names = list(real_sectors.keys())

    for raw_name in candidate_names:
        name = _strip_stock_codes(str(raw_name or "")).strip()
        if not name:
            continue
        matched: list[str] = []
        # 1. Exact match in local real THS catalog
        if name in real_sectors:
            matched.append(name)
        else:
            # 2. Synonym table match (ONLY if target exists in real_sectors!)
            syn_targets = (
                SECTOR_SYNONYMS.get(name.lower()) or SECTOR_SYNONYMS.get(name) or []
            )
            exact_syn = [t for t in syn_targets if t in real_sectors]
            if exact_syn:
                matched.extend(exact_syn)
            else:
                for target in syn_targets:
                    if len(target) < 2:
                        continue
                    for rn in real_names:
                        if target in rn or rn in target:
                            matched.append(rn)
            # 3. Direct substring match for well-known short industry names (>=2 chars)
            if not matched and len(name) >= 2:
                for rn in real_names:
                    if rn in name or name in rn:
                        matched.append(rn)
        if not matched:
            _LOG.warning(
                "[radar:zero_hallucination] 丢弃未命中本地真实板块目录的虚构板块: %s",
                sanitize(name),
            )
            continue
        for m_name in matched:
            if m_name not in seen:
                seen.add(m_name)
                resolved.append(m_name)
    return resolved


def _local_fallback_analyze(text: str, real_sectors: dict[str, str]) -> dict:
    """Deterministic zero-LLM fallback using built-in commodity/industry dictionary & real local sectors."""
    low = text.lower()
    for (
        keywords,
        zh_title,
        essence,
        benefit_chain,
        pressure_chain,
    ) in LOCAL_FALLBACK_RULES:
        if any(kw in low for kw in keywords):
            raw_sectors: list[str] = []
            for item in benefit_chain:
                raw_sectors.extend(item["sectors"])
            anchored = resolve_real_sectors(raw_sectors, real_sectors)
            # Clean chain sectors to real local names if available
            cleaned_benefit = []
            for item in benefit_chain:
                matched = resolve_real_sectors(item["sectors"], real_sectors)
                cleaned_benefit.append(
                    dict(
                        segment=item["segment"],
                        logic=item["logic"],
                        sectors=matched or item["sectors"],
                    )
                )
            return dict(
                zh_title=zh_title,
                tier="S"
                if any(
                    k in low
                    for k in (
                        "capex",
                        "8-k",
                        "强共振",
                        "百亿",
                        "氧化铝",
                        "涨价",
                        "去库",
                    )
                )
                else "A",
                plain_essence=essence,
                benefit_chain=cleaned_benefit,
                pressure_chain=pressure_chain,
                anchored_sectors=anchored,
                llm_used=False,
                llm_degraded=True,
            )

    # Generic keyword match directly against real local sector names & synonyms
    found = []
    for rn in real_sectors:
        if rn in text:
            found.append(rn)
    for syn, targets in SECTOR_SYNONYMS.items():
        if syn in low:
            found.extend(targets)
    anchored = resolve_real_sectors(found, real_sectors)
    if not anchored and real_sectors:
        # Try matching any word in real sector names
        for rn in real_sectors:
            if any(ch in text for ch in (rn[:2],)) and len(rn) >= 2 and rn[:2] in text:
                anchored.append(rn)
                break
    return dict(
        zh_title=_strip_stock_codes(text[:36]).strip() or "产业催化规则引擎推演",
        tier="A" if anchored else "B",
        plain_essence="已通过本地产业映射规则提取关联行业与上下游逻辑（大模型暂未连通，已自动降级为本地规则引擎）。",
        benefit_chain=[
            dict(
                segment="直接受益产业链环节",
                logic="事件催化提升相关行业景气度与订单/盈利预期",
                sectors=anchored,
            )
        ]
        if anchored
        else [],
        pressure_chain=[],
        anchored_sectors=anchored,
        llm_used=False,
        llm_degraded=True,
    )


def analyze_catalyst_stage1(
    c,
    m,
    text: str,
    *,
    force_local_fallback: bool = False,
) -> dict:
    """Stage 1: LLM semantic extraction with hard zero-hallucination code/sector filtering + local fallback."""
    real_sectors = _get_real_local_sectors(m)
    s = settings(c)

    if (
        not force_local_fallback
        and (s.get("llm_base_url") or "").strip()
        and (s.get("llm_model_name") or "").strip()
    ):
        prompt = (
            "你是专业A股产业投研分析师。请阅读以下资讯/公告，严禁输出任何股票代码或个股推荐！"
            "仅输出严格JSON对象，字段包括："
            'zh_title(中文标题), tier("S"|"A"|"B"), plain_essence(一句话大白话本质), '
            "benefit_chain([{segment, logic, sectors:[行业名]}]), "
            "pressure_chain([{segment, logic, sectors:[行业名]}]), "
            "affected_sectors([受影响的A股行业或概念名称])。\n内容：" + text[:2800]
        )
        try:
            raw_resp = config.llm(s, prompt)
            parsed = config.extract_json_object(raw_resp)
            # Zero-hallucination iron rule: strip any 6-digit codes & ignore stock recommendation fields
            for forbidden_key in (
                "stocks",
                "codes",
                "tickers",
                "stock_codes",
                "recommendations",
                "candidates",
            ):
                if forbidden_key in parsed:
                    _LOG.warning(
                        "[radar:zero_hallucination] 剥离大模型违规输出的个股推荐字段: %s",
                        forbidden_key,
                    )
                    parsed.pop(forbidden_key, None)

            zh_title = _strip_stock_codes(
                str(parsed.get("zh_title") or parsed.get("title") or "")
            )
            plain_essence = _strip_stock_codes(
                str(parsed.get("plain_essence") or parsed.get("essence") or "")
            )
            tier = str(parsed.get("tier") or "A").upper()
            if tier not in ("S", "A", "B"):
                tier = "A"

            raw_benefit = parsed.get("benefit_chain") or []
            raw_pressure = parsed.get("pressure_chain") or []
            raw_sectors = list(
                parsed.get("affected_sectors") or parsed.get("anchored_sectors") or []
            )

            clean_benefit = []
            for item in raw_benefit if isinstance(raw_benefit, list) else []:
                if not isinstance(item, dict):
                    continue
                secs = [
                    str(x) for x in (item.get("sectors") or []) if isinstance(x, str)
                ]
                raw_sectors.extend(secs)
                valid_secs = resolve_real_sectors(secs, real_sectors)
                clean_benefit.append(
                    dict(
                        segment=_strip_stock_codes(
                            str(item.get("segment") or "受益环节")
                        ),
                        logic=_strip_stock_codes(str(item.get("logic") or "")),
                        sectors=valid_secs,
                    )
                )

            clean_pressure = []
            for item in raw_pressure if isinstance(raw_pressure, list) else []:
                if not isinstance(item, dict):
                    continue
                secs = [
                    _strip_stock_codes(str(x))
                    for x in (item.get("sectors") or [])
                    if isinstance(x, str)
                ]
                clean_pressure.append(
                    dict(
                        segment=_strip_stock_codes(
                            str(item.get("segment") or "承压环节")
                        ),
                        logic=_strip_stock_codes(str(item.get("logic") or "")),
                        sectors=[x for x in secs if x],
                    )
                )

            anchored = resolve_real_sectors(raw_sectors, real_sectors)
            return dict(
                zh_title=zh_title or _strip_stock_codes(text[:40]),
                tier=tier,
                plain_essence=plain_essence or "已完成产业链双向拆解与真实板块锚定。",
                benefit_chain=clean_benefit,
                pressure_chain=clean_pressure,
                anchored_sectors=anchored,
                llm_used=True,
                llm_degraded=False,
            )
        except Exception as exc:
            _LOG.warning(
                "[radar:stage1] 大模型调用或解析失败，自动降级本地规则引擎: %s",
                sanitize(str(exc)),
            )

    return _local_fallback_analyze(text, real_sectors)


# =============================================================================
# 5. Stage 2: 100% Local Real 6-Dim Core Stock Scoring + Folding + Benchmarks (AC-21)
# =============================================================================


def _compute_stock_metrics(m, thscode: str, board: str, day: str) -> dict:
    """Compute pre-adjusted R10, R20, L5, MA20 dev, 20d avg turnover from local DuckDB daily_bars."""
    b = funnel.bars(m, thscode, day, n=30, adjust=True)
    if not b:
        return dict(
            bars_count=0,
            latest_close=None,
            change_1d_pct=None,
            r10=None,
            r20=None,
            l5=0,
            ma20_dev_pct=None,
            avg_turnover_20d=None,
            liquidity_20d=D("0"),
        )
    latest = b[-1]
    close = float(latest["close"])
    prev = float(b[-2]["close"]) if len(b) >= 2 else None
    chg1d = ((close / prev) - 1.0) * 100.0 if prev and prev > 0 else None

    r10 = None
    if len(b) >= 11 and float(b[-11]["close"]) > 0:
        r10 = ((close / float(b[-11]["close"])) - 1.0) * 100.0
    elif len(b) >= 2 and float(b[0]["close"]) > 0:
        r10 = ((close / float(b[0]["close"])) - 1.0) * 100.0

    r20 = None
    if len(b) >= 21 and float(b[-21]["close"]) > 0:
        r20 = ((close / float(b[-21]["close"])) - 1.0) * 100.0

    limit_rate = {"MAIN": 1.095, "CHINEXT": 1.195, "STAR": 1.195, "BSE": 1.295}.get(
        board, 1.095
    )
    l5 = 0
    for idx in range(max(1, len(b) - 5), len(b)):
        p_close = float(b[idx - 1]["close"])
        c_close = float(b[idx]["close"])
        if p_close > 0 and c_close >= p_close * limit_rate:
            l5 += 1

    ma20 = latest.get("ma20")
    ma20_dev = (
        ((close / float(ma20)) - 1.0) * 100.0 if ma20 and float(ma20) > 0 else 0.0
    )

    recent20 = b[-20:]
    liq_sum = sum(D(str(x["turnover"])) for x in recent20)
    avg_turn = float(liq_sum / len(recent20)) if recent20 else 0.0

    return dict(
        bars_count=len(b),
        latest_close=money(close),
        change_1d_pct=money(chg1d) if chg1d is not None else None,
        r10=r10,
        r20=r20,
        l5=l5,
        ma20_dev_pct=ma20_dev,
        avg_turnover_20d=avg_turn,
        liquidity_20d=liq_sum,
    )


def score_sector_candidates(
    c,
    m,
    anchored_sectors: list[str],
    *,
    trade_date: str | None = None,
    only_allowed_boards: bool = False,
    fold_risk_stocks: bool = True,
) -> tuple[list[dict], list[dict], list[dict]]:
    """Stage 2: 100% local real sector_constituents 6-dim scoring, folding & benchmark leaders.

    Returns (benchmark_leaders, core_candidates, risk_folded_candidates).
    """
    if not anchored_sectors:
        return [], [], []
    day = trade_date or today()
    sys_cfg = settings(c)
    rad_cfg = radar_settings_row(c)
    allowed = set(boards(sys_cfg))
    watch_codes = {r["code"] for r in rows(c, "select code from watchlist_items")}

    high10 = float(rad_cfg["high_pos_10d_pct"])
    high20 = float(rad_cfg["high_pos_20d_pct"])
    unlock_thresh = float(D(str(rad_cfg["unlock_ratio_threshold_pct"])))
    blindbox_days = int(rad_cfg["earnings_blindbox_days"])
    min_listing_days = int(sys_cfg["min_listing_days"])
    min_avg_turnover_20d = float(D(str(sys_cfg["min_avg_turnover_20d"])))

    constituents = rows(
        m,
        """select sc.sector_code, sc.sector_name, d.code, d.thscode, d.name, d.board,
                  d.list_date, d.is_st, d.is_delisting,
                  f.latest_net_profit, f.has_loss_warning, f.has_regulatory_risk
           from sector_constituents sc
           join dim_stocks d on d.thscode = sc.thscode
           left join stock_fundamental_risks f on f.thscode = d.thscode
           where sc.sector_name in (select unnest(?::varchar[]))""",
        anchored_sectors,
    )
    if not constituents:
        if ensure_sector_constituents(m, anchored_sectors) > 0:
            constituents = rows(
                m,
                """select sc.sector_code, sc.sector_name, d.code, d.thscode, d.name, d.board,
                          d.list_date, d.is_st, d.is_delisting,
                          f.latest_net_profit, f.has_loss_warning, f.has_regulatory_risk
                   from sector_constituents sc
                   join dim_stocks d on d.thscode = sc.thscode
                   left join stock_fundamental_risks f on f.thscode = d.thscode
                   where sc.sector_name in (select unnest(?::varchar[]))""",
                anchored_sectors,
            )
    if not constituents:
        return [], [], []

    # Deduplicate by stock code while keeping first matched sector
    by_code: dict[str, dict] = {}
    for row in constituents:
        if row["code"] not in by_code:
            by_code[row["code"]] = row
    stock_rows = list(by_code.values())

    # Compute raw technical metrics for all constituents
    metrics_map = {
        r["code"]: _compute_stock_metrics(m, r["thscode"], r["board"], day)
        for r in stock_rows
    }

    # Sector 20d return for RS denominator
    r20_vals = [
        metrics_map[r["code"]]["r20"]
        for r in stock_rows
        if metrics_map[r["code"]]["r20"] is not None
    ]
    sector_r20 = sum(r20_vals) / len(r20_vals) if r20_vals else 0.0

    rs_map: dict[str, float | None] = {}
    for r in stock_rows:
        r20 = metrics_map[r["code"]]["r20"]
        if r20 is not None and (1.0 + sector_r20 / 100.0) > 0:
            rs_map[r["code"]] = (1.0 + r20 / 100.0) / (1.0 + sector_r20 / 100.0)
        else:
            rs_map[r["code"]] = None

    valid_rs = sorted(v for v in rs_map.values() if v is not None)
    valid_liq = sorted(
        metrics_map[r["code"]]["avg_turnover_20d"]
        for r in stock_rows
        if metrics_map[r["code"]]["avg_turnover_20d"] is not None
    )

    def _rank_score(
        val: float | None, sorted_vals: list[float], max_pts: float, fallback: float
    ) -> float:
        if val is None or not sorted_vals:
            return fallback
        if len(sorted_vals) == 1:
            return max_pts * 0.7
        le = sum(1 for x in sorted_vals if x <= val)
        return round((le / len(sorted_vals)) * max_pts, 2)

    all_cards: list[dict] = []
    for r in stock_rows:
        code = r["code"]
        met = metrics_map[code]
        cal, cal_ok = radar_sources.get_cached_calendar(c, code)
        badges: list[dict] = []
        fold_reasons: list[str] = []

        # V1.0 basic L1 safety checks (excluding board permission)
        if (
            r["is_st"]
            or r["is_delisting"]
            or "ST" in r["name"].upper()
            or "退" in r["name"]
        ):
            fold_reasons.append("未过V1.0排雷：ST或退市风险标的")
        if r.get("list_date"):
            ld = (
                r["list_date"]
                if isinstance(r["list_date"], date)
                else date.fromisoformat(str(r["list_date"]))
            )
            if (date.fromisoformat(day) - ld).days < min_listing_days:
                fold_reasons.append(f"未过V1.0排雷：上市不足{min_listing_days}天")
        if (
            met["bars_count"] >= 20
            and met["avg_turnover_20d"] is not None
            and met["avg_turnover_20d"] < min_avg_turnover_20d
        ):
            fold_reasons.append("未过V1.0排雷：近20日日均成交额不足流动性下限")
        if r.get("has_loss_warning") is True or (
            r.get("latest_net_profit") is not None and float(r["latest_net_profit"]) < 0
        ):
            fold_reasons.append("未过V1.0排雷：存在亏损或预亏风险")
        if r.get("has_regulatory_risk") is True:
            fold_reasons.append("未过V1.0排雷：近90日存在立案调查或违规减持")

        if fold_reasons:
            badges.append(
                dict(
                    key="L1_FAILED",
                    label="未过V1.0排雷",
                    tone="DANGER",
                    detail="；".join(fold_reasons),
                )
            )

        # Dim 6a: RS (35 pts, 17.5 fallback if <20d / suspended)
        rs_val = rs_map[code]
        if rs_val is None:
            rs_score = 17.5
            badges.append(
                dict(
                    key="DATA_LIMITED",
                    label="停牌/数据不足",
                    tone="NEUTRAL",
                    detail="上市或行情不足20日，RS按中位分兜底",
                )
            )
        else:
            rs_score = _rank_score(rs_val, valid_rs, 35.0, 17.5)

        # Dim 6b: Liquidity Capacity (25 pts)
        liq_score = _rank_score(met["avg_turnover_20d"], valid_liq, 25.0, 12.5)

        # Dim 1: Position Safety (20 pts)
        r10 = met["r10"]
        r20 = met["r20"]
        l5 = met["l5"]
        ma20_dev = met["ma20_dev_pct"] if met["ma20_dev_pct"] is not None else 0.0

        if r10 is None:
            pos_stage = "UNKNOWN"
            pos_score = 10.0
        elif r10 > high10 or (r20 is not None and r20 > high20) or l5 >= 2:
            pos_stage = "HIGH_SPECULATION"
            pos_score = 0.0
            reason = f"高位爆炒·防利好兑现（近10日涨幅 {r10:+.1f}%）"
            fold_reasons.append(reason)
            badges.append(
                dict(
                    key="HIGH_SPECULATION",
                    label="高位爆炒·防利好兑现",
                    tone="DANGER",
                    detail=reason,
                )
            )
        elif r10 <= 8.0 and ma20_dev <= 6.0:
            pos_stage = "LOW_LURK"
            pos_score = 20.0
            badges.append(
                dict(
                    key="LOW_LURK",
                    label="低位潜伏",
                    tone="POSITIVE",
                    detail=f"近10日涨幅 {r10:+.1f}%，位置安全垫充足",
                )
            )
        else:
            pos_stage = "MILD_START"
            pos_score = 12.0
            badges.append(
                dict(
                    key="MILD_START",
                    label="温和启动",
                    tone="INFO",
                    detail=f"近10日涨幅 {r10:+.1f}%",
                )
            )

        # Dim 2, 3, 4, 5 from radar_stock_calendars
        resonance_score = 0.0
        risk_penalty = 0.0

        # Dim 5: Institution Net Buy 5d (+8)
        org_net = (
            float(cal["org_net_buy_5d"])
            if cal.get("org_net_buy_5d") not in (None, "")
            else None
        )
        if org_net is not None and org_net > 0:
            resonance_score += 8.0
            badges.append(
                dict(
                    key="ORG_NET_BUY",
                    label="机构净买",
                    tone="POSITIVE",
                    detail=f"近5日龙虎榜机构专用席位净买入 {money(org_net)} 元",
                )
            )

        # Dim 2: Single-quarter earnings acceleration / turnaround (+7)
        np_t = (
            float(cal["latest_q_net_profit"])
            if cal.get("latest_q_net_profit") not in (None, "")
            else None
        )
        g_t = (
            float(cal["latest_q_yoy_pct"])
            if cal.get("latest_q_yoy_pct") not in (None, "")
            else None
        )
        g_prev = (
            float(cal["prev_q_yoy_pct"])
            if cal.get("prev_q_yoy_pct") not in (None, "")
            else None
        )
        if (
            np_t is not None
            and np_t > 0
            and g_t is not None
            and g_t >= 20.0
            and g_prev is not None
            and (g_t - g_prev) >= 10.0
        ):
            resonance_score += 7.0
            badges.append(
                dict(
                    key="QUARTERLY_ACCEL",
                    label="单季业绩加速",
                    tone="POSITIVE",
                    detail=f"最新单季净利同比 +{g_t:.1f}%，较上季 +{g_prev:.1f}% 加速 +{g_t - g_prev:.1f}pct",
                )
            )
        elif np_t is not None and np_t > 0 and g_prev is not None and g_prev < 0:
            resonance_score += 7.0
            badges.append(
                dict(
                    key="TURNAROUND",
                    label="困境反转·首次单季扭亏",
                    tone="POSITIVE",
                    detail="单季净利润实现扭亏为盈",
                )
            )
        elif g_t is not None and g_t <= -30.0:
            badges.append(
                dict(
                    key="EARNINGS_WARN",
                    label="业绩失速/预亏",
                    tone="DANGER",
                    detail=f"最新单季净利同比 {g_t:.1f}%",
                )
            )

        # Dim 3: Insider buyback (+5) vs 30d unlock / reduction (-25 & fold)
        if cal.get("has_buyback_60d"):
            resonance_score += 5.0
            badges.append(
                dict(
                    key="INSIDER_BUY",
                    label="真金白银护盘",
                    tone="POSITIVE",
                    detail="近60日存在现金回购注销或核心高管增持",
                )
            )

        unlock_hit = False
        if (
            cal_ok
            and cal.get("unlock_date")
            and cal.get("unlock_ratio_pct") not in (None, "")
        ):
            try:
                u_days = (
                    date.fromisoformat(str(cal["unlock_date"])[:10])
                    - date.fromisoformat(day)
                ).days
                u_ratio = float(cal["unlock_ratio_pct"])
                if 0 <= u_days <= 30 and u_ratio >= unlock_thresh:
                    unlock_hit = True
                    reason = f"隐形核弹·{u_days}天后解禁占流通股 {u_ratio:.1f}%"
                    fold_reasons.append(reason)
                    badges.append(
                        dict(
                            key="UNLOCK_WARN",
                            label="隐形核弹·解禁预警",
                            tone="DANGER",
                            detail=reason,
                        )
                    )
            except ValueError:
                pass

        reduction_hit = False
        if cal.get("has_reduction_30d"):
            red_ratio = (
                float(cal["reduction_ratio_pct"])
                if cal.get("reduction_ratio_pct") not in (None, "")
                else 1.0
            )
            if red_ratio >= 1.0:
                reduction_hit = True
                reason = f"大股东减持预警（拟减持 {red_ratio:.1f}%）"
                fold_reasons.append(reason)
                badges.append(
                    dict(
                        key="REDUCTION_WARN",
                        label="大股东减持预警",
                        tone="DANGER",
                        detail=reason,
                    )
                )

        # Dim 4: Earnings blindbox countdown (-25 penalty, warning badge)
        blindbox_hit = False
        if (
            cal_ok
            and cal.get("earnings_trading_days_left") is not None
            and not cal.get("has_positive_preannounce_30d")
        ):
            d_left = int(cal["earnings_trading_days_left"])
            if 0 <= d_left <= blindbox_days:
                blindbox_hit = True
                badges.append(
                    dict(
                        key="EARNINGS_BLINDBOX",
                        label=f"临近财报盲盒期（{d_left}日后披露）",
                        tone="WARNING",
                        detail=f"距预计定期财报披露仅剩 {d_left} 个交易日且无预增公告，请注意业绩波动风险",
                    )
                )

        if unlock_hit or reduction_hit or blindbox_hit:
            risk_penalty = 25.0

        total_score = round(
            max(
                0.0,
                min(
                    100.0,
                    rs_score + liq_score + pos_score + resonance_score - risk_penalty,
                ),
            ),
            2,
        )
        board_allowed = r["board"] in allowed
        is_folded = bool(fold_reasons)

        card = dict(
            rank=0,
            code=code,
            thscode=r["thscode"],
            name=r["name"],
            board=r["board"],
            boardAllowed=board_allowed,
            isBenchmarkLeader=False,
            benchmarkNote=None,
            sectorName=r["sector_name"],
            latestClose=met["latest_close"],
            change1dPct=met["change_1d_pct"],
            return10dPct=money(r10) if r10 is not None else None,
            rsRatio=money(rs_val) if rs_val is not None else None,
            avgTurnover20d=money(met["avg_turnover_20d"])
            if met["avg_turnover_20d"] is not None
            else None,
            score=total_score,
            positionStage=pos_stage,
            badges=badges,
            riskFolded=is_folded,
            foldReasons=fold_reasons,
            inWatchlist=code in watch_codes,
        )
        all_cards.append(card)

    risk_folded = sorted(
        [x for x in all_cards if x["riskFolded"]],
        key=lambda x: (-x["score"], x["code"]),
    )
    healthy = sorted(
        [x for x in all_cards if not x["riskFolded"]],
        key=lambda x: (-x["score"], x["code"]),
    )

    benchmarks: list[dict] = []
    if not only_allowed_boards:
        unallowed_leaders = [x for x in healthy if not x["boardAllowed"]][:2]
        for idx, item in enumerate(unallowed_leaders, 1):
            b_item = dict(item)
            b_item["rank"] = idx
            b_item["isBenchmarkLeader"] = True
            b_item["benchmarkNote"] = "行业风向标 · 未开权限"
            benchmarks.append(b_item)

    core = [x for x in healthy if x["boardAllowed"]]
    if not fold_risk_stocks:
        # Caller requested not to hide risk stocks in separate section; still retain folded list accurately
        core = sorted(
            core + [x for x in risk_folded if x["boardAllowed"]],
            key=lambda x: (x["riskFolded"], -x["score"], x["code"]),
        )
    for idx, item in enumerate(core, 1):
        item["rank"] = idx
    for idx, item in enumerate(risk_folded, 1):
        item["rank"] = idx

    return benchmarks, core, risk_folded


# =============================================================================
# 6. Quick-Add Watchlist & Async Single-Stock Kronos Task (AC-21)
# =============================================================================


def _run_single_kronos_task(task_id: str, code: str):
    """Run single-stock M4 MPS Kronos in isolated subprocess (zero torch in main process)."""
    with db(True) as c:
        update(c, "radar_kronos_tasks", dict(status="RUNNING"), "task_id=?", task_id)
    try:
        info = stock(code)
        with db() as c:
            s = settings(c)
            watch_row = one(c, "select * from watchlist_items where code=?", code)
        day = funnel.resolve_trade_date()
        with market() as m:
            b = funnel.bars(m, info["thscode"], day, 120, True)
            if not b:
                # Fallback to latest available bars up to today
                b = funnel.bars(m, info["thscode"], today(), 120, True)
                if b:
                    day = b[-1]["date"]
            dates = future_trading_days(m, day, int(s["kronos_pred_days"]))
        if not b:
            raise ValueError("本地暂无该标的日线行情数据，请先同步行情")

        start = time.monotonic()
        preds = predict.run(
            [dict(code=code, bars=b, dates=dates)],
            s["kronos_model_tier"],
        )
        elapsed_ms = int((time.monotonic() - start) * 1000)
        pred = preds.get(code) or {}
        if pred.get("status") != "OK":
            raise ValueError("Kronos 预测引擎暂未返回有效结果，请稍后重试")

        close = D(str(b[-1]["close"]))
        low = (
            D(watch_row["custom_buy_low"])
            if watch_row.get("custom_buy_low")
            else D(money(close * D(".98")))
        )
        high = (
            D(watch_row["custom_buy_high"])
            if watch_row.get("custom_buy_high")
            else close
        )
        if not watch_row.get("custom_buy_high"):
            high = max(high, low)
        if not watch_row.get("custom_buy_low"):
            low = min(low, high)
        mid = D(money((low + high) / 2))
        stop = (
            D(watch_row["custom_stop_loss"])
            if watch_row.get("custom_stop_loss")
            else D(money(mid * (1 - D(s["default_stop_loss_pct"]) / 100)))
        )
        target = D(str(pred["target"]))
        rr_val = funnel.rr(mid, stop, target)

        # Persist into V1.0 kronos_predictions cache seamlessly
        with db(True) as c:
            c.execute(
                """insert or replace into kronos_predictions (
                    code, thscode, as_of_date, model_tier, pred_days, sample_paths,
                    device_used, points_json, median_target_price, risk_floor_price, inference_ms
                ) values (?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    code,
                    info["thscode"],
                    day,
                    s["kronos_model_tier"],
                    int(s["kronos_pred_days"]),
                    int(s["kronos_sample_paths"]),
                    pred.get("device", "cpu"),
                    dumps(pred.get("points") or []),
                    money(target),
                    money(pred.get("floor", stop)),
                    int(pred.get("ms") or elapsed_ms),
                ),
            )
            result = dict(
                code=code,
                name=info["name"],
                asOfDate=day,
                latestClose=money(close),
                buyLow=money(low),
                buyHigh=money(high),
                stopLossPrice=money(stop),
                targetPrice=money(target),
                rrRatio=rr_val,
                kronosStatus="OK",
                deviceUsed=pred.get("device", "cpu"),
                inferenceMs=int(pred.get("ms") or elapsed_ms),
                points=pred.get("points") or [],
            )
            update(
                c,
                "radar_kronos_tasks",
                dict(
                    status="SUCCESS",
                    result_json=dumps(result),
                    error_message=None,
                    finished_at=stamp(),
                ),
                "task_id=?",
                task_id,
            )
    except Exception as exc:
        with db(True) as c:
            update(
                c,
                "radar_kronos_tasks",
                dict(
                    status="FAILED",
                    error_message=sanitize(str(exc)),
                    finished_at=stamp(),
                ),
                "task_id=?",
                task_id,
            )


def quick_add_watchlist(c, payload: dict) -> dict:
    """Dual-button radar -> V1.0 watchlist quick add with optional async single-stock Kronos."""
    code = payload["code"]
    run_kronos = bool(payload.get("run_kronos_now", False))
    confirm_unallowed = bool(payload.get("confirm_unallowed_board", False))

    info = stock(code)
    allowed = set(boards(settings(c)))
    board_allowed = info["board"] in allowed

    if not board_allowed and not confirm_unallowed:
        b_label = BOARD_LABELS.get(info["board"], info["board"])
        return dict(
            code=code,
            name=info["name"],
            board=info["board"],
            boardAllowed=False,
            added=False,
            alreadyExists=False,
            requiresBoardConfirm=True,
            hint=f"「{info['name']}」属于当前未开启的「{b_label}」，是否仍加入自选仅作观察？",
            taskId=None,
            taskStatus=None,
            immediateResult=None,
        )

    existing = one(c, "select * from watchlist_items where code=?", code)
    if existing:
        added = False
        already_exists = True
        hint = f"「{info['name']}」已在你的 V1.0 自选观察股中"
    else:
        insert(
            c,
            "watchlist_items",
            dict(
                code=info["code"],
                thscode=info["thscode"],
                name=info["name"],
                board=info["board"],
                intraday_watch_enabled=1,
                notes="来自V2.0产业风口雷达",
            ),
        )
        added = True
        already_exists = False
        hint = f"已将「{info['name']}」加入 V1.0 自选观察股，将于盘后自动运行 Kronos 预测并纳入低吸盯盘"

    task_id = None
    task_status = None
    if run_kronos:
        task_id = uuid.uuid4().hex
        task_status = "PENDING"
        insert(
            c,
            "radar_kronos_tasks",
            dict(
                task_id=task_id,
                code=code,
                status=task_status,
                created_at=stamp(),
            ),
        )
        hint = f"已加入自选并启动「{info['name']}」单票 Kronos M4 MPS 实时测算"

    return dict(
        code=code,
        name=info["name"],
        board=info["board"],
        boardAllowed=board_allowed,
        added=added,
        alreadyExists=already_exists,
        requiresBoardConfirm=False,
        hint=hint,
        taskId=task_id,
        taskStatus=task_status,
        immediateResult=None,
    )


def start_kronos_task_thread(task_id: str, code: str):
    threading.Thread(
        target=_run_single_kronos_task,
        args=(task_id, code),
        daemon=True,
    ).start()


def get_kronos_task(c, task_id: str) -> dict:
    row = require(one(c, "select * from radar_kronos_tasks where task_id=?", task_id))
    return dict(
        taskId=row["task_id"],
        code=row["code"],
        status=row["status"],
        result=json.loads(row["result_json"]) if row.get("result_json") else None,
        errorMessage=row.get("error_message"),
        createdAt=row["created_at"],
        finishedAt=row.get("finished_at"),
    )


# =============================================================================
# 7. Interactive Research Sandbox & 1/3/5/10d Return Backfill (AC-22)
# =============================================================================


def analyze_sandbox(c, payload: dict) -> dict:
    """Interactive sandbox two-stage analysis with 15s concurrency/anti-spam lock."""
    global _SANDBOX_INFLIGHT, _SANDBOX_LAST_TS
    text = str(payload.get("input_text") or "").strip()
    if len(text) < 10:
        raise Error("inputText", "请输入至少 10 字的新闻内容或推演想法")
    if len(text) > 3000:
        raise Error("inputText", "单次输入最多支持 3000 字，请精简后重试")

    now_ts = _sandbox_clock()
    with _SANDBOX_LOCK:
        if _SANDBOX_INFLIGHT or (
            _SANDBOX_LAST_TS is not None
            and (now_ts - _SANDBOX_LAST_TS) < SANDBOX_COOLDOWN_SEC
        ):
            raise Error(
                "inputText",
                "推演进行中或提交过于频繁（15 秒内仅允许执行 1 次沙盘推演）",
                "TASK_CONFLICT",
                409,
            )
        _SANDBOX_INFLIGHT = True
        _SANDBOX_LAST_TS = now_ts

    try:
        only_allowed = bool(payload.get("only_allowed_boards", True))
        fold_risk = bool(payload.get("fold_risk_stocks", True))
        force_fallback = bool(payload.get("force_local_fallback", False))
        day = today()

        with market() as m:
            stage1 = analyze_catalyst_stage1(
                c, m, text, force_local_fallback=force_fallback
            )
            anchored = stage1["anchored_sectors"]
            benchmarks, core, folded = score_sector_candidates(
                c,
                m,
                anchored,
                trade_date=day,
                only_allowed_boards=only_allowed,
                fold_risk_stocks=fold_risk,
            )

        # Look up latest crowding stage for primary anchored sector
        crowding_stage = "NEW_CONCEPT"
        if anchored:
            crowd = one(
                c,
                "select crowding_stage from radar_sector_crowding where sector_name=? order by trade_date desc limit 1",
                anchored[0],
            )
            if crowd:
                crowding_stage = crowd["crowding_stage"]

        top3_source = core[:3] if core else benchmarks[:3]
        top3_codes = [f"{x['code']} {x['name']}" for x in top3_source]
        top3_raw_codes = [x["code"] for x in top3_source]

        run_id = insert(
            c,
            "radar_sandbox_runs",
            dict(
                created_trade_date=day,
                input_text=text,
                only_allowed_boards=1 if only_allowed else 0,
                fold_risk_stocks=1 if fold_risk else 0,
                llm_used=1 if stage1["llm_used"] else 0,
                llm_degraded=1 if stage1["llm_degraded"] else 0,
                zh_title=stage1["zh_title"],
                plain_essence=stage1["plain_essence"],
                benefit_chain_json=dumps(stage1["benefit_chain"]),
                pressure_chain_json=dumps(stage1["pressure_chain"]),
                anchored_sectors_json=dumps(anchored),
                crowding_stage=crowding_stage,
                candidates_json=dumps(core),
                benchmark_leaders_json=dumps(benchmarks),
                risk_folded_json=dumps(folded),
                risk_folded_count=len(folded),
                top3_codes_json=dumps(top3_codes if top3_codes else top3_raw_codes),
                created_at=stamp(),
            ),
        )
        saved = one(c, "select * from radar_sandbox_runs where id=?", run_id)
        watch_codes = {r["code"] for r in rows(c, "select code from watchlist_items")}
        return sandbox_dto(saved, watchlist_codes=watch_codes)
    finally:
        with _SANDBOX_LOCK:
            _SANDBOX_INFLIGHT = False


def backfill_sandbox_returns(as_of_date: str | None = None) -> int:
    """Backfill real 1/3/5/10 trading-day sector & Top3 returns; leave immature horizons NULL."""
    day = as_of_date or today()
    updated_count = 0
    with db(True) as c, market() as m:
        pending = rows(
            c,
            """select * from radar_sandbox_runs
            where ret_1d_sector is null or ret_3d_sector is null
               or ret_5d_sector is null or ret_10d_sector is null
               or ret_1d_top3 is null or ret_3d_top3 is null
               or ret_5d_top3 is null or ret_10d_top3 is null""",
        )
        for run in pending:
            base_day = run["created_trade_date"]
            subsequent = [
                str(r[0])
                for r in m.execute(
                    "select trade_date from trading_calendar where is_open and trade_date>? and trade_date<=? order by trade_date asc",
                    [base_day, day],
                ).fetchall()
            ]
            if not subsequent:
                continue

            sectors = json.loads(run.get("anchored_sectors_json") or "[]")
            primary_sector = sectors[0] if sectors else None
            top3_raw = json.loads(run.get("top3_codes_json") or "[]")
            top3_codes = [
                str(item).split()[0] for item in top3_raw if str(item).strip()
            ]
            if not top3_codes:
                cands = json.loads(run.get("candidates_json") or "[]")
                top3_codes = [x["code"] for x in cands[:3] if x.get("code")]

            thscodes = []
            if top3_codes:
                thscodes = [
                    r["thscode"]
                    for r in rows(
                        m,
                        "select thscode from dim_stocks where code in (select unnest(?::varchar[]))",
                        top3_codes,
                    )
                ]

            def _stock_return(
                th: str, target_day: str, ref_day: str = base_day
            ) -> float | None:
                b0 = m.execute(
                    "select close from daily_bars where thscode=? and trade_date<=? order by trade_date desc limit 1",
                    [th, ref_day],
                ).fetchone()
                b1 = m.execute(
                    "select close from daily_bars where thscode=? and trade_date=? limit 1",
                    [th, target_day],
                ).fetchone()
                if b0 and b1 and b0[0] and b0[0] > 0:
                    return ((float(b1[0]) / float(b0[0])) - 1.0) * 100.0
                return None

            def _sector_return(
                sec_name: str | None, target_day: str, ref_day: str = base_day
            ) -> float | None:
                if not sec_name:
                    return None
                # Prefer index_daily_bars, then sector_turnover_history, then equal-weighted constituents
                for tbl, col in (
                    ("index_daily_bars", "index_name"),
                    ("sector_turnover_history", "sector_name"),
                ):
                    b0 = m.execute(
                        f"select close from {tbl} where {col}=? and close is not null and trade_date<=? order by trade_date desc limit 1",
                        [sec_name, ref_day],
                    ).fetchone()
                    b1 = m.execute(
                        f"select close from {tbl} where {col}=? and close is not null and trade_date=? limit 1",
                        [sec_name, target_day],
                    ).fetchone()
                    if b0 and b1 and b0[0] and b0[0] > 0:
                        return ((float(b1[0]) / float(b0[0])) - 1.0) * 100.0
                sec_ths = [
                    r[0]
                    for r in m.execute(
                        "select thscode from sector_constituents where sector_name=?",
                        [sec_name],
                    ).fetchall()
                ]
                rets = [
                    v
                    for v in (_stock_return(t, target_day, ref_day) for t in sec_ths)
                    if v is not None
                ]
                return sum(rets) / len(rets) if rets else None

            patch = {}
            for horizon in (1, 3, 5, 10):
                if len(subsequent) < horizon:
                    continue
                target_day = subsequent[horizon - 1]
                sec_col = f"ret_{horizon}d_sector"
                top_col = f"ret_{horizon}d_top3"
                if run.get(sec_col) is None:
                    s_ret = _sector_return(primary_sector, target_day)
                    if s_ret is not None:
                        patch[sec_col] = money(s_ret)
                if run.get(top_col) is None and thscodes:
                    rets = [
                        v
                        for v in (_stock_return(t, target_day) for t in thscodes)
                        if v is not None
                    ]
                    if rets:
                        patch[top_col] = money(sum(rets) / len(rets))
            if patch:
                update(c, "radar_sandbox_runs", patch, "id=?", run["id"])
                updated_count += 1
    return updated_count


# =============================================================================
# 8. Stock Reverse Checkup & V1.0 Non-Invasive Enrichment (AC-19)
# =============================================================================


_STOCK_KEYWORD_SECTORS: tuple[tuple[tuple[str, ...], list[str]], ...] = (
    (("铝", "氧化铝", "电解铝", "铝业"), ["工业金属", "有色金属"]),
    (("铜", "铜业", "铜矿"), ["工业金属", "有色金属"]),
    (("黄金", "金矿", "白银", "贵金属"), ["贵金属"]),
    (("锂", "锂业", "锂矿"), ["能源金属", "有色金属"]),
    (("石油", "油气", "石化", "油服"), ["油气开采及服务", "油气开采", "石油石化"]),
    (("化工", "化学", "纯碱", "氯碱"), ["化学原料", "化学制品", "基础化工"]),
    (("芯片", "半导", "微电", "集成电路", "存储"), ["半导体", "存储芯片"]),
    (
        ("算力", "光模块", "服务器", "人工智能"),
        ["算力", "人工智能", "通信设备", "计算机设备"],
    ),
    (("航运", "海运", "港口", "远洋"), ["航运港口"]),
    (("茅台", "五粮液", "酒", "窖"), ["白酒", "食品饮料"]),
)

_KNOWN_STOCK_SECTORS: dict[str, list[str]] = {
    "600219": ["工业金属", "有色金属"],  # 南山铝业
}


def _infer_stock_sectors(
    code: str,
    name: str,
    real_sectors: dict[str, str],
    crowding_sectors: set[str],
) -> list[str]:
    """Infer real local THS sectors for a stock when sector_constituents has not been populated yet."""
    candidates: list[str] = []
    if code in _KNOWN_STOCK_SECTORS:
        candidates.extend(_KNOWN_STOCK_SECTORS[code])
    low_name = (name or "").lower()
    for keywords, secs in _STOCK_KEYWORD_SECTORS:
        if any(kw in low_name for kw in keywords):
            candidates.extend(secs)
    for meta in COMMODITY_META.values():
        if any(kw in low_name for kw in meta.get("keywords", [])):
            candidates.extend(meta.get("benefit", []))
    if not candidates:
        return []
    combined_catalog = dict(real_sectors)
    for sec in crowding_sectors:
        combined_catalog.setdefault(sec, sec)
    return resolve_real_sectors(list(dict.fromkeys(candidates)), combined_catalog)


def stock_checkup(c, code: str, *, http_get=None) -> dict:
    """Reverse industry wind & hidden-mine checkup for a single A-share stock."""
    info = stock(code)
    rad_cfg = radar_settings_row(c)
    unlock_thresh = float(D(str(rad_cfg["unlock_ratio_threshold_pct"])))
    blindbox_days = int(rad_cfg["earnings_blindbox_days"])
    day = today()

    with market() as m:
        sec_rows = rows(
            m,
            "select distinct sector_name from sector_constituents where thscode=?",
            info["thscode"],
        )
        sectors = [r["sector_name"] for r in sec_rows]
        if not sectors:
            real_sectors = _get_real_local_sectors(m)
            crowding_names = {
                r["sector_name"]
                for r in rows(
                    c, "select distinct sector_name from radar_sector_crowding"
                )
            }
            inferred = _infer_stock_sectors(
                code, info["name"], real_sectors, crowding_names
            )
            if inferred:
                ensure_sector_constituents(m, inferred, http_get=http_get)
                sec_rows = rows(
                    m,
                    "select distinct sector_name from sector_constituents where thscode=?",
                    info["thscode"],
                )
                sectors = [r["sector_name"] for r in sec_rows] or inferred

    # Crowding for primary sector
    sec_crowding = None
    if sectors:
        c_row = one(
            c,
            f"select * from radar_sector_crowding where sector_name in ({','.join('?' for _ in sectors)}) order by trade_date desc limit 1",
            *sectors,
        )
        if c_row:
            sec_crowding = crowding_dto(
                c_row, window_days=int(rad_cfg["crowding_window_days"])
            )

    # Match upstream commodities via sectors or stock name keywords
    latest_comm_day = one(
        c, "select max(trade_date) d from radar_commodity_signals"
    ).get("d")
    upstream_comms = []
    if latest_comm_day:
        all_comms = rows(
            c,
            "select * from radar_commodity_signals where trade_date=? order by id asc",
            latest_comm_day,
        )
        for cm in all_comms:
            b_secs = json.loads(cm.get("benefit_sectors_json") or "[]")
            p_secs = json.loads(cm.get("pressure_sectors_json") or "[]")
            meta_kw = COMMODITY_META.get(cm["symbol"], {}).get("keywords", [])
            hit_sector = any(
                s in u or u in s for u in sectors for s in (b_secs + p_secs)
            )
            hit_name = any(kw in info["name"].lower() for kw in meta_kw)
            if hit_sector or hit_name:
                upstream_comms.append(commodity_dto(cm))

    # US tech mappings
    us_tech_mappings = []
    latest_macro = one(
        c, "select * from radar_macro_snapshots order by id desc limit 1"
    )
    if latest_macro and sectors:
        for item in json.loads(latest_macro.get("us_tech_json") or "[]"):
            if any(
                ms in s or s in ms
                for s in sectors
                for ms in (item.get("mappedSectors") or [])
            ):
                us_tech_mappings.append(item)

    # 5-item structured checkup + badges
    cal, cal_ok = radar_sources.get_cached_calendar(c, code)
    checkup_items: list[dict] = []
    badges: list[dict] = []

    # 1. 30-day unlock
    if not cal_ok:
        item = dict(
            key="CALENDAR_MISSING",
            label="解禁/财报日历暂缺",
            tone="NEUTRAL",
            detail="外部日历源暂未返回数据，请以交易所/券商 App 最新公告为准，切勿默认为无风险",
        )
        checkup_items.append(item)
        badges.append(item)
    else:
        unlock_badge = None
        if cal.get("unlock_date") and cal.get("unlock_ratio_pct") not in (None, ""):
            try:
                u_days = (
                    date.fromisoformat(str(cal["unlock_date"])[:10])
                    - date.fromisoformat(day)
                ).days
                u_ratio = float(cal["unlock_ratio_pct"])
                if 0 <= u_days <= 30 and u_ratio >= unlock_thresh:
                    unlock_badge = dict(
                        key="UNLOCK_WARN",
                        label=f"隐形核弹·{u_days}天后解禁{u_ratio:.1f}%",
                        tone="DANGER",
                        detail=f"未来 {u_days} 天（{cal['unlock_date']}）有限售股解禁，占流通股 {u_ratio:.1f}%",
                    )
            except ValueError:
                pass
        if unlock_badge:
            checkup_items.append(unlock_badge)
            badges.append(unlock_badge)
        else:
            checkup_items.append(
                dict(
                    key="NO_UNLOCK",
                    label="近30天无大额解禁",
                    tone="POSITIVE",
                    detail="未来30个自然日内无大额限售股解禁记录",
                )
            )

    # 2. Insider reduction / buyback
    if cal.get("has_reduction_30d"):
        red_ratio = (
            float(cal["reduction_ratio_pct"])
            if cal.get("reduction_ratio_pct") not in (None, "")
            else 1.0
        )
        item = dict(
            key="REDUCTION_WARN",
            label="大股东减持预警",
            tone="DANGER",
            detail=f"近30日存在大股东/高管拟减持计划（约 {red_ratio:.1f}%）",
        )
        checkup_items.append(item)
        badges.append(item)
    elif cal.get("has_buyback_60d"):
        item = dict(
            key="INSIDER_BUY",
            label="真金白银护盘",
            tone="POSITIVE",
            detail="近60日存在现金回购注销或核心高管二级市场增持",
        )
        checkup_items.append(item)
        badges.append(item)
    else:
        checkup_items.append(
            dict(
                key="INSIDER_NEUTRAL",
                label="内部人动向平稳",
                tone="NEUTRAL",
                detail="近期无重大大股东减持或高管回购增持披露",
            )
        )

    # 3. Earnings blindbox countdown
    if not cal_ok:
        checkup_items.append(
            dict(
                key="EARNINGS_CALENDAR_MISSING",
                label="财报日历暂缺",
                tone="NEUTRAL",
                detail="暂未获取到预计定期财报披露日，请以交易所公告为准",
            )
        )
    else:
        d_left = cal.get("earnings_trading_days_left")
        if (
            d_left is not None
            and 0 <= int(d_left) <= blindbox_days
            and not cal.get("has_positive_preannounce_30d")
        ):
            item = dict(
                key="EARNINGS_BLINDBOX",
                label=f"临近财报盲盒期（{int(d_left)}日后披露）",
                tone="WARNING",
                detail=f"预计 {cal.get('next_earnings_date') or ''} 披露定期财报，且近30日无预增公告，请谨慎重仓",
            )
            checkup_items.append(item)
            badges.append(item)
        else:
            checkup_items.append(
                dict(
                    key="EARNINGS_SAFE",
                    label="暂未进入财报盲盒期",
                    tone="POSITIVE",
                    detail=f"预计财报披露日：{cal.get('next_earnings_date') or '暂无临近披露'}",
                )
            )

    # 4. Single-quarter earnings acceleration
    np_t = (
        float(cal["latest_q_net_profit"])
        if cal.get("latest_q_net_profit") not in (None, "")
        else None
    )
    g_t = (
        float(cal["latest_q_yoy_pct"])
        if cal.get("latest_q_yoy_pct") not in (None, "")
        else None
    )
    g_prev = (
        float(cal["prev_q_yoy_pct"])
        if cal.get("prev_q_yoy_pct") not in (None, "")
        else None
    )
    if (
        np_t is not None
        and np_t > 0
        and g_t is not None
        and g_t >= 20.0
        and g_prev is not None
        and (g_t - g_prev) >= 10.0
    ):
        item = dict(
            key="QUARTERLY_ACCEL",
            label="单季业绩加速",
            tone="POSITIVE",
            detail=f"单季净利同比 +{g_t:.1f}%，较上季加速 +{g_t - g_prev:.1f}pct",
        )
        checkup_items.append(item)
        badges.append(item)
    elif np_t is not None and np_t > 0 and g_prev is not None and g_prev < 0:
        item = dict(
            key="TURNAROUND",
            label="困境反转·首次单季扭亏",
            tone="POSITIVE",
            detail="最新单季实现扭亏为盈",
        )
        checkup_items.append(item)
        badges.append(item)
    elif g_t is not None and g_t <= -30.0:
        item = dict(
            key="EARNINGS_WARN",
            label="业绩失速/预亏",
            tone="DANGER",
            detail=f"最新单季净利同比 {g_t:.1f}%",
        )
        checkup_items.append(item)
        badges.append(item)
    else:
        checkup_items.append(
            dict(
                key="EARNINGS_NEUTRAL",
                label="单季业绩平稳",
                tone="NEUTRAL",
                detail="暂无明显业绩加速或失速信号",
            )
        )

    # 5. Institution net buy 5d
    org_net = (
        float(cal["org_net_buy_5d"])
        if cal.get("org_net_buy_5d") not in (None, "")
        else None
    )
    if org_net is not None and org_net > 0:
        item = dict(
            key="ORG_NET_BUY",
            label="机构净买",
            tone="POSITIVE",
            detail=f"近5日龙虎榜机构专用席位净买入 {money(org_net)} 元",
        )
        checkup_items.append(item)
        badges.append(item)
    else:
        checkup_items.append(
            dict(
                key="ORG_NEUTRAL",
                label="近期无机构龙虎榜净买",
                tone="NEUTRAL",
                detail="近5日未出现龙虎榜机构专用席位净买入记录",
            )
        )

    # Recent 3 days related catalyst events
    since_day = (date.fromisoformat(day) - timedelta(days=3)).isoformat()
    recent_raw = rows(
        c,
        "select * from radar_catalyst_events where trade_date>=? order by published_at desc, id desc limit 30",
        since_day,
    )
    recent_events = []
    for ev in recent_raw:
        ev_secs = json.loads(ev.get("anchored_sectors_json") or "[]")
        if (
            code in (ev.get("original_title") or "")
            or info["name"] in (ev.get("zh_title") or "")
            or any(s in es or es in s for s in sectors for es in ev_secs)
        ):
            recent_events.append(event_summary_dto(ev))
            if len(recent_events) >= 10:
                break

    if sec_crowding:
        tone = (
            "DANGER"
            if sec_crowding["crowdingStage"] == "OVERHEATED"
            else "POSITIVE"
            if sec_crowding["crowdingStage"] == "LURKING"
            else "INFO"
        )
        badges.append(
            dict(
                key="SECTOR_CROWDING",
                label=f"{sec_crowding['sectorName']}·{sec_crowding['crowdingLabel']}",
                tone=tone,
                detail=f"板块成交占比 {sec_crowding['turnoverSharePct']}%",
            )
        )

    return dict(
        code=code,
        name=info["name"],
        sectors=sectors,
        sectorCrowding=sec_crowding,
        upstreamCommodities=upstream_comms,
        usTechMappings=us_tech_mappings,
        checkupItems=checkup_items,
        badges=badges,
        recentEvents=recent_events,
        calendarSourceOk=cal_ok,
        calendarNote=None
        if cal_ok
        else "解禁/财报日历暂缺，请以交易所/券商 App 最新公告为准，切勿默认为无风险",
    )


def get_stock_checkup(code_or_c, code: str | None = None, *, http_get=None) -> dict:
    """Convenience alias supporting both get_stock_checkup(code) and get_stock_checkup(c, code)."""
    if code is None:
        with db() as c:
            return stock_checkup(c, code_or_c, http_get=http_get)
    return stock_checkup(code_or_c, code, http_get=http_get)


def position_radar_enrichment(c, code: str, name: str) -> dict:
    """Non-invasive enrichment for V1.0 PortfolioPositionDto (radarBadges + upstreamCommodityHint)."""
    try:
        chk = stock_checkup(c, code)
        hint = None
        if chk["upstreamCommodities"]:
            # Pick highest priority commodity signal
            comms = sorted(
                chk["upstreamCommodities"],
                key=lambda x: RESONANCE_PRIORITY.get(x["resonanceLevel"], 9),
            )
            top = comms[0]
            chg = f" {top['change1dPct']}%" if top.get("change1dPct") else ""
            rec = (
                f" 5日仓单{top['receipt5dChangePct']}%"
                if top.get("receipt5dChangePct")
                else ""
            )
            hint = f"{top['name']}{chg}{rec}（{top['resonanceLabel']}）"
        return dict(radarBadges=chk["badges"], upstreamCommodityHint=hint)
    except Exception:
        return dict(radarBadges=[], upstreamCommodityHint=None)


def latest_macro_summary(c) -> dict | None:
    """Non-invasive globalMacro field for V1.0 DashboardDto."""
    try:
        row = one(c, "select * from radar_macro_snapshots order by id desc limit 1")
        return macro_dto(row) if row else None
    except Exception:
        return None


def brief_radar_appendix(c, kind: str) -> str:
    """Non-invasive V2.0 appendix for 09:10 premarket & 16:30 plan DingTalk briefs."""
    try:
        if kind == "premarket":
            m_row = one(
                c, "select * from radar_macro_snapshots order by id desc limit 1"
            )
            if not m_row:
                return ""
            m_dto = macro_dto(m_row)
            return (
                f"\n\n🌐 全球隔夜风向：【{m_dto['regimeLabel']}（{m_dto['totalScore']:+d}）】"
                f"CNH {m_dto.get('cnhRate') or '—'}（{m_dto['cnhDirectionLabel']}），"
                f"{m_dto['plainSummary']}"
            )
        if kind == "plan":
            crowd_rows = rows(
                c,
                """select * from radar_sector_crowding
                where trade_date=(select max(trade_date) from radar_sector_crowding)
                  and crowding_stage in ('LURKING','MAIN_DIVERGENCE')
                order by catalyst_count desc, turnover_share_pct desc limit 2""",
            )
            strong_comms = rows(
                c,
                """select name, change_1d_pct, resonance_level from radar_commodity_signals
                where trade_date=(select max(trade_date) from radar_commodity_signals)
                  and (holding_related=1 or resonance_level='STRONG_RESONANCE')
                order by holding_related desc, id asc limit 2""",
            )
            if not crowd_rows and not strong_comms:
                return ""
            parts = []
            if crowd_rows:
                sec_txt = "、".join(
                    f"{r['sector_name']}（{CROWDING_LABELS.get(r['crowding_stage'], r['crowding_stage'])}）"
                    for r in crowd_rows
                )
                parts.append(f"低拥挤风口：{sec_txt}")
            if strong_comms:
                cm_txt = "、".join(
                    f"{r['name']}({r.get('change_1d_pct') or '0'}%/{RESONANCE_LABELS.get(r['resonance_level'], '')})"
                    for r in strong_comms
                )
                parts.append(f"商品异动：{cm_txt}")
            return "\n\n🧭 今日产业风口摘要：" + "；".join(parts)
    except Exception:
        return ""
    return ""


# =============================================================================
# 9. Intraday Restrained Push & Daily Limit Controller (AC-23)
# =============================================================================


def dispatch_intraday_radar_alerts(
    holding_alerts: list[dict],
    s_tier_events: list[dict],
    *,
    trade_date: str | None = None,
) -> dict:
    """Restrained intraday push:
    1. Holding/watchlist alerts: dedup by (tradeDate + code + subtype), NEVER capped by S-tier daily limit.
    2. Market-wide S-tier non-OVERHEATED events: dedup by (tradeDate + primarySector), capped by s_tier_daily_limit.
    """
    from . import sentinel

    day = trade_date or today()
    with db() as c:
        cfg = radar_settings_row(c)
        s_push_enabled = bool(cfg["s_tier_push_enabled"])
        s_daily_limit = int(cfg["s_tier_daily_limit"])

    sent_holding = 0
    suppressed_holding = 0
    sent_s_tier = 0
    skipped_limit = 0
    suppressed_s_tier = 0

    # 1. Holding / watchlist reverse alerts (EXEMPT from S-tier daily limit!)
    for ha in holding_alerts:
        code = ha["code"]
        name = ha.get("name") or code
        subtype = str(ha.get("subtype") or "RISK").upper()
        dedup_key = f"{day}:{code}:RADAR_HOLDING:{subtype}"
        alert_id = sentinel.emit(
            f"RADAR_HOLDING_{subtype}",
            ha.get("title") or f"【持仓行业风向提醒】{name}（{code}）",
            ha.get("advice")
            or ha.get("text")
            or "持仓关联行业/商品或暗雷触发提醒，请及时查看详情。",
            level=ha.get("level") or "RED",
            queue="RADAR",
            code=code,
            name=name,
            dedup_key=dedup_key,
            trade_date_override=day,
        )
        with db() as c:
            row = one(c, "select push_status from alert_logs where id=?", alert_id)
        st = row.get("push_status") if row else "SUPPRESSED"
        if st == "DELIVERED":
            sent_holding += 1
        elif st == "SUPPRESSED":
            suppressed_holding += 1

    # 2. Market-wide S-tier non-OVERHEATED catalysts (CAPPED by s_tier_daily_limit)
    for ev in s_tier_events:
        if (
            ev.get("tier") != "S"
            or ev.get("crowding_stage") == "OVERHEATED"
            or not s_push_enabled
        ):
            continue
        sectors = (
            ev.get("anchored_sectors")
            if isinstance(ev.get("anchored_sectors"), list)
            else json.loads(ev.get("anchored_sectors_json") or "[]")
        )
        primary_sector = (
            sectors[0] if sectors else (ev.get("zh_title") or "MARKET")[:20]
        )
        dedup_key = f"{day}:SECTOR:{primary_sector}:RADAR_S_TIER"

        with db() as c:
            already_delivered_sector = one(
                c,
                "select id from alert_logs where dedup_key=? and push_status='DELIVERED'",
                dedup_key,
            )
            delivered_s_today = c.execute(
                "select count(*) from alert_logs where trade_date=? and queue_type='RADAR' and signal_type='RADAR_S_TIER' and push_status='DELIVERED'",
                (day,),
            ).fetchone()[0]

        if already_delivered_sector:
            suppressed_s_tier += 1
            if ev.get("id"):
                with db(True) as c:
                    update(
                        c,
                        "radar_catalyst_events",
                        dict(push_status="SUPPRESSED"),
                        "id=?",
                        ev["id"],
                    )
            continue

        if delivered_s_today >= s_daily_limit:
            skipped_limit += 1
            limit_msg = f"今日 S 级催化钉钉推送已达上限（{s_daily_limit} 条），本次事件仅记录在网页雷达中不打扰推送"
            with db(True) as c:
                if ev.get("id"):
                    update(
                        c,
                        "radar_catalyst_events",
                        dict(push_status="SKIPPED_DAILY_LIMIT"),
                        "id=?",
                        ev["id"],
                    )
                insert(
                    c,
                    "alert_logs",
                    dict(
                        trade_date=day,
                        triggered_at=stamp(),
                        level="BLUE",
                        queue_type="RADAR",
                        code=None,
                        name=primary_sector,
                        signal_type="RADAR_S_TIER",
                        dedup_key=f"{dedup_key}:LIMIT:{ev.get('id') or uuid.uuid4().hex[:6]}",
                        title=f"【S级催化-已达日上限】{ev.get('zh_title') or primary_sector}",
                        plain_advice=limit_msg,
                        markdown_payload=f"### {ev.get('zh_title') or primary_sector}\n\n{limit_msg}",
                        push_status="SUPPRESSED",
                    ),
                )
            continue

        alert_id = sentinel.emit(
            "RADAR_S_TIER",
            f"【S级产业催化】{ev.get('zh_title') or primary_sector}",
            f"锚定板块：{primary_sector}。{ev.get('plain_essence') or ''}",
            level="ORANGE",
            queue="RADAR",
            code=None,
            name=primary_sector,
            dedup_key=dedup_key,
            trade_date_override=day,
        )
        with db() as c:
            row = one(c, "select push_status from alert_logs where id=?", alert_id)
        st = row.get("push_status") if row else "NOT_PUSHED"
        if ev.get("id"):
            with db(True) as c:
                update(
                    c, "radar_catalyst_events", dict(push_status=st), "id=?", ev["id"]
                )
        if st == "DELIVERED":
            sent_s_tier += 1

    return dict(
        sentHolding=sent_holding,
        suppressedHolding=suppressed_holding,
        sentSTier=sent_s_tier,
        skippedDailyLimit=skipped_limit,
        suppressedSTier=suppressed_s_tier,
    )


# =============================================================================
# 10. Batch Orchestrator (PREMARKET / POSTMARKET / INTRADAY / FULL)
# =============================================================================


_HIGH_PRIORITY_KEYWORDS = (
    "涨价",
    "提价",
    "去库",
    "仓单",
    "减产",
    "停产",
    "扩产",
    "缺口",
    "并购",
    "氧化铝",
    "算力",
    "数据中心",
    "光模块",
    "hbm",
    "存储",
    "半导体",
    "capex",
    "8-k",
    "强共振",
    "百亿",
)


def _is_high_priority_candidate(item: dict) -> bool:
    if item.get("source_type") in ("SEC_8K", "THS_TOPIC", "THS_ANOMALY", "COMMODITY"):
        return True
    text = f"{item.get('original_title') or ''} {item.get('original_snippet') or ''}".lower()
    return any(kw in text for kw in _HIGH_PRIORITY_KEYWORDS)


def _sort_catalyst_candidates(items: list[dict]) -> list[dict]:
    """Sort kept news items by: holding_related DESC -> high-weight/S-tier candidate DESC -> published_at DESC."""
    by_time_desc = sorted(
        items,
        key=lambda x: str(x.get("published_at") or ""),
        reverse=True,
    )
    return sorted(
        by_time_desc,
        key=lambda x: (
            0 if x.get("holding_related") else 1,
            0 if _is_high_priority_candidate(x) else 1,
        ),
    )


def begin_radar_run(mode: str = "FULL") -> dict:
    if mode not in ("PREMARKET", "POSTMARKET", "INTRADAY", "FULL"):
        raise Error("mode", "无效的雷达运行模式")
    with db(True) as c:
        run_id = insert(
            c,
            "radar_runs",
            dict(
                mode=mode,
                status="RUNNING",
                started_at=stamp(),
            ),
        )
        return run_dto(one(c, "select * from radar_runs where id=?", run_id))


def run_radar_batch(
    mode: str = "FULL",
    use_external: bool = True,
    *,
    _lock_acquired: bool = False,
) -> dict:
    """Single-flight entry point: acquire lock (unless already held by caller), create & run radar batch."""
    acquired_here = False
    if not _lock_acquired:
        if not try_acquire_run_lock():
            raise Error(
                "radar",
                "产业风口雷达批处理正在运行中，请稍候",
                "TASK_CONFLICT",
                409,
            )
        acquired_here = True
    try:
        run = begin_radar_run(mode)
        return execute_radar_run(
            run["id"],
            mode=mode,
            use_external=use_external,
            _lock_acquired=True,
        )
    finally:
        if acquired_here:
            release_run_lock()


def execute_radar_run(
    run_id: int,
    mode: str = "FULL",
    use_external: bool = True,
    *,
    _lock_acquired: bool = False,
) -> dict:
    """Execute full/premarket/postmarket/intraday radar pipeline with single-flight lock & bounded timeout."""
    acquired_here = False
    if not _lock_acquired:
        if not try_acquire_run_lock():
            with db(True) as c:
                update(
                    c,
                    "radar_runs",
                    dict(
                        status="FAILED",
                        error_message="产业风口雷达批处理正在运行中，请稍候",
                        finished_at=stamp(),
                    ),
                    "id=?",
                    run_id,
                )
                return run_dto(one(c, "select * from radar_runs where id=?", run_id))
        acquired_here = True

    day = today()
    raw_items: list[dict] = []
    llm_calls = 0
    events_created = 0
    alerts_sent = 0
    partial_errors: list[str] = []
    deadline = time.monotonic() + RADAR_BATCH_TIMEOUT_SEC

    def _over_budget() -> bool:
        return time.monotonic() >= deadline

    try:
        with db() as c:
            cfg = radar_settings_row(c)
            sys_cfg = settings(c)
            us_symbols = json.loads(cfg["us_tech_symbols_json"] or "[]")
            held_codes, held_names, held_sectors, held_comm_kw = _get_user_exposure(c)

        # 1. Yahoo global macro + commodities + 9 US tech benchmarks
        if (
            use_external
            and cfg["yahoo_enabled"]
            and mode in ("PREMARKET", "FULL")
            and not _over_budget()
        ):
            try:
                all_yahoo = list(
                    dict.fromkeys(
                        list(radar_sources.YAHOO_MACRO_SYMBOLS)
                        + [s for s, _, _ in radar_sources.YAHOO_COMMODITIES]
                        + us_symbols
                    )
                )
                y_data = radar_sources.fetch_yahoo_bundle(all_yahoo)
                if y_data:
                    snap = compute_macro_snapshot(y_data, us_symbols, trade_date=day)
                    with db(True) as c:
                        save_macro_snapshot(c, snap)
                    y_comms = []
                    for sym, cname, unit in radar_sources.YAHOO_COMMODITIES:
                        item = y_data.get(sym)
                        if not item:
                            continue
                        y_comms.append(
                            evaluate_commodity_signal(
                                dict(
                                    trade_date=day,
                                    symbol=sym,
                                    name=cname,
                                    market_source="YAHOO_GLOBAL",
                                    latest_price=money(item["latest_price"]),
                                    unit=unit,
                                    change_1d_pct=item["change_1d_pct"],
                                    change_5d_pct=item["change_5d_pct"],
                                    is_60d_high=item["is_60d_high"],
                                    data_delayed=False,
                                ),
                                cfg,
                                held_sectors,
                                held_names,
                            )
                        )
                    if y_comms:
                        with db(True) as c:
                            save_commodity_signals(c, y_comms)
                else:
                    partial_errors.append("Yahoo暂不可用")
            except Exception as exc:
                partial_errors.append(f"Yahoo异常:{type(exc).__name__}")

        # 2. THS public futures + news
        if use_external and mode in ("POSTMARKET", "INTRADAY", "FULL"):
            if not _over_budget():
                try:
                    ths_comms = radar_sources.fetch_ths_futures(day)
                    if ths_comms:
                        evaluated = [
                            evaluate_commodity_signal(
                                item, cfg, held_sectors, held_names
                            )
                            for item in ths_comms
                        ]
                        with db(True) as c:
                            save_commodity_signals(c, evaluated)
                except Exception as exc:
                    partial_errors.append(f"THS期货降级:{type(exc).__name__}")

            if not _over_budget():
                try:
                    raw_items.extend(
                        radar_sources.fetch_ths_news(mode=mode, trade_date=day)
                    )
                except Exception as exc:
                    partial_errors.append(f"THS快讯降级:{type(exc).__name__}")

        # 3. SEC EDGAR 8-K (silently paused if no valid email UA)
        if use_external and mode in ("PREMARKET", "FULL") and not _over_budget():
            try:
                raw_items.extend(
                    radar_sources.fetch_sec_8k(
                        bool(cfg["sec_enabled"]), cfg["sec_user_agent"]
                    )
                )
            except Exception as exc:
                partial_errors.append(f"SEC异常:{type(exc).__name__}")

        # 4. Global RSS
        if use_external and cfg["rss_enabled"] and not _over_budget():
            try:
                raw_items.extend(radar_sources.fetch_rss_sources(True))
            except Exception as exc:
                partial_errors.append(f"RSS异常:{type(exc).__name__}")

        # 5. Eastmoney zero-dependency public calendars
        if (
            use_external
            and cfg["akshare_enabled"]
            and mode in ("PREMARKET", "POSTMARKET", "FULL")
            and not _over_budget()
        ):
            ok, _ = radar_sources.fetch_akshare_calendars(
                list(held_codes) if held_codes else None
            )
            if not ok:
                partial_errors.append("日历源降级缓存")

        # 5b. Vectorized DuckDB sector crowding sync (POSTMARKET/FULL always; PREMARKET if missing/stale)
        if mode in ("PREMARKET", "POSTMARKET", "FULL") and not _over_budget():
            try:
                with db(True) as c, market() as m:
                    need_sync = mode in ("POSTMARKET", "FULL")
                    if not need_sync:
                        latest_crowd = one(
                            c, "select max(trade_date) d from radar_sector_crowding"
                        ).get("d")
                        latest_idx_row = m.execute(
                            "select max(trade_date) from index_daily_bars where index_type != 'BROAD' and turnover > 0"
                        ).fetchone()
                        latest_idx = (
                            str(latest_idx_row[0])
                            if latest_idx_row and latest_idx_row[0]
                            else None
                        )
                        if latest_idx and (
                            not latest_crowd or latest_crowd < latest_idx
                        ):
                            need_sync = True
                    if need_sync:
                        sync_sector_crowding_from_duckdb(c, m, trade_date=day)
            except Exception as exc:
                _LOG.warning(
                    "[radar:crowding_sync] 板块拥挤度同步异常: %s", sanitize(str(exc))
                )
                partial_errors.append(f"拥挤度同步异常:{type(exc).__name__}")

        # 6. Local noise filter (>=85% reduction) + Two-stage reasoning (strictly <= 12 LLM calls/batch)
        kept, stats = filter_raw_news(
            raw_items,
            held_codes=held_codes,
            held_names=held_names,
            held_sectors=held_sectors,
            held_commodity_keywords=held_comm_kw,
        )

        new_s_events = []
        llm_configured = bool(
            (sys_cfg.get("llm_base_url") or "").strip()
            and (sys_cfg.get("llm_model_name") or "").strip()
        )
        llm_attempts = 0
        new_sector_hits: dict[str, int] = {}

        with db(True) as c, market() as m:
            unseen = [
                item
                for item in kept
                if not one(
                    c,
                    "select id from radar_catalyst_events where external_id=?",
                    item["external_id"],
                )
            ]
            prioritized = _sort_catalyst_candidates(unseen)

            for item in prioritized[:20]:
                if _over_budget():
                    partial_errors.append("批处理达到时间上限已提前收尾")
                    break
                force_fallback = llm_attempts >= MAX_LLM_CALLS_PER_BATCH
                if llm_configured and not force_fallback:
                    llm_attempts += 1
                stage1 = analyze_catalyst_stage1(
                    c,
                    m,
                    f"{item['original_title']} {item.get('original_snippet', '')}",
                    force_local_fallback=force_fallback,
                )
                if stage1["llm_used"]:
                    llm_calls += 1
                anchored = stage1["anchored_sectors"]
                benchmarks, core, folded = score_sector_candidates(
                    c, m, anchored, trade_date=day
                )
                c_stage = "NEW_CONCEPT"
                if anchored:
                    cr = one(
                        c,
                        "select crowding_stage from radar_sector_crowding where sector_name=? order by trade_date desc limit 1",
                        anchored[0],
                    )
                    if cr:
                        c_stage = cr["crowding_stage"]
                ev_id = insert(
                    c,
                    "radar_catalyst_events",
                    dict(
                        trade_date=day,
                        published_at=item.get("published_at") or stamp(),
                        tier=stage1["tier"],
                        source_type=item["source_type"],
                        source_name=item["source_name"],
                        external_id=item["external_id"],
                        original_title=item["original_title"],
                        zh_title=stage1["zh_title"],
                        original_snippet=item.get("original_snippet") or "",
                        source_url=item.get("source_url"),
                        plain_essence=stage1["plain_essence"],
                        benefit_chain_json=dumps(stage1["benefit_chain"]),
                        pressure_chain_json=dumps(stage1["pressure_chain"]),
                        anchored_sectors_json=dumps(anchored),
                        crowding_stage=c_stage,
                        candidates_json=dumps(core),
                        benchmark_leaders_json=dumps(benchmarks),
                        risk_folded_json=dumps(folded),
                        risk_folded_count=len(folded),
                        llm_used=1 if stage1["llm_used"] else 0,
                        llm_degraded=1 if stage1["llm_degraded"] else 0,
                        holding_related=1 if item.get("holding_related") else 0,
                        bookmarked=0,
                        push_status="NOT_PUSHED",
                    ),
                )
                events_created += 1
                for sec_name in anchored:
                    new_sector_hits[sec_name] = new_sector_hits.get(sec_name, 0) + 1
                if stage1["tier"] == "S":
                    new_s_events.append(
                        dict(
                            id=ev_id,
                            tier="S",
                            crowding_stage=c_stage,
                            anchored_sectors=anchored,
                            zh_title=stage1["zh_title"],
                            plain_essence=stage1["plain_essence"],
                        )
                    )

            if new_sector_hits:
                latest_crowd_day = one(
                    c, "select max(trade_date) d from radar_sector_crowding"
                ).get("d")
                if latest_crowd_day:
                    for sec_name, delta in new_sector_hits.items():
                        c.execute(
                            "update radar_sector_crowding set catalyst_count = catalyst_count + ?, updated_at=? where trade_date=? and sector_name=?",
                            (delta, stamp(), latest_crowd_day, sec_name),
                        )

        # 7. Sandbox 1/3/5/10d backfill on postmarket/full
        if mode in ("POSTMARKET", "FULL") and not _over_budget():
            backfill_sandbox_returns(day)

        # 8. Intraday restrained push
        if mode == "INTRADAY" and new_s_events and not _over_budget():
            push_res = dispatch_intraday_radar_alerts([], new_s_events, trade_date=day)
            alerts_sent = push_res["sentHolding"] + push_res["sentSTier"]

        status = "PARTIAL" if partial_errors else "SUCCESS"
        err_msg = "；".join(partial_errors) if partial_errors else None
        with db(True) as c:
            update(
                c,
                "radar_runs",
                dict(
                    status=status,
                    raw_items_count=stats["raw_items_count"],
                    filtered_items_count=stats["filtered_items_count"],
                    noise_reduction_pct=stats["noise_reduction_pct"],
                    llm_calls_count=llm_calls,
                    events_created_count=events_created,
                    alerts_sent_count=alerts_sent,
                    error_message=err_msg,
                    finished_at=stamp(),
                ),
                "id=?",
                run_id,
            )
            return run_dto(one(c, "select * from radar_runs where id=?", run_id))
    except Exception as exc:
        with db(True) as c:
            update(
                c,
                "radar_runs",
                dict(
                    status="FAILED",
                    error_message=sanitize(f"{type(exc).__name__}: {exc}"),
                    finished_at=stamp(),
                ),
                "id=?",
                run_id,
            )
            return run_dto(one(c, "select * from radar_runs where id=?", run_id))
    finally:
        if acquired_here:
            release_run_lock()


# =============================================================================
# 11. Settings Validation (PRD_V2.0 A.3) & RSS CRUD
# =============================================================================


_ONE_DECIMAL_RE = re.compile(r"^[0-9]{1,3}(?:\.[0-9])?$")
_TIME_HHMM_RE = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")


def _normalize_url(url: str) -> str:
    u = urlsplit(url.strip())
    if (
        u.scheme not in ("http", "https")
        or not u.hostname
        or re.search(r"\s", url.strip())
    ):
        raise Error("url", "请输入合法的 RSS 地址（须以 http:// 或 https:// 开头）")
    netloc = u.hostname.lower() + (f":{u.port}" if u.port else "")
    path = u.path.rstrip("/") or "/"
    query = f"?{u.query}" if u.query else ""
    return f"{u.scheme.lower()}://{netloc}{path}{query}"


def update_radar_settings(c, payload: dict) -> dict:
    """Validate and save V2.0 radar settings strictly per PRD_V2.0 Appendix A.3."""
    old = radar_settings_row(c)
    # Map incoming snake_case keys from main.py's snake(k) to exact SQLite column names
    key_map = {
        "yahoo_enabled": "yahoo_enabled",
        "sec_enabled": "sec_enabled",
        "sec_user_agent": "sec_user_agent",
        "rss_enabled": "rss_enabled",
        "akshare_enabled": "akshare_enabled",
        "premarket_batch_time": "premarket_batch_time",
        "postmarket_batch_time": "postmarket_batch_time",
        "intraday_interval_min": "intraday_interval_min",
        "s_tier_push_enabled": "s_tier_push_enabled",
        "s_tier_daily_limit": "s_tier_daily_limit",
        "commodity1d_pct_threshold": "commodity_1d_pct_threshold",
        "commodity_1d_pct_threshold": "commodity_1d_pct_threshold",
        "commodity5d_pct_threshold": "commodity_5d_pct_threshold",
        "commodity_5d_pct_threshold": "commodity_5d_pct_threshold",
        "receipt5d_drop_threshold": "receipt_5d_drop_threshold",
        "receipt_5d_drop_threshold": "receipt_5d_drop_threshold",
        "crowding_overheat_pct": "crowding_overheat_pct",
        "crowding_window_days": "crowding_window_days",
        "high_pos10d_pct": "high_pos_10d_pct",
        "high_pos_10d_pct": "high_pos_10d_pct",
        "high_pos20d_pct": "high_pos_20d_pct",
        "high_pos_20d_pct": "high_pos_20d_pct",
        "unlock_ratio_threshold_pct": "unlock_ratio_threshold_pct",
        "earnings_blindbox_days": "earnings_blindbox_days",
    }

    patch = {}
    for k, v in payload.items():
        if k == "us_tech_symbols":
            if not isinstance(v, list) or not v or len(v) > 30:
                raise Error("usTechSymbols", "请保留 1–30 个有效美股科技标杆代码")
            cleaned = [str(sym).strip().upper() for sym in v if str(sym).strip()]
            if not cleaned:
                raise Error("usTechSymbols", "请保留至少 1 个有效美股科技标杆代码")
            patch["us_tech_symbols_json"] = dumps(list(dict.fromkeys(cleaned)))
        elif k in key_map:
            col = key_map[k]
            if isinstance(v, bool):
                patch[col] = 1 if v else 0
            else:
                patch[col] = v

    merged = old | patch

    # A.3 Rule 1: SEC enabled requires valid email User-Agent
    if bool(merged["sec_enabled"]) and not radar_sources.is_valid_sec_user_agent(
        merged.get("sec_user_agent")
    ):
        raise Error(
            "secUserAgent",
            "开启 SEC EDGAR 必须填写包含联系邮箱的合规 User-Agent",
        )

    # A.3 Rule 2: S-tier daily limit 1..10 integer
    s_lim = merged["s_tier_daily_limit"]
    if type(s_lim) is not int or not (1 <= s_lim <= 10):
        raise Error("sTierDailyLimit", "S 级每日推送上限须在 1–10 条之间")

    # A.3 Rule 3: Crowding overheat percentile 70..95 integer
    overheat = merged["crowding_overheat_pct"]
    if type(overheat) is not int or not (70 <= overheat <= 95):
        raise Error("crowdingOverheatPct", "过热分位阈值须设在 70%–95% 之间")

    if int(merged["crowding_window_days"]) not in (120, 250):
        raise Error("crowdingWindowDays", "拥挤度历史窗口仅支持 120 或 250 日")

    # A.3 Rule 4: Unlock ratio 1.0..20.0 with at most 1 decimal place
    unlock_str = str(merged["unlock_ratio_threshold_pct"]).strip()
    if not _ONE_DECIMAL_RE.fullmatch(unlock_str):
        raise Error(
            "unlockRatioThresholdPct",
            "解禁比例阈值须在 1.0%–20.0% 之间（最多 1 位小数）",
        )
    try:
        u_dec = D(unlock_str)
    except InvalidOperation:
        raise Error(
            "unlockRatioThresholdPct", "解禁比例阈值须在 1.0%–20.0% 之间"
        ) from None
    if not (D("1.0") <= u_dec <= D("20.0")):
        raise Error("unlockRatioThresholdPct", "解禁比例阈值须在 1.0%–20.0% 之间")

    # A.3 Rule 5: highPos10dPct 10..40 and strictly < highPos20dPct
    h10 = merged["high_pos_10d_pct"]
    h20 = merged["high_pos_20d_pct"]
    if (
        type(h10) is not int
        or not (10 <= h10 <= 40)
        or type(h20) is not int
        or not (h10 < h20 <= 100)
    ):
        raise Error("highPos10dPct", "10 日高位阈值须在 10%–40% 之间且小于 20 日阈值")

    # Additional PRD 4.4 bounds
    interval = merged["intraday_interval_min"]
    if type(interval) is not int or not (5 <= interval <= 30):
        raise Error("intradayIntervalMin", "盘中巡检间隔须在 5–30 分钟之间")

    blindbox = merged["earnings_blindbox_days"]
    if type(blindbox) is not int or not (1 <= blindbox <= 10):
        raise Error("earningsBlindboxDays", "财报盲盒提前交易日数须在 1–10 日之间")

    for time_col, camel_k in (
        ("premarket_batch_time", "premarketBatchTime"),
        ("postmarket_batch_time", "postmarketBatchTime"),
    ):
        if not _TIME_HHMM_RE.fullmatch(str(merged[time_col] or "")):
            raise Error(camel_k, "时间格式应为 HH:mm")

    for dec_col, camel_k in (
        ("commodity_1d_pct_threshold", "commodity1dPctThreshold"),
        ("commodity_5d_pct_threshold", "commodity5dPctThreshold"),
        ("receipt_5d_drop_threshold", "receipt5dDropThreshold"),
    ):
        raw_v = str(merged[dec_col]).strip()
        if not re.fullmatch(r"[0-9]{1,2}(?:\.[0-9]{1,2})?", raw_v) or not (
            D("0.5") <= D(raw_v) <= D("50.0")
        ):
            raise Error(camel_k, "请输入 0.5 至 50.0 之间的有效百分比阈值")

    if patch:
        update(c, "radar_settings", patch | dict(updated_at=stamp()), "id=1")

    # Sync SEC health status if disabled or UA cleared
    if not bool(merged["sec_enabled"]) or not radar_sources.is_valid_sec_user_agent(
        merged.get("sec_user_agent")
    ):
        radar_sources.record_source_health(
            "SEC_EDGAR",
            "PAUSED",
            "SEC EDGAR 已关闭或未配置合规 User-Agent，已静默暂停",
            conn=c,
        )
    return get_radar_settings(c)


def reset_radar_settings(c) -> dict:
    """Restore V2.0 radar threshold & schedule defaults while preserving SEC UA & RSS sources."""
    defaults = dict(
        us_tech_symbols_json='["^SOX","NVDA","AAPL","TSLA","MU","TSM","MSFT","META","AMZN"]',
        premarket_batch_time="08:45",
        postmarket_batch_time="15:45",
        intraday_interval_min=15,
        s_tier_push_enabled=1,
        s_tier_daily_limit=3,
        commodity_1d_pct_threshold="2.5",
        commodity_5d_pct_threshold="5.0",
        receipt_5d_drop_threshold="5.0",
        crowding_overheat_pct=85,
        crowding_window_days=120,
        high_pos_10d_pct=20,
        high_pos_20d_pct=35,
        unlock_ratio_threshold_pct="5.0",
        earnings_blindbox_days=5,
        updated_at=stamp(),
    )
    update(c, "radar_settings", defaults, "id=1")
    return get_radar_settings(c)


def create_rss_source(c, payload: dict) -> dict:
    name = str(payload.get("name") or "").strip()
    if not name or len(name) > 60:
        raise Error("name", "请输入 1–60 字的 RSS 源名称")
    raw_url = str(payload.get("url") or "").strip()
    norm_url = _normalize_url(raw_url)
    for existing in rows(c, "select id, url from radar_rss_sources"):
        try:
            if _normalize_url(existing["url"]) == norm_url:
                raise Error("url", "该 RSS 源已存在", "TASK_CONFLICT", 409)
        except Error as exc:
            if exc.status == 409:
                raise
    rss_id = insert(
        c,
        "radar_rss_sources",
        dict(
            name=name,
            url=raw_url,
            category=str(payload.get("category") or "CUSTOM"),
            is_preset=0,
            enabled=1 if payload.get("enabled", True) else 0,
            created_at=stamp(),
            updated_at=stamp(),
        ),
    )
    return rss_dto(one(c, "select * from radar_rss_sources where id=?", rss_id))


def update_rss_source(c, rss_id: int, payload: dict) -> dict:
    old = require(one(c, "select * from radar_rss_sources where id=?", rss_id))
    patch = {}
    if "name" in payload:
        name = str(payload["name"] or "").strip()
        if not name or len(name) > 60:
            raise Error("name", "请输入 1–60 字的 RSS 源名称")
        patch["name"] = name
    if "url" in payload:
        raw_url = str(payload["url"] or "").strip()
        norm_url = _normalize_url(raw_url)
        for existing in rows(
            c, "select id, url from radar_rss_sources where id<>?", rss_id
        ):
            try:
                if _normalize_url(existing["url"]) == norm_url:
                    raise Error("url", "该 RSS 源已存在", "TASK_CONFLICT", 409)
            except Error as exc:
                if exc.status == 409:
                    raise
        patch["url"] = raw_url
    if "category" in payload:
        patch["category"] = str(payload["category"] or old["category"])
    if "enabled" in payload:
        patch["enabled"] = 1 if payload["enabled"] else 0
    if patch:
        update(c, "radar_rss_sources", patch | dict(updated_at=stamp()), "id=?", rss_id)
    return rss_dto(one(c, "select * from radar_rss_sources where id=?", rss_id))


def delete_rss_source(c, rss_id: int) -> dict:
    require(one(c, "select id from radar_rss_sources where id=?", rss_id))
    c.execute("delete from radar_rss_sources where id=?", (rss_id,))
    return {}


# =============================================================================
# 12. Query & Overview Helpers (Aligned with OpenAPI v2.0.0)
# =============================================================================


def get_overview(c) -> dict:
    cfg = radar_settings_row(c)
    window_days = int(cfg["crowding_window_days"])
    m_row = one(c, "select * from radar_macro_snapshots order by id desc limit 1")
    latest_crowd_day = one(
        c, "select max(trade_date) d from radar_sector_crowding"
    ).get("d")
    top_sectors = (
        [
            crowding_dto(r, window_days=window_days)
            for r in rows(
                c,
                "select * from radar_sector_crowding where trade_date=? order by catalyst_count desc, cast(turnover_share_pct as real) desc limit 10",
                latest_crowd_day,
            )
        ]
        if latest_crowd_day
        else []
    )
    latest_comm_day = one(
        c, "select max(trade_date) d from radar_commodity_signals"
    ).get("d")
    strong_comms = []
    if latest_comm_day:
        raw_comms = rows(
            c,
            "select * from radar_commodity_signals where trade_date=?",
            latest_comm_day,
        )
        raw_comms.sort(
            key=lambda x: (
                0 if x["holding_related"] else 1,
                RESONANCE_PRIORITY.get(x["resonance_level"], 9),
                -float(x["change_5d_pct"] or "-9999"),
            )
        )
        strong_comms = [commodity_dto(x) for x in raw_comms[:10]]
    health_list = [
        source_health_dto(r)
        for r in rows(c, "select * from radar_source_health order by source_key asc")
    ]
    latest_run = run_dto(one(c, "select * from radar_runs order by id desc limit 1"))
    return dict(
        macro=macro_dto(m_row) if m_row else None,
        topCrowdingSectors=top_sectors,
        strongCommodities=strong_comms,
        sourceHealth=health_list,
        latestRun=latest_run,
    )


def list_commodities(c, q: dict, *, export: bool = False):
    latest_day = one(c, "select max(trade_date) d from radar_commodity_signals").get(
        "d"
    )
    items = (
        [
            commodity_dto(r)
            for r in rows(
                c,
                "select * from radar_commodity_signals where trade_date=?",
                latest_day,
            )
        ]
        if latest_day
        else []
    )
    kw = (q.get("keyword") or "").strip().lower()
    levels = set(q["resonanceLevels"].split(",")) if q.get("resonanceLevels") else None
    sources = set(q["marketSources"].split(",")) if q.get("marketSources") else None
    holding_only = bool(q.get("holdingOnly", False))

    filtered = []
    for x in items:
        if kw:
            hay = " ".join(
                [x["symbol"], x["name"], *x["benefitSectors"], *x["pressureSectors"]]
            ).lower()
            if kw not in hay:
                continue
        if levels and x["resonanceLevel"] not in levels:
            continue
        if sources and x["marketSource"] not in sources:
            continue
        if holding_only and not x["holdingRelated"]:
            continue
        filtered.append(x)

    filtered.sort(
        key=lambda x: (
            0 if x["holdingRelated"] else 1,
            RESONANCE_PRIORITY.get(x["resonanceLevel"], 9),
            -float(x["change5dPct"] or "-9999"),
            x["symbol"],
        )
    )
    if export:
        return filtered
    p, n = q.get("page", 1), q.get("pageSize", 50)
    return dict(
        items=filtered[(p - 1) * n : p * n], total=len(filtered), page=p, pageSize=n
    )


def list_sector_crowding(c, q: dict) -> dict:
    day = q.get("tradeDate") or one(
        c, "select max(trade_date) d from radar_sector_crowding"
    ).get("d")
    window_days = int(q.get("windowDays", 120))
    if not day:
        return dict(windowDays=window_days, items=[])
    recs = rows(
        c,
        "select * from radar_sector_crowding where trade_date=? order by catalyst_count desc, cast(turnover_share_pct as real) desc",
        day,
    )
    return dict(
        windowDays=window_days,
        items=[crowding_dto(r, window_days=window_days) for r in recs],
    )


def list_events(c, q: dict, *, export: bool = False):
    raw_rows = rows(
        c,
        "select * from radar_catalyst_events order by trade_date desc, case tier when 'S' then 0 when 'A' then 1 else 2 end, published_at desc, id desc",
    )
    items = [event_summary_dto(r) for r in raw_rows]
    kw = (q.get("keyword") or "").strip().lower()
    tiers = set(q["tiers"].split(",")) if q.get("tiers") else None
    src_types = set(q["sourceTypes"].split(",")) if q.get("sourceTypes") else None
    stages = set(q["crowdingStages"].split(",")) if q.get("crowdingStages") else None
    sector_filter = (q.get("sectorName") or "").strip()
    holding_only = bool(q.get("holdingOnly", False))
    bookmarked_only = bool(q.get("bookmarkedOnly", False))
    start_d = q.get("startDate") or ""
    end_d = q.get("endDate") or "9999-12-31"

    filtered = []
    for x in items:
        if not (start_d <= x["tradeDate"] <= end_d):
            continue
        if kw:
            hay = " ".join(
                [
                    x["zhTitle"],
                    x["originalTitle"],
                    x["sourceName"],
                    *x["anchoredSectors"],
                ]
            ).lower()
            if kw not in hay:
                continue
        if tiers and x["tier"] not in tiers:
            continue
        if src_types and x["sourceType"] not in src_types:
            continue
        if stages and x["crowdingStage"] not in stages:
            continue
        if sector_filter and sector_filter not in x["anchoredSectors"]:
            continue
        if holding_only and not x["holdingRelated"]:
            continue
        if bookmarked_only and not x["bookmarked"]:
            continue
        filtered.append(x)

    if export:
        return filtered
    p, n = q.get("page", 1), q.get("pageSize", 50)
    return dict(
        items=filtered[(p - 1) * n : p * n], total=len(filtered), page=p, pageSize=n
    )


def get_event_detail(c, event_id: int, *, hide_unallowed_boards: bool = False) -> dict:
    row = require(one(c, "select * from radar_catalyst_events where id=?", event_id))
    watch_codes = {r["code"] for r in rows(c, "select code from watchlist_items")}
    return event_detail_dto(
        row, hide_unallowed_boards=hide_unallowed_boards, watchlist_codes=watch_codes
    )


def toggle_event_bookmark(c, event_id: int, bookmarked: bool) -> dict:
    require(one(c, "select id from radar_catalyst_events where id=?", event_id))
    update(
        c,
        "radar_catalyst_events",
        dict(bookmarked=1 if bookmarked else 0),
        "id=?",
        event_id,
    )
    return get_event_detail(c, event_id)


def list_sandbox_history(c, q: dict, *, export: bool = False):
    watch_codes = {r["code"] for r in rows(c, "select code from watchlist_items")}
    raw_rows = rows(
        c, "select * from radar_sandbox_runs order by created_at desc, id desc"
    )
    items = [sandbox_dto(r, watchlist_codes=watch_codes) for r in raw_rows]
    kw = (q.get("keyword") or "").strip().lower()
    start_d = q.get("startDate") or ""
    end_d = q.get("endDate") or "9999-12-31"

    filtered = []
    for x in items:
        if not (start_d <= x["createdTradeDate"] <= end_d):
            continue
        if kw:
            hay = " ".join(
                [
                    x["inputText"],
                    x["zhTitle"],
                    x["plainEssence"],
                    *x["anchoredSectors"],
                    *x["top3Stocks"],
                ]
            ).lower()
            if kw not in hay:
                continue
        filtered.append(x)

    if export:
        return filtered
    p, n = q.get("page", 1), q.get("pageSize", 50)
    return dict(
        items=filtered[(p - 1) * n : p * n], total=len(filtered), page=p, pageSize=n
    )


def get_sandbox_detail(c, run_id: int) -> dict:
    row = require(one(c, "select * from radar_sandbox_runs where id=?", run_id))
    watch_codes = {r["code"] for r in rows(c, "select code from watchlist_items")}
    return sandbox_dto(row, watchlist_codes=watch_codes)


def delete_sandbox_run(c, run_id: int) -> dict:
    require(one(c, "select id from radar_sandbox_runs where id=?", run_id))
    c.execute("delete from radar_sandbox_runs where id=?", (run_id,))
    return {}
