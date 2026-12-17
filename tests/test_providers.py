"""Proveedor de Claude: la petición que se envía y cómo se lee la respuesta."""

from types import SimpleNamespace

import pytest

from app.config import get_settings
from llm.providers import ClaudeProvider, cloud_provider
from rag.answer import LLMAnswer

VALID = '{"answer": "Purgar el circuito.", "citations": ["td-condens-24:E10"], "confidence": "alta"}'


class FakeMessages:
    """Sustituye a client.messages (≈ vi.fn()): guarda la petición y devuelve una respuesta fija."""

    def __init__(self, stop_reason: str, text: str):
        self.kwargs = None
        self._resp = SimpleNamespace(
            stop_reason=stop_reason,
            content=[SimpleNamespace(type="thinking", thinking=""),
                     SimpleNamespace(type="text", text=text)],
            usage=SimpleNamespace(input_tokens=1200, output_tokens=80),
        )

    def create(self, **kwargs):
        self.kwargs = kwargs
        return self._resp


def _provider(stop_reason: str, text: str = VALID) -> tuple[ClaudeProvider, FakeMessages]:
    p = ClaudeProvider("claude-test", api_key="sk-test")
    fake = FakeMessages(stop_reason, text)
    p._client = SimpleNamespace(messages=fake)
    return p, fake


def test_devuelve_el_texto_y_los_tokens():
    p, _ = _provider("end_turn")
    c = p.complete_json("sistema", [{"role": "user", "content": "hola"}], LLMAnswer)
    assert c.text == VALID and c.model == "cloud:claude-test"
    assert (c.input_tokens, c.output_tokens) == (1200, 80)


def test_peticion_sin_temperature_con_effort_bajo_y_schema():
    p, fake = _provider("end_turn")
    p.complete_json("sistema", [{"role": "user", "content": "hola"}], LLMAnswer)
    kw = fake.kwargs
    assert "temperature" not in kw
    assert kw["system"] == "sistema"
    assert kw["output_config"]["effort"] == "low"
    schema = kw["output_config"]["format"]["schema"]
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"answer", "citations", "confidence"}


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens"])
def test_rechazo_o_corte_devuelve_texto_vacio(stop_reason):
    p, _ = _provider(stop_reason)
    assert p.complete_json("s", [{"role": "user", "content": "x"}], LLMAnswer).text == ""


@pytest.mark.cloud
def test_claude_real_devuelve_json_valido():
    if get_settings().anthropic_api_key is None:
        pytest.skip("Sin ANTHROPIC_API_KEY")
    c = cloud_provider().complete_json(
        "Respondes en JSON. Cita el id del fragmento que uses.",
        [{"role": "user", "content": '<fragmento id="f1">E10: falta de presión. Rellenar '
                                     'el circuito a 1,5 bar.</fragmento>\n\nPregunta: ¿qué es E10?'}],
        LLMAnswer,
    )
    parsed = LLMAnswer.model_validate_json(c.text)
    assert "f1" in parsed.citations
    assert c.model.startswith("cloud:") and c.output_tokens
