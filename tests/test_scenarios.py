import copy
import socket

import pytest

from .scenarios import DIRECTORY, Invalid, Scenario, document, validate


def cases():
    for path in sorted(DIRECTORY.glob("*.yaml")):
        data = document(path)
        for name, params in data.get("cases", {"default": {}}).items():
            yield pytest.param(data, params, id=path.stem + "-" + name)


@pytest.mark.parametrize("data,params", list(cases()))
def test_replay_twice(tmp_path, monkeypatch, data, params):
    def deny(*args, **kwargs):
        pytest.fail("A deterministic test tried to connect to a network")

    monkeypatch.setattr(socket.socket, "connect", deny)
    traces = [Scenario(tmp_path / name, data, params).play() for name in ("run1", "run2")]
    assert traces[0] == traces[1]


def test_wrong_outcome_fails(tmp_path):
    data = document(DIRECTORY / "gateway-restart.yaml")
    data["steps"][1]["count"] = 0
    data["steps"][1].pop("as")
    data["steps"] = data["steps"][:2]
    with pytest.raises(AssertionError, match="expected 0 matches, got 1"):
        Scenario(tmp_path, data, {}).play()


def test_rejects_bad_bindings_and_time():
    data = document(DIRECTORY / "gateway-restart.yaml")
    for pos, value in [
        (0, {"at": 99}),
        (1, {"as": "case"}),
        (1, {"match": {"bogus": 1}}),
        (1, {"match": {"session": "$unknown.session"}}),
        (0, {"send": "shell.exec"}),
    ]:
        case = copy.deepcopy(data)
        case["steps"][pos].update(value)
        with pytest.raises(Invalid):
            validate(case, {})
