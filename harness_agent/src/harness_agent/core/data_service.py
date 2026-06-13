"""
统一数据服务层

集成多个数据源：
- tqsdk: 期货行情、tick、主力合约（天勤）
- ricequant (rqdatac): 股票、期货、基本面数据（米筐）

设计原则：
1. 统一 DataProvider 接口，调用方无感知底层数据源
2. 多 provider 容错：一个失败自动 fallback 到下一个
3. 懒加载 SDK，避免启动时强制依赖
4. 凭据从环境变量读取，不硬编码
"""

import os
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Dict, List, Optional

import pandas as pd


class DataProviderError(Exception):
    """数据提供者错误"""
    pass


class DataProvider(ABC):
    """数据提供者抽象基类"""

    name: str = ""

    @abstractmethod
    def is_available(self) -> bool:
        """检查当前 provider 是否可用（凭据、依赖是否齐全）"""
        pass

    @abstractmethod
    def get_ohlcv(
        self,
        symbol: str,
        start: Optional[str] = None,
        end: Optional[str] = None,
        freq: str = "1d",
        fields: Optional[List[str]] = None,
    ) -> pd.DataFrame:
        """获取 K 线数据"""
        pass

    def get_quote(self, symbol: str) -> Dict[str, Any]:
        """获取实时行情快照（可选实现）"""
        raise NotImplementedError(f"{self.name} does not support get_quote")

    def get_contract_info(self, symbol: str) -> Dict[str, Any]:
        """获取合约信息（可选实现）"""
        raise NotImplementedError(f"{self.name} does not support get_contract_info")

    def _normalize_date(self, date_str: Optional[str]) -> Optional[str]:
        """统一日期格式为 YYYY-MM-DD"""
        if not date_str:
            return None
        try:
            return pd.to_datetime(date_str).strftime("%Y-%m-%d")
        except Exception:
            return date_str


