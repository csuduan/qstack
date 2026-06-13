"""
研究任务解析器

从自然语言、自动触发事件、Cron 任务或资讯中提取研究任务的关键参数。
"""

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional


@dataclass
class ResearchTask:
    """研究任务标准化结构"""

    # 任务来源
    source: str  # "user" | "monitor" | "cron" | "news"
    raw_input: str

    # 解析后的关键参数
    symbol: Optional[str] = None
    product: Optional[str] = None
    theme: Optional[str] = None
    start: Optional[str] = None
    end: Optional[str] = None
    freq: str = "1d"

    # 策略偏好
    strategy_type: str = "seasonal"  # seasonal | momentum | mean_reversion | factor
    params: dict = field(default_factory=dict)

    # 产物名称（未指定时自动生成）
    strategy_name: Optional[str] = None

    # 优先级（监控触发通常为高优先级）
    priority: str = "P2"  # P0 | P1 | P2


class TaskParser:
    """研究任务解析器"""

    # 常见期货品种映射（通用代码 -> 交易所.品种）
    PRODUCT_EXCHANGE_MAP = {
        "rb": "SHFE.rb",
        "hc": "SHFE.hc",
        "i": "DCE.i",
        "j": "DCE.j",
        "jm": "DCE.jm",
        "cu": "SHFE.cu",
        "al": "SHFE.al",
        "zn": "SHFE.zn",
        "ni": "SHFE.ni",
        "au": "SHFE.au",
        "ag": "SHFE.ag",
        "sc": "INE.sc",
        "ta": "CZCE.TA",
        "ma": "CZCE.MA",
        "m": "DCE.m",
        "c": "DCE.c",
        "cf": "CZCE.CF",
        "sr": "CZCE.SR",
    }

    # 主题关键词
    THEME_KEYWORDS = {
        "seasonal": ["季节", "季节性", "月份", "月度"],
        "momentum": ["趋势", "动量", "突破", "趋势跟踪"],
        "mean_reversion": ["反转", "均值回归", "震荡", "超买超卖"],
        "factor": ["因子", "ic", "ir", "alpha"],
    }

    def __init__(self):
        self.today = datetime.now()

    def parse(self, raw_input: str, source: str = "user", priority: str = "P2") -> ResearchTask:
        """解析输入为标准化研究任务"""
        text = raw_input.strip()

        symbol = self._extract_symbol(text)
        product = self._extract_product(symbol)
        theme = self._extract_theme(text)
        start, end = self._extract_date_range(text)
        strategy_type = self._infer_strategy_type(text, theme)
        strategy_name = self._generate_strategy_name(product, strategy_type, text)

        return ResearchTask(
            source=source,
            raw_input=text,
            symbol=symbol,
            product=product,
            theme=theme,
            start=start,
            end=end,
            freq="1d",
            strategy_type=strategy_type,
            strategy_name=strategy_name,
            priority=priority,
        )

    def _extract_symbol(self, text: str) -> Optional[str]:
        """从文本中提取交易代码"""
        # 匹配 "螺纹钢" -> rb, "铁矿石" -> i 等
        product_map = {
            "螺纹钢": "rb",
            "铁矿石": "i",
            "热卷": "hc",
            "焦炭": "j",
            "焦煤": "jm",
            "铜": "cu",
            "铝": "al",
            "锌": "zn",
            "镍": "ni",
            "黄金": "au",
            "白银": "ag",
            "原油": "sc",
            "PTA": "ta",
            "甲醇": "ma",
            "豆粕": "m",
            "玉米": "c",
            "棉花": "cf",
            "白糖": "sr",
        }
        for name, code in product_map.items():
            if name in text:
                return self.PRODUCT_EXCHANGE_MAP.get(code)

        # 直接匹配交易所代码，如 SHFE.rb、rb、RB
        pattern = r"(?:([A-Z]{2,4})\.?)?([a-zA-Z]{1,2})(\d{0,4})"
        matches = re.findall(pattern, text)
        for exchange, product, month in matches:
            product_lower = product.lower()
            if product_lower in self.PRODUCT_EXCHANGE_MAP:
                base = self.PRODUCT_EXCHANGE_MAP[product_lower]
                if month:
                    return f"{base[:base.index('.') + 1]}{product_lower}{month}"
                return base
        return None

    def _extract_product(self, symbol: Optional[str]) -> Optional[str]:
        """从 symbol 提取品种小写代码"""
        if not symbol:
            return None
        # SHFE.rb -> rb
        parts = symbol.split(".")
        if len(parts) == 2:
            return "".join(c for c in parts[1] if c.isalpha()).lower()
        return "".join(c for c in symbol if c.isalpha()).lower()

    def _extract_theme(self, text: str) -> Optional[str]:
        """提取研究主题"""
        for theme, keywords in self.THEME_KEYWORDS.items():
            for kw in keywords:
                if kw in text:
                    return theme
        return None

    def _extract_date_range(self, text: str) -> tuple[Optional[str], Optional[str]]:
        """提取回测日期范围"""
        # 匹配 "2020-01-01 到 2025-01-01" 或 "2020~2025"
        patterns = [
            r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})\s*[~到至]\s*(\d{4})[-/](\d{1,2})[-/](\d{1,2})",
            r"(\d{4})\s*[~到至]\s*(\d{4})",
        ]

        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                groups = match.groups()
                if len(groups) == 6:
                    start = f"{groups[0]}-{int(groups[1]):02d}-{int(groups[2]):02d}"
                    end = f"{groups[3]}-{int(groups[4]):02d}-{int(groups[5]):02d}"
                    return start, end
                if len(groups) == 2:
                    return f"{groups[0]}-01-01", f"{groups[1]}-01-01"

        # 默认：5 年回测
        end = self.today.strftime("%Y-%m-%d")
        start = (self.today - timedelta(days=5 * 365)).strftime("%Y-%m-%d")
        return start, end

    def _infer_strategy_type(self, text: str, theme: Optional[str]) -> str:
        """推断策略类型"""
        if theme:
            return theme
        if any(kw in text for kw in ["趋势", "突破", "动量"]):
            return "momentum"
        if any(kw in text for kw in ["反转", "均值回归"]):
            return "mean_reversion"
        return "seasonal"

    def _generate_strategy_name(self, product: Optional[str], strategy_type: str, text: str) -> str:
        """生成策略产物名称"""
        p = product or "unknown"
        today_str = self.today.strftime("%Y%m%d")
        return f"{p}_{strategy_type}_{today_str}"
