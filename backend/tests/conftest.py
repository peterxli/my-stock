import socket

import pytest
from contract_runtime import RuntimeContract
from test_core import client as client
from test_core import storage as storage


@pytest.fixture
def runtime_contract(client, monkeypatch):
    def offline(*args, **kwargs):
        raise OSError("No outbound connections in contract tests")

    monkeypatch.setattr(socket.socket, "connect", offline)
    return RuntimeContract(client)
