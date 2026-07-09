"""Declarative Base + 跨方言类型助手。

- JSONB：PG 用 JSONB，sqlite 测试回落 JSON（data-model §1.1）。
- BIGSERIAL：PG 用 BIGINT Identity；sqlite 回落 INTEGER（rowid 自增）。
- 枚举：SAEnum 默认存 `.name`；本项目 Python 枚举成员名=值=PG 值全大写恒等（data-model §1.3）。
"""
from __future__ import annotations

import enum

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import DeclarativeBase

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = sa.MetaData(naming_convention=NAMING_CONVENTION)


def JSONB() -> sa.types.TypeEngine:
    """JSONB（PG）/ JSON（sqlite 测试）变体类型。"""
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def BigSerial() -> sa.types.TypeEngine:
    """BIGSERIAL 主键列类型：PG BIGINT / sqlite INTEGER（保 rowid 自增）。"""
    return sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def PgEnum(py_enum: type[enum.Enum], name: str) -> sa.Enum:
    """PG 枚举列：类型名 = <字段>_enum；存 .name（与 .value、PG 值三者恒等全大写）。"""
    return sa.Enum(
        py_enum,
        name=name,
        native_enum=True,
        create_constraint=False,
        validate_strings=True,
    )
