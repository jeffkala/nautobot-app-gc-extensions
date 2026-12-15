"""Shared fakes for dispatcher tests: a Nornir task, its host, a logger and a Nautobot device."""

import logging
from types import SimpleNamespace

import pytest
from nornir.core.exceptions import NornirSubTaskError
from nornir.core.task import Result


class FakeTask:
    """A Nornir task whose `run` calls the sub-task directly and, as Nornir does, wraps its failure."""

    def __init__(self, host):
        self.host = host

    def run(self, task, **kwargs):
        try:
            return [task(self, **kwargs)]
        except Exception as exc:
            raise NornirSubTaskError(task=self, result=Result(host=self.host, failed=True, exception=exc)) from exc


@pytest.fixture
def make_device():
    def _make_device(config_context=None, name="dev1"):
        return SimpleNamespace(name=name, platform="platform", get_config_context=lambda: config_context or {})

    return _make_device


@pytest.fixture
def task():
    host = SimpleNamespace(name="dev1", hostname="192.0.2.1", username="admin", password="pass", platform="p")
    return FakeTask(host)


@pytest.fixture
def logger():
    return logging.getLogger("gc_extensions.tests")
