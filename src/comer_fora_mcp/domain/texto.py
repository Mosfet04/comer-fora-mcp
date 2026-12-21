"""Normalização de texto em português para a busca lexical."""

import re
import unicodedata

PALAVRA = re.compile(r"[a-z0-9]+")
NO_SHOW = re.compile(r"\bno[- ]show")
_VAZIAS = """
a ao aos as com como da das de do dos e ela ele em entre essa esse esta este eu foi ha isso ja lhe mais mas me
meu meus minha minhas muito na nao nas no nos o os ou para pela pelo por pra qual quais quando que quem se sem
ser seu seus so sua suas tem tenho um uma voce
"""
VAZIAS = frozenset(_VAZIAS.split())


def tokenizar(texto: str) -> list[str]:
    """Palavras sem acento, sem vazias e sem o ``s`` do plural."""
    sem_acento = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    # "no-show" e "no show" viram o mesmo termo; sem isso, "no" seria descartado como palavra vazia.
    sem_acento = NO_SHOW.sub("noshow", sem_acento)
    palavras = (p for p in PALAVRA.findall(sem_acento) if p not in VAZIAS)
    return [p[:-1] if len(p) > 3 and p.endswith("s") else p for p in palavras]
