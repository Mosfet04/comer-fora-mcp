# Fixtures do orquestrador

Corpos de `POST /agents/copiloto-comer-fora/runs` (`stream=false`), no formato que `evals/resposta/parser.py` lê.

## Gravadas de chamadas reais (21/12/2026, agente com gemini-3.5-flash-lite)

- `run_real_c01.json`: busca de regras (C01).
- `run_real_k01.json`: simulação de Giftback (K01).
- `run_real_k05.json`: simulação recusada pelo servidor MCP, com 18% acima do teto, e busca de regras (K05).

Foram passadas por `sanitizar_corpo` (lista de permissão): ficam o texto, as tools (nome, argumentos, resultado) e as métricas de tokens e duração. Ficam de fora `messages` (traz o prompt do sistema), `input`, `session_state`, `metadata`, modelo, ids de agente, de sessão e de usuário. `run_id` vira `run-fixture`. Nenhum segredo e nenhum host do orquestrador. Para gravar outra, use `sanitizar_corpo` e confira o arquivo antes de versionar.

O que as gravadas ensinaram, e os testes agora cobrem:
- `tool_name` vem com prefixo do orquestrador (`comer_fora__simular_giftback`).
- O erro de tool vem como `Erro na tool MCP comer_fora/<tool>: <texto>` e `tool_call_error` não é marcado.

## Sintéticas (geradas com o serializador do agno 3.1.12, valores inventados)

- `run_erro_provedor.json`: `status: "ERROR"` do provedor (sobrecarga). Não dá para provocar sob demanda.
- `run_conflito_giftback.json`, `run_simulacao.json`, `run_acima_do_teto.json`: primeiras fixtures, anteriores às gravadas. Os nomes de tool não têm prefixo e o erro usa o texto do agno puro (`Error from MCP tool`), que o parser também aceita.

As sintéticas trazem `messages`, `session_state` e `model` com valores falsos (`SYSTEM-PROMPT-SINTETICO`, `modelo-sintetico`) de propósito: provam que o parser e o `sanitizar_corpo` os ignoram. Nenhum é conteúdo real.
