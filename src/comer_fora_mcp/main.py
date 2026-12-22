"""Ponto de entrada: monta as dependências e sobe o servidor HTTP."""

import signal
import sys

import uvicorn
from pydantic import ValidationError
from starlette.applications import Starlette

from comer_fora_mcp.adapters.kb_loader import carregar_regra_giftback, carregar_secoes
from comer_fora_mcp.adapters.logs import configurar_logs, registrar
from comer_fora_mcp.adapters.metricas import configurar_metricas
from comer_fora_mcp.adapters.server import criar_app, criar_servidor
from comer_fora_mcp.config import Config
from comer_fora_mcp.montagem import ConfiguracaoError, montar_buscador


def montar_app(config: Config) -> Starlette:
    if config.mcp_bearer_token is None:
        raise ConfiguracaoError("defina MCP_BEARER_TOKEN com pelo menos 16 caracteres")
    secoes = carregar_secoes(config.kb_dir)
    buscador = montar_buscador(config, secoes, config.retrieval_mode)
    servidor = criar_servidor(buscador, carregar_regra_giftback(config.kb_dir))
    registrar("servidor_pronto", modo=config.retrieval_mode, secoes=len(secoes))
    return criar_app(servidor, config.mcp_bearer_token.get_secret_value())


def main() -> None:
    configurar_logs()
    try:
        config = Config()
        app = montar_app(config)
    except (ConfiguracaoError, ValidationError) as erro:
        sys.exit(f"Configuração inválida: {erro}")
    registrar("metricas", exportando=configurar_metricas())
    # O uvicorn encerra com calma e depois reemite o SIGTERM, que mataria o processo antes do atexit em que o
    # SDK envia as últimas métricas. Sair por aqui preserva esse envio quando a réplica é desligada.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    uvicorn.run(app, host=config.host, port=config.port, log_config=None, access_log=False)


if __name__ == "__main__":
    main()
