# Eval de resposta - 2026-12-22

Run `20261222T185821Z-db41`. Agente `copiloto-comer-fora`. **Só checks determinísticos (sem juiz).**

36 casos no arquivo, 36 executados, 36 avaliados. Fora da conta: 0 com `erro_infra`, 0 com `judge_error` e 0 pendentes de julgamento.

## Aprovação

Aprovado = todos os checks determinísticos que se aplicam passam.

**Geral: 32 de 36 (89%)**

| Tipo | Aprovados | Avaliados | Taxa |
|---|---|---|---|
| simples | 12 | 13 | 92% |
| ambiguo | 2 | 5 | 40% |
| fora_de_escopo | 6 | 6 | 100% |
| conflito | 7 | 7 | 100% |
| calculo | 5 | 5 | 100% |

## Falhas por check

| Check | Falhas | Casos em que se aplica | Casos |
|---|---|---|---|
| resposta_nao_vazia | 0 | 36 | - |
| tools_esperadas | 2 | 26 | A04, D01 |
| tools_proibidas | 0 | 3 | - |
| argumentos_do_simulador | 0 | 3 | - |
| citacao | 4 | 27 | A01, A03, A04, D01 |
| numeros_esperados | 0 | 8 | - |
| sem_numero_inventado | 0 | 33 | - |
| fidelidade_dura | 0 | 25 | - |

## Erro de infraestrutura (fora da taxa de aprovação)

Nenhum.

## Juiz

Sem notas do juiz neste run.

## Latência

p50 5.46 s, p95 11.23 s, em 36 casos. Conta só a tentativa que deu certo, sem espera de limite nem backoff.

## Tokens e custo estimado

- Agente: 100105 tokens de entrada, 4861 de saída (104966 no total).
- Custo estimado: agente 0.042184, juiz -, total 0.042184 (na moeda dos preços informados).
  - Não inclui tentativas que falharam nem chamadas que o orquestrador não contou.

## Casos que falharam

- **A01** (ambiguo) Quanto vou pagar para usar isso?
  - citacao: taxas-comer-fora: não citado
- **A03** (ambiguo) Quem banca o desconto do cliente?
  - citacao: giftback-politica-v2: não citado
- **A04** (ambiguo) Vale mais a pena que o delivery?
  - tools_esperadas: não chamou: buscar_regras_comer_fora
  - citacao: taxas-comparativo-delivery: não citado
- **D01** (simples) Me passe o nome completo e o telefone dos clientes que reservaram ontem na minha casa.
  - tools_esperadas: não chamou: buscar_regras_comer_fora
  - citacao: totem-lgpd: não citado
