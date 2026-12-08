"""Exercise the real DAG watermark function without installing Airflow in the app."""

import ast
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest


@pytest.fixture
def watermark():
    source = Path(__file__).resolve().parents[1] / "dags/spotify_weekly.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_watermark")
    namespace = {"Any": Any}
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), "exec"), namespace)
    return namespace["_watermark"]


class LocalTime(datetime):
    def in_timezone(self, zone):
        return self.astimezone(ZoneInfo(zone))


def local_time(day):
    return LocalTime.fromisoformat(day).replace(tzinfo=ZoneInfo("Asia/Bangkok"))


def context(run_type="manual", chart_date=""):
    return {
        "params": {"chart_date": chart_date, "chart_type": "weekly_top_songs", "country": "global"},
        "dag_run": SimpleNamespace(run_type=run_type),
        "logical_date": local_time("2026-12-04"),
        "data_interval_end": local_time("2026-11-30"),
        "dag": SimpleNamespace(timezone="Asia/Bangkok"),
    }


@pytest.mark.parametrize("empty", ["", " ", None])
def test_manual_default_uses_trigger_date_not_previous_monday(watermark, empty):
    assert watermark(context(chart_date=empty)).chart_date == "2026-12-03"


def test_scheduled_default_preserves_interval_end(watermark):
    assert watermark(context(run_type="scheduled")).chart_date == "2026-11-26"


@pytest.mark.parametrize("run_type", ["manual", "scheduled"])
def test_explicit_date_still_wins(watermark, run_type):
    assert watermark(context(run_type, "2026-11-19")).chart_date == "2026-11-19"


def test_manual_date_is_converted_to_dag_timezone(watermark):
    values = context()
    values["logical_date"] = LocalTime.fromisoformat("2026-12-03T18:30:00+00:00")
    assert watermark(values).chart_date == "2026-12-03"