class TqSdkProvider(DataProvider):
    """天勤 SDK 数据提供者 — 主打期货行情"""

    name = "tqsdk"

    def __init__(self, username: Optional[str] = None, password: Optional[str] = None):
        self.username = username or os.getenv("TQSDK_USERNAME")
        self.password = password or os.getenv("TQSDK_PASSWORD")
        self._api = None

    def is_available(self) -> bool:
        if not self.username or not self.password:
            return False
        try:
            import tqsdk  # noqa: F401
            return True
        except ImportError:
            return False

    def _get_api(self):
        """懒加载 TqApi"""
        if self._api is None:
            from tqsdk import TqApi, TqAuth
            self._api = TqApi(auth=TqAuth(self.username, self.password))
        return self._api

    def _to_tq_symbol(self, symbol: str) -> str:
        """
        将通用 symbol 转换为 tqsdk 格式。
        通用格式示例：SHFE.rb 或 SHFE.rb2608
        tqsdk 格式：SHFE.rb2608, KQ.m@SHFE.rb
        """
        symbol = symbol.strip()
        # 已是 tqsdk 主力合约格式，保持原样（大小写敏感）
        if symbol.startswith("KQ."):
            return symbol
        # 通用格式 exchange.product 或 exchange.product_code
        # 交易所大写，品种小写
        if "." in symbol:
            parts = symbol.split(".")
            if len(parts) == 2:
                exchange, code = parts
                exchange = exchange.upper()
                # 如果 code 是数字开头（具体合约月份），保持品种字母小写
                product = "".join(c for c in code if c.isalpha()).lower()
                month = "".join(c for c in code if c.isdigit())
                return f"{exchange}.{product}{month}"
        return symbol

    def get_ohlcv(
        self,
        symbol: str,
        start: Optional[str] = None,
        end: Optional[str] = None,
        freq: str = "1d",
        fields: Optional[List[str]] = None,
    ) -> pd.DataFrame:
        if not self.is_available():
            raise DataProviderError("TqSdk not available: missing credentials or tqsdk package")

        api = self._get_api()
        tq_symbol = self._to_tq_symbol(symbol)

        # 频率转换
        dur_sec = self._freq_to_seconds(freq)
        if dur_sec is None:
            raise DataProviderError(f"Unsupported freq: {freq}")

        # tqsdk 的 get_kline_serial 通过 data_length 限制行数，
        # 历史下载推荐用 DataDownloader。这里用 kline serial 做简单查询。
        # 估算 data_length：按交易日约 250 天/年
        data_length = self._estimate_length(start, end, freq)

        klines = api.get_kline_serial(tq_symbol, dur_sec, data_length=data_length)

        # 等待数据就绪（简单轮询）
        deadline = datetime.now().timestamp() + 30
        while len(klines) == 0 and datetime.now().timestamp() < deadline:
            api.wait_update(deadline=deadline)

        if len(klines) == 0:
            raise DataProviderError(f"No data returned for {tq_symbol}")

        df = klines.copy()
        df.rename(columns={
            "open": "open",
            "high": "high",
            "low": "low",
            "close": "close",
            "volume": "volume",
            "open_oi": "open_interest",
            "close_oi": "close_interest",
        }, inplace=True, errors="ignore")

        # datetime 字段处理
        if "datetime" in df.columns:
            df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
            df.set_index("datetime", inplace=True)

        # 按日期过滤
        if start:
            df = df[df.index >= pd.to_datetime(start)]
        if end:
            df = df[df.index <= pd.to_datetime(end)]

        # 选择字段
        if fields:
            available = [c for c in fields if c in df.columns]
            df = df[available]

        return df

    def get_quote(self, symbol: str) -> Dict[str, Any]:
        if not self.is_available():
            raise DataProviderError("TqSdk not available")

        api = self._get_api()
        tq_symbol = self._to_tq_symbol(symbol)
        quote = api.get_quote(tq_symbol)

        deadline = datetime.now().timestamp() + 10
        while quote.datetime == "" and datetime.now().timestamp() < deadline:
            api.wait_update(deadline=deadline)

        return {
            "symbol": tq_symbol,
            "datetime": quote.datetime,
            "last_price": quote.last_price,
            "ask_price1": quote.ask_price1,
            "bid_price1": quote.bid_price1,
            "volume": quote.volume,
            "open_interest": quote.open_interest,
            "price_tick": quote.price_tick,
            "volume_multiple": quote.volume_multiple,
            "instrument_name": quote.instrument_name,
        }

    def get_contract_info(self, symbol: str) -> Dict[str, Any]:
        if not self.is_available():
            raise DataProviderError("TqSdk not available")

        api = self._get_api()
        tq_symbol = self._to_tq_symbol(symbol)
        info = api.query_symbol_info(tq_symbol)
        if info is None or len(info) == 0:
            raise DataProviderError(f"No contract info for {tq_symbol}")
        # 返回第一条记录的字典
        row = info.iloc[0]
        return {k: v for k, v in row.items()}

    def _freq_to_seconds(self, freq: str) -> Optional[int]:
        """将通用频率转换为秒数"""
        mapping = {
            "tick": 0,
            "1min": 60,
            "5min": 300,
            "15min": 900,
            "1h": 3600,
            "1d": 86400,
            "1w": 604800,
        }
        return mapping.get(freq)

    def _estimate_length(self, start: Optional[str], end: Optional[str], freq: str) -> int:
        """根据日期范围估算需要的数据条数"""
        if not start or not end:
            return 1000
        try:
            days = (pd.to_datetime(end) - pd.to_datetime(start)).days
        except Exception:
            return 1000

        if freq == "1d":
            return max(100, min(days + 10, 10000))
        elif freq in ("1min", "5min"):
            # 每日约 4-5 小时交易，240 分钟
            return max(100, min(days * 240 + 100, 10000))
        else:
            return min(days * 100 + 100, 10000)

    def close(self):
        if self._api:
            try:
                self._api.close()
            except Exception:
                pass
            self._api = None
            # tqsdk 内部使用 asyncio，关闭后给事件循环一点时间清理残留任务
            try:
                import asyncio
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    loop.run_until_complete(asyncio.sleep(0.1))
            except Exception:
                pass


