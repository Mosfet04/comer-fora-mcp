"""Configuração do eval de resposta, lida do ambiente e do ``.env``. Segredos são ``SecretStr``."""

import re
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AGENTE = "copiloto-comer-fora"
_LOCAL = {"localhost", "127.0.0.1", "::1"}
_SEGREDO = re.compile(r"Bearer\s+\S+|AIza[0-9A-Za-z_-]{20,}|sk-[0-9A-Za-z_-]{16,}", re.IGNORECASE)


class ConfigEval(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_ignore_empty=True, extra="ignore", hide_input_in_errors=True
    )

    orq_base_url: str | None = None
    orq_run_key: SecretStr | None = None
    judge_model: str | None = None
    # Julga o caso quando o primário esgota os retries de 429, 503 ou timeout. Vazio: sem fallback.
    judge_fallback_model: str | None = None
    gemini_api_key: SecretStr | None = None
    eval_rpm: float = Field(default=5, gt=0, le=60)
    # O user_id enviado ao orquestrador é "<prefixo>-<run_id>": um usuário novo a cada run.
    eval_user_id_prefixo: str = Field(default="eval-runner", min_length=1)
    eval_timeout_s: float = Field(default=180, ge=30)
    eval_backoff_base_s: float = Field(default=10, ge=0)
    # Preço por 1 milhão de tokens, na moeda que você preferir. Sem preço, o relatório mostra só os tokens.
    preco_agente_entrada_1m: float | None = Field(default=None, ge=0)
    preco_agente_saida_1m: float | None = Field(default=None, ge=0)
    preco_juiz_entrada_1m: float | None = Field(default=None, ge=0)
    preco_juiz_saida_1m: float | None = Field(default=None, ge=0)
    preco_juiz_fallback_entrada_1m: float | None = Field(default=None, ge=0)
    preco_juiz_fallback_saida_1m: float | None = Field(default=None, ge=0)

    @field_validator("orq_base_url")
    @classmethod
    def _url_segura(cls, valor: str | None) -> str | None:
        """A chave vai em Authorization: só HTTPS, ou HTTP no próprio computador."""
        if valor is None:
            return None
        partes = urlsplit(valor)
        if partes.scheme == "https" and partes.hostname:
            return valor.rstrip("/")
        if partes.scheme == "http" and partes.hostname in _LOCAL:
            return valor.rstrip("/")
        raise ValueError("ORQ_BASE_URL deve ser https:// (http:// só para localhost)")

    def segredos(self) -> list[str]:
        """Valores que nunca podem aparecer em log, checkpoint ou relatório."""
        candidatos = (self.orq_run_key, self.gemini_api_key)
        return [c.get_secret_value() for c in candidatos if c is not None and c.get_secret_value()]


def redigir(texto: str, segredos: list[str], limite: int = 200) -> str:
    """Trecho curto e sem segredo de um texto de erro de terceiros, seguro para o checkpoint."""
    for segredo in segredos:
        texto = texto.replace(segredo, "[segredo]")
    return _SEGREDO.sub("[segredo]", texto)[:limite]
