"""bolna/sync_agent.py: the name a model is registered under at Bolna.

Bolna finds a custom model by its name and won't change a registered
model's URL, so a name must never be reused for a new address.
"""

from typing import Any

import httpx
import pytest

from bolna import sync_agent

PROD = f"https://{sync_agent.PROD_HOST}"
TUNNEL = "https://quiet-river-fox.trycloudflare.com"


class _Bolna:
    """Bolna's model registry: refuses a name it already has."""

    def __init__(self, models: dict[str, str]) -> None:
        self.models = dict(models)
        self.deleted: list[str] = []

    def post(self, url: str, *, json: dict[str, Any], **_: Any) -> httpx.Response:
        name = json["custom_model_name"]
        if name in self.models:
            return httpx.Response(409, json={"message": "exists"})
        self.models[name] = json["custom_model_url"]
        return httpx.Response(200, json={})

    def get(self, url: str, **_: Any) -> httpx.Response:
        rows = [{"id": f"id-{n}", "model": n, "base_url": u} for n, u in self.models.items()]
        return httpx.Response(200, json={"models": rows})

    def delete(self, url: str, **_: Any) -> httpx.Response:
        self.deleted.append(url.rsplit("/", 1)[1])
        return httpx.Response(200, json={})


@pytest.fixture
def bolna(monkeypatch: pytest.MonkeyPatch):
    def install(models: dict[str, str]) -> _Bolna:
        fake = _Bolna(models)
        for verb in ("post", "get", "delete"):
            monkeypatch.setattr(sync_agent.httpx, verb, getattr(fake, verb))
        return fake

    return install


def test_the_name_carries_the_host() -> None:
    assert sync_agent.model_name(PROD) == "fivo-agent-fivo-api"
    assert sync_agent.model_name(TUNNEL) == "fivo-agent-dev-quiet-river-fox"
    # What the agent is told to use is the same name.
    assert (
        sync_agent.build_agent(PROD, 300, "t")["agent_config"]["tasks"][0]["tools_config"][
            "llm_agent"
        ]["llm_config"]["model"]
        == "fivo-agent-fivo-api"
    )


def test_a_new_server_registers_its_own_name(bolna) -> None:
    # The old server's name is still there, at the old address.
    fake = bolna({"fivo-agent": "https://fivo.onrender.com/api/v1/voice-llm/v1"})
    assert sync_agent.register_model(PROD, {}) == "fivo-agent-fivo-api"
    assert fake.models["fivo-agent-fivo-api"] == f"{PROD}{sync_agent.LLM_PATH}"


def test_registering_again_at_the_same_address_is_fine(bolna) -> None:
    bolna({"fivo-agent-fivo-api": f"{PROD}{sync_agent.LLM_PATH}"})
    assert sync_agent.register_model(PROD, {}) == "fivo-agent-fivo-api"


def test_a_name_that_points_somewhere_else_stops_the_sync(bolna) -> None:
    bolna({"fivo-agent-fivo-api": "https://somewhere-else.example/api/v1/voice-llm/v1"})
    with pytest.raises(RuntimeError, match="somewhere-else.example"):
        sync_agent.register_model(PROD, {})


def test_a_prod_run_clears_prods_old_hosts_only(bolna) -> None:
    fake = bolna(
        {
            "fivo-agent": "https://fivo.onrender.com/x",
            "fivo-agent-fivo-api": f"{PROD}/x",
            "fivo-agent-dev-old-tunnel": "https://old-tunnel.trycloudflare.com/x",
            "someone-elses-model": "https://other.example/x",
        }
    )
    sync_agent.drop_old_models("fivo-agent-fivo-api", {})
    assert fake.deleted == ["id-fivo-agent"]


def test_a_dev_run_clears_old_tunnels_only(bolna) -> None:
    fake = bolna(
        {
            "fivo-agent-fivo-api": f"{PROD}/x",
            "fivo-agent-dev-old-tunnel": "https://old-tunnel.trycloudflare.com/x",
            "fivo-agent-dev-quiet-river-fox": f"{TUNNEL}/x",
        }
    )
    sync_agent.drop_old_models("fivo-agent-dev-quiet-river-fox", {})
    assert fake.deleted == ["id-fivo-agent-dev-old-tunnel"]
