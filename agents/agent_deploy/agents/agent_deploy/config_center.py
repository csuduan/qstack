"""
数据库配置中心

基于 SQLAlchemy，默认使用 SQLite，生产可切换为 PostgreSQL。
功能：
- 参数版本管理
- 原子切换
- 秒级回滚
- 变更日志
- 监听变更（Watch 机制使用轮询实现）
"""

import json
import os
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text, create_engine, desc, select
from sqlalchemy.orm import declarative_base, sessionmaker

Base = declarative_base()


class StrategyConfig(Base):
    """策略当前生效配置"""

    __tablename__ = "strategy_configs"

    strategy_id = Column(String(128), primary_key=True)
    version_id = Column(Integer, ForeignKey("config_versions.id"), nullable=False)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)


class ConfigVersion(Base):
    """策略参数版本"""

    __tablename__ = "config_versions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    strategy_id = Column(String(128), nullable=False, index=True)
    params = Column(Text, nullable=False)  # JSON
    changed_by = Column(String(128), default="agent_deploy")
    change_reason = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.now)

    __table_args__ = (Index("ix_config_versions_strategy_created", "strategy_id", "created_at"),)


class ConfigChangeLog(Base):
    """配置变更日志"""

    __tablename__ = "config_change_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    strategy_id = Column(String(128), nullable=False, index=True)
    version_id = Column(Integer, nullable=False)
    old_params = Column(Text, nullable=True)
    new_params = Column(Text, nullable=False)
    changed_by = Column(String(128), default="agent_deploy")
    change_reason = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.now)


@dataclass
class ConfigEntry:
    """配置条目（对外接口）"""

    strategy_id: str
    params: dict[str, Any]
    version_id: int
    created_at: datetime
    changed_by: str
    change_reason: str


class ConfigCenter:
    """数据库配置中心"""

    def __init__(self, db_url: str | None = None):
        self.db_url = db_url or os.getenv("QSTACK_CONFIG_DB_URL", "sqlite:///opt/dev/qstack/artifacts/config_center.db")
        self.engine = create_engine(self.db_url, future=True)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)

    def set_config(
        self,
        strategy_id: str,
        params: dict[str, Any],
        changed_by: str = "agent_deploy",
        change_reason: str = "",
    ) -> ConfigEntry:
        """原子写入新版本并切换当前生效版本"""
        with self.Session() as session:
            # 1. 创建新版本
            version = ConfigVersion(
                strategy_id=strategy_id,
                params=json.dumps(params, ensure_ascii=False, sort_keys=True),
                changed_by=changed_by,
                change_reason=change_reason,
            )
            session.add(version)
            session.flush()  # 获取 version.id

            # 2. 查询旧版本用于日志
            current = session.get(StrategyConfig, strategy_id)
            old_params = None
            if current:
                old_version = session.get(ConfigVersion, current.version_id)
                if old_version:
                    old_params = old_version.params

            # 3. 原子切换当前生效版本（INSERT or UPDATE）
            if current:
                current.version_id = version.id
                current.updated_at = datetime.now()
            else:
                current = StrategyConfig(
                    strategy_id=strategy_id,
                    version_id=version.id,
                )
                session.add(current)

            # 4. 记录变更日志
            log = ConfigChangeLog(
                strategy_id=strategy_id,
                version_id=version.id,
                old_params=old_params,
                new_params=version.params,
                changed_by=changed_by,
                change_reason=change_reason,
            )
            session.add(log)

            session.commit()

            return ConfigEntry(
                strategy_id=strategy_id,
                params=params,
                version_id=version.id,
                created_at=version.created_at,
                changed_by=changed_by,
                change_reason=change_reason,
            )

    def get_config(self, strategy_id: str) -> ConfigEntry | None:
        """获取当前生效配置"""
        with self.Session() as session:
            current = session.get(StrategyConfig, strategy_id)
            if not current:
                return None

            version = session.get(ConfigVersion, current.version_id)
            if not version:
                return None

            return ConfigEntry(
                strategy_id=strategy_id,
                params=json.loads(version.params),
                version_id=version.id,
                created_at=version.created_at,
                changed_by=version.changed_by,
                change_reason=version.change_reason,
            )

    def rollback(self, strategy_id: str, target_version_id: int | None = None) -> ConfigEntry | None:
        """回滚到指定版本；未指定则回滚到上一个版本"""
        with self.Session() as session:
            current = session.get(StrategyConfig, strategy_id)
            if not current:
                return None

            if target_version_id is None:
                # 找当前版本的上一个版本
                prev = session.execute(
                    select(ConfigVersion)
                    .where(ConfigVersion.strategy_id == strategy_id)
                    .where(ConfigVersion.id < current.version_id)
                    .order_by(desc(ConfigVersion.id))
                    .limit(1)
                ).scalar_one_or_none()
                if not prev:
                    return None
                target_version_id = prev.id

            target = session.get(ConfigVersion, target_version_id)
            if not target:
                return None

            # 原子切换
            current.version_id = target.id
            current.updated_at = datetime.now()

            log = ConfigChangeLog(
                strategy_id=strategy_id,
                version_id=target.id,
                old_params=None,
                new_params=target.params,
                changed_by="agent_deploy",
                change_reason="rollback",
            )
            session.add(log)
            session.commit()

            return ConfigEntry(
                strategy_id=strategy_id,
                params=json.loads(target.params),
                version_id=target.id,
                created_at=target.created_at,
                changed_by=target.changed_by,
                change_reason="rollback: " + target.change_reason,
            )

    def list_versions(self, strategy_id: str, limit: int = 20) -> list[ConfigEntry]:
        """列出策略的历史版本"""
        with self.Session() as session:
            versions = (
                session.execute(
                    select(ConfigVersion)
                    .where(ConfigVersion.strategy_id == strategy_id)
                    .order_by(desc(ConfigVersion.id))
                    .limit(limit)
                )
                .scalars()
                .all()
            )

            return [
                ConfigEntry(
                    strategy_id=v.strategy_id,
                    params=json.loads(v.params),
                    version_id=v.id,
                    created_at=v.created_at,
                    changed_by=v.changed_by,
                    change_reason=v.change_reason,
                )
                for v in versions
            ]

    def list_changes(self, strategy_id: str, limit: int = 50) -> list[dict[str, Any]]:
        """列出变更日志"""
        with self.Session() as session:
            logs = (
                session.execute(
                    select(ConfigChangeLog)
                    .where(ConfigChangeLog.strategy_id == strategy_id)
                    .order_by(desc(ConfigChangeLog.id))
                    .limit(limit)
                )
                .scalars()
                .all()
            )

            return [
                {
                    "id": log.id,
                    "version_id": log.version_id,
                    "old_params": json.loads(log.old_params) if log.old_params else None,
                    "new_params": json.loads(log.new_params),
                    "changed_by": log.changed_by,
                    "change_reason": log.change_reason,
                    "created_at": log.created_at.isoformat(),
                }
                for log in logs
            ]

    def watch(self, strategy_id: str, last_version_id: int, timeout: float = 5.0) -> ConfigEntry | None:
        """模拟 Watch 机制：轮询直到版本变化或超时"""
        import time

        start = time.time()
        while time.time() - start < timeout:
            current = self.get_config(strategy_id)
            if current and current.version_id != last_version_id:
                return current
            time.sleep(0.5)
        return None

    def close(self):
        self.engine.dispose()
