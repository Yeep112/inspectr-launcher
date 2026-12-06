"""Shared by the tests: the repo root, tools/release.json and the launcher module itself.
The launcher keeps its settings and log in a data folder; the tests point it at a temporary one."""
import importlib.util
import json
import os
import pathlib
import sys
import tempfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "tools" / "release.json").read_text(encoding="utf-8"))

os.environ[CONFIG["data_dir_env"]] = tempfile.mkdtemp(prefix="launcher_test_data_")
sys.path.insert(0, str(ROOT / "tools"))


def _load_launcher():
    path = ROOT / CONFIG["version_file"]
    spec = importlib.util.spec_from_file_location("launcher_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


LAUNCHER = _load_launcher()


@pytest.fixture
def launcher():
    return LAUNCHER


@pytest.fixture
def config():
    return CONFIG


@pytest.fixture
def root():
    return ROOT