class RicequantProvider(DataProvider):
    """米筐 RQData 数据提供者 — 主打股票、期货历史数据"""

    name = "ricequant"

    def __init__(self, username: Optional[str] = None, password: Optional[str] = None):
        self.username = username or os.getenv("RICEQUANT_USERNAME")
        self.password = password or os.getenv("RICEQUANT_PASSWORD")
        self._initialized = False

    def is_available(self) -> bool:
        if not self.username or not self.password:
            return False
        try:
            import rqdatac  # noqa: F401
            return True
        except ImportError:
            return False

    def _ensure_initialized(self):
        """懒加载并初始化 rqdatac"""
        if not self._initialized:
            import rqdatac
            rqdatac.init(self.username, self.password)
            self._initialized = True

    def _to_rq_symbol(self, symbol: str) -> str:
        """
        将通用 symbol 转换为 rqdatac 格式。
        通用格式：SHFE.rb2608 或 rb2608 或 RB2608.SHFE
        rqdatac 期货格式：RB2608
        rqdatac 股票格式：000001.XSHE
        """
        symbol = symbol.strip()
        if "." in symbol:
            parts = symbol.split(".")
            if len(parts) == 2:
                left, right = parts
                right_upper = right.upper()
                left_upper = left.upper()
                # 如果右侧是交易所代码
                if right_upper in ("XSHE", "XSHG", "XHKG", "SHFE", "DCE", "CZCE", "CFFEX", "INE"):
                    # 判断哪一侧是合约代码：数字开头 = 合约代码
                    if left[0].isdigit():
                        # 股票代码或期货代码 + 交易所，如 000001.XSHE / RB2608.SHFE
                        return f"{left_upper}.{right_upper}"
                    else:
                        # tqsdk 格式 EXCHANGE.product，需要去掉交易所后缀
                        return left_upper
                # 如果左侧是交易所代码（全大写字母），右侧是品种+月份
                if left.isalpha() and left_upper in ("SHFE", "DCE", "CZCE", "CFFEX", "INE"):
                    return right_upper
                # 否则未知格式
                return symbol.upper()
        # 无交易所后缀，如 rb2608 / RB2608
        return symbol.upper()

    def get_ohlcv(
        self,
        symbol: str,
        start: Optional[str] = None,
        end: Optional[str] = None,
        freq: str = "1d",
        fields: Optional[List[str]] = None,
    ) -> pd.DataFrame:
        if not self.is_available():
            raise DataProviderError("Ricequant not available: missing credentials or rqdatac package")

        self._ensure_initialized()
        import rqdatac

        rq_symbol = self._to_rq_symbol(symbol)
        rq_freq = self._freq_to_rq(freq)

        df = rqdatac.get_price(
            order_book_ids=rq_symbol,
            start_date=start,
            end_date=end,
            frequency=rq_freq,
            fields=fields,
            expect_df=True,
        )

        if df is None or len(df) == 0:
            raise DataProviderError(f"No data returned for {rq_symbol}")

        # 重命名列以统一
        df.rename(columns={
            "total_turnover": "turnover",
            "num_trades": "num_trades",
        }, inplace=True, errors="ignore")

        return df

    def get_contract_info(self, symbol: str) -> Dict[str, Any]:
        if not self.is_available():
            raise DataProviderError("Ricequant not available")

        self._ensure_initialized()
        import rqdatac

        rq_symbol = self._to_rq_symbol(symbol)
        info = rqdatac.instruments(rq_symbol)
        if info is None or len(info) == 0:
            raise DataProviderError(f"No contract info for {rq_symbol}")
        row = info.iloc[0]
        return {k: v for k, v in row.items()}

    def _freq_to_rq(self, freq: str) -> str:
        """将通用频率转换为 rqdatac 格式"""
        mapping = {
            "tick": "tick",
            "1min": "1m",
            "5min": "5m",
            "15min": "15m",
            "1h": "60m",
            "1d": "1d",
            "1w": "1w",
        }
        return mapping.get(freq, freq)


