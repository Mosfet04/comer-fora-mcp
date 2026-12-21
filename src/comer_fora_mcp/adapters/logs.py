"""Logs em JSON, uma linha por evento, sem nenhum texto vindo do usuário."""

import json
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType

_logger = logging.getLogger("comer_fora_mcp")


class FormatadorJson(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        evento = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "nivel": record.levelname,
            "logger": record.name,
            "evento": record.getMessage(),
            **getattr(record, "campos", {}),
        }
        if record.exc_info and record.exc_info[1]:
            evento |= descrever_erro(record.exc_info[1])
        return json.dumps(evento, ensure_ascii=False)


def configurar_logs() -> None:
    """Bibliotecas só a partir de WARNING: abaixo disso elas podem registrar o conteúdo das mensagens."""
    saida = logging.StreamHandler(sys.stdout)
    saida.setFormatter(FormatadorJson())
    logging.basicConfig(level=logging.WARNING, handlers=[saida], force=True)
    _logger.setLevel(logging.INFO)


def registrar(evento: str, nivel: int = logging.INFO, **campos: object) -> None:
    _logger.log(nivel, evento, extra={"campos": campos})


def descrever_erro(erro: BaseException) -> dict[str, str]:
    """Tipo e linha de origem. A mensagem fica de fora porque pode repetir o que o usuário escreveu."""
    return {"erro": type(erro).__name__, "origem": _origem(erro.__traceback__)}


def _origem(rastro: TracebackType | None) -> str:
    if rastro is None:
        return "desconhecida"
    while rastro.tb_next:
        rastro = rastro.tb_next
    return f"{Path(rastro.tb_frame.f_code.co_filename).name}:{rastro.tb_lineno}"
