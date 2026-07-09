# -*- coding: utf-8 -*-
"""rules 层测试夹具：纯函数直测，不依赖父 conftest 的 DB/HTTP fixture。"""
from __future__ import annotations

import copy

import pytest

from app.services.rules.defaults import DEFAULT_CONFIG
from tests.rules.helpers import make_state


@pytest.fixture
def config() -> dict:
    return copy.deepcopy(DEFAULT_CONFIG)


@pytest.fixture
def base_state() -> dict:
    return make_state()
