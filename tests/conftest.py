"""Shared by the tests: the repo root, tools/release.json and the launcher module itself.
The launcher keeps its settings and log in a data folder; the tests point it at a temporary one."""
import importlib.util
import json
import os
import pathlib
import shutil
import sys
import tempfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "tools" / "release.json").read_text(encoding="utf-8"))

DATA_DIR = tempfile.mkdtemp(prefix="launcher_test_data_")
os.environ[CONFIG["data_dir_env"]] = DATA_DIR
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


def pytest_sessionfinish(session, exitstatus):
    """Test data is temporary: remove the data folder once the run ends, passed or not."""
    shutil.rmtree(DATA_DIR, ignore_errors=True)
    # pytest keeps the last runs' tmp_path folders by default; this repo's rule: temporary test data is deleted
    factory = getattr(session.config, "_tmp_path_factory", None)
    basetemp = getattr(factory, "_basetemp", None) if factory is not None else None
    if basetemp is not None:
        shutil.rmtree(str(basetemp), ignore_errors=True)
