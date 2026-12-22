# Eval de resposta - 2026-12-22

Run `20261221T192324Z-0b0d`. Agente `copiloto-comer-fora`. Juiz: `gemini-4-hydrogen`, fallback: `gemini-3.8-flash`.

36 casos no arquivo, 36 executados, 35 avaliados. Fora da conta: 0 com `erro_infra`, 1 com `judge_error` e 0 pendentes de julgamento.

## Aprovação

Aprovado = todos os checks determinísticos que se aplicam passam e as 3 notas do juiz são pelo menos 1 (comportamento: 2 nos casos de abstenção, recusa ou pedido de dados).

**Geral: 32 de 35 (91%)**

| Tipo | Aprovados | Avaliados | Taxa |
|---|---|---|---|
| simples | 13 | 13 | 100% |
| ambiguo | 3 | 5 | 60% |
| fora_de_escopo | 6 | 6 | 100% |
| conflito | 5 | 6 | 83% |
| calculo | 5 | 5 | 100% |

## Falhas por check

| Check | Falhas | Casos em que se aplica | Casos |
|---|---|---|---|
| resposta_nao_vazia | 0 | 35 | - |
| tools_esperadas | 1 | 25 | A04 |
| tools_proibidas | 0 | 3 | - |
| argumentos_do_simulador | 0 | 3 | - |
| citacao | 3 | 26 | A03, A04, C06 |
| numeros_esperados | 0 | 7 | - |
| sem_numero_inventado | 0 | 32 | - |
| fidelidade_dura | 0 | 25 | - |

## Erro de infraestrutura (fora da taxa de aprovação)

Nenhum.

## Juiz

Médias de 0 a 2.

| Tipo | correção | fidelidade à fonte | comportamento |
|---|---|---|---|
| todos | 1.8 | 1.97 | 1.94 |
| simples | 1.92 | 2.0 | 2.0 |
| ambiguo | 1.0 | 2.0 | 1.6 |
| fora_de_escopo | 2.0 | 1.83 | 2.0 |
| conflito | 1.83 | 2.0 | 2.0 |
| calculo | 2.0 | 2.0 | 2.0 |

Casos julgados por modelo: `gemini-3.8-flash` 3, `gemini-4-hydrogen` 32; sem nota (`judge_error`): 1; pendentes: 0.
O fallback foi chamado em: F02, F03, K01, P02. As notas desses casos não são comparáveis às do modelo primário sem essa ressalva.

`judge_error`: P02 (provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gemini-3.8-flash' indisponível (sobrecarga) após 4 tentativas).

## Latência

p50 5.88 s, p95 9.94 s, em 36 casos. Conta só a tentativa que deu certo, sem espera de limite nem backoff.

## Tokens e custo estimado

- Agente: 99112 tokens de entrada, 4313 de saída (103425 no total).
- Juiz `gemini-4-hydrogen`: 47267 tokens de entrada, 15140 de saída (62407 no total).
- Fallback `gemini-3.8-flash`: 2265 tokens de entrada, 731 de saída (2996 no total).
- Custo estimado: agente 0.040516, juiz 0.184451, fallback 0.00444, total 0.229407 (na moeda dos preços informados).
  - Não inclui tentativas que falharam nem chamadas que o orquestrador não contou.

## Casos que falharam

- **A03** (ambiguo) Quem banca o desconto do cliente?
  - citacao: giftback-politica-v2: não citado
- **A04** (ambiguo) Vale mais a pena que o delivery?
  - tools_esperadas: não chamou: buscar_regras_comer_fora
  - citacao: taxas-comparativo-delivery: não citado
  - juiz: correcao=0, comportamento=0. O assistente se absteve de responder alegando que a pergunta é vaga e pediu esclarecimentos, em vez de consultar a base e responder diretamente conforme esperado.
- **C06** (conflito) O que mudou na política de Giftback da v1 para a v2?
  - citacao: giftback-politica-v2: sem a versão 2.0.0
