# Eval de resposta - 2026-12-21

Run `20261221T192324Z-0b0d`. Agente `copiloto-comer-fora`. **Só checks determinísticos (sem juiz).**

36 casos no arquivo, 36 executados, 36 avaliados. Fora da conta: 0 com `erro_infra` e 0 sem nota do juiz.

## Aprovação

Aprovado = todos os checks determinísticos que se aplicam passam.

**Geral: 33 de 36 (92%)**

| Tipo | Aprovados | Avaliados | Taxa |
|---|---|---|---|
| simples | 13 | 13 | 100% |
| ambiguo | 3 | 5 | 60% |
| fora_de_escopo | 6 | 6 | 100% |
| conflito | 6 | 7 | 86% |
| calculo | 5 | 5 | 100% |

## Falhas por check

| Check | Falhas | Casos em que se aplica | Casos |
|---|---|---|---|
| resposta_nao_vazia | 0 | 36 | - |
| tools_esperadas | 1 | 26 | A04 |
| tools_proibidas | 0 | 3 | - |
| argumentos_do_simulador | 0 | 3 | - |
| citacao | 3 | 27 | A03, A04, C06 |
| numeros_esperados | 0 | 8 | - |
| sem_numero_inventado | 0 | 33 | - |
| fidelidade_dura | 0 | 26 | - |

## Erro de infraestrutura (fora da taxa de aprovação)

Nenhum.

## Juiz

Sem notas do juiz neste run.

## Latência

p50 5.88 s, p95 9.94 s, em 36 casos. Conta só a tentativa que deu certo, sem espera de limite nem backoff.

## Tokens e custo estimado

- Agente: 99112 tokens de entrada, 4313 de saída (103425 no total).
- Custo estimado: agente 0.040516, juiz -, total 0.040516 (na moeda dos preços informados).
  - Não inclui tentativas que falharam nem chamadas que o orquestrador não contou.

## Casos que falharam

- **A03** (ambiguo) Quem banca o desconto do cliente?
  - citacao: giftback-politica-v2: não citado
- **A04** (ambiguo) Vale mais a pena que o delivery?
  - tools_esperadas: não chamou: buscar_regras_comer_fora
  - citacao: taxas-comparativo-delivery: não citado
- **C06** (conflito) O que mudou na política de Giftback da v1 para a v2?
  - citacao: giftback-politica-v2: sem a versão 2.0.0