class DataService:
    """
    统一数据服务入口。
    按配置的 provider 顺序尝试获取数据，返回第一个成功的结果。
    """

    def __init__(self, providers: Optional[List[DataProvider]] = None):
        if providers is not None:
            self.providers = providers
        else:
            self.providers = self._build_default_providers()

    def _build_default_providers(self) -> List[DataProvider]:
        """根据环境变量 DATA_PROVIDERS 构建默认 provider 列表"""
        provider_names = os.getenv("DATA_PROVIDERS", "tqsdk,ricequant").split(",")
        providers = []
        for name in provider_names:
            name = name.strip().lower()
            if name == "tqsdk":
                providers.append(TqSdkProvider())
            elif name == "ricequant":
                providers.append(RicequantProvider())
        return providers

    def _route_providers(self, symbol: str) -> List[DataProvider]:
        """
        根据 symbol 格式智能排序 provider，优先使用更合适的源。
        - KQ.m@... / EXCHANGE.product -> tqsdk 优先（期货实时/主力连续）
        - 股票代码 / 无后缀期货代码 -> ricequant 优先
        """
        symbol = symbol.strip()
        use_tqsdk_first = (
            symbol.startswith("KQ.")
            or ("." in symbol and symbol.split(".")[0].isalpha() and symbol.split(".")[0].isupper())
        )

        tqsdk = None
        rq = None
        for p in self.providers:
            if p.name == "tqsdk":
                tqsdk = p
            elif p.name == "ricequant":
                rq = p

        if use_tqsdk_first and tqsdk:
            return [tqsdk, rq] if rq else [tqsdk]
        if rq:
            return [rq, tqsdk] if tqsdk else [rq]
        return self.providers

    def _try_providers(self, method_name: str, symbol: str, *args, **kwargs):
        """依次尝试每个 provider，返回第一个成功的结果"""
        last_error = None
        for provider in self._route_providers(symbol):
            try:
                if not provider.is_available():
                    continue
                method = getattr(provider, method_name)
                return method(symbol, *args, **kwargs)
            except Exception as e:
                last_error = e
                continue

        provider_names = ", ".join(p.name for p in self.providers)
        raise DataProviderError(
            f"All providers failed ({provider_names}) for {symbol}: {last_error}"
        )

    def get_ohlcv(
        self,
        symbol: str,
        start: Optional[str] = None,
        end: Optional[str] = None,
        freq: str = "1d",
        fields: Optional[List[str]] = None,
    ) -> pd.DataFrame:
        return self._try_providers(
            "get_ohlcv", symbol, start=start, end=end, freq=freq, fields=fields
        )

    def get_quote(self, symbol: str) -> Dict[str, Any]:
        return self._try_providers("get_quote", symbol)

    def get_contract_info(self, symbol: str) -> Dict[str, Any]:
        return self._try_providers("get_contract_info", symbol)

    def health_check(self) -> Dict[str, bool]:
        """检查各 provider 可用性"""
        return {p.name: p.is_available() for p in self.providers}

    def close(self):
        """关闭需要释放资源的 provider"""
        for provider in self.providers:
            if hasattr(provider, "close"):
                provider.close()


# 全局默认实例（懒加载）
_default_data_service: Optional[DataService] = None


def get_data_service() -> DataService:
    """获取默认数据服务实例"""
    global _default_data_service
    if _default_data_service is None:
        _default_data_service = DataService()
    return _default_data_service
