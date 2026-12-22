"""退役学校不能静默按国开模板生成。"""
from types import SimpleNamespace
import pytest
from src.core.guet_format_policy import is_guet_building_environment_profile


def test_retired_school_is_rejected():
    with pytest.raises(RuntimeError, match="已移除"):
        is_guet_building_environment_profile(SimpleNamespace(school_scope_key="guet"))


def test_current_school_is_unaffected():
    assert is_guet_building_environment_profile(SimpleNamespace(school_scope_key="guokai_guangxi")) is False
