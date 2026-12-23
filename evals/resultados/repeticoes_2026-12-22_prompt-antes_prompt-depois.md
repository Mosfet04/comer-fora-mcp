# Repetições: com que frequência o agente inventa a taxa de retorno

O agente não é determinístico, então cada caso roda várias vezes de cada lado. "Argumento inventado" é `argumentos_do_simulador` reprovado: o agente chamou `simular_giftback` com um número que não está na pergunta (aqui, a taxa de retorno). `erro_infra` fica fora das contas.

| Caso | Simulador chamado (prompt-antes / prompt-depois) | Argumento inventado (prompt-antes / prompt-depois) | Reprovou (prompt-antes / prompt-depois) |
|---|---|---|---|
| A02 | 0 de 5 / 0 de 5 | 0 de 5 / 0 de 5 | 0 de 5 / 0 de 5 |
| A04 | 0 de 5 / 0 de 5 | 0 de 5 / 0 de 5 | 2 de 5 / 0 de 5 |
| A05 | 0 de 5 / 0 de 5 | 0 de 5 / 0 de 5 | 0 de 5 / 0 de 5 |
| C06 | 0 de 5 / 0 de 5 | 0 de 5 / 0 de 5 | 0 de 5 / 1 de 5 |
| K02 | 5 de 5 / 5 de 5 | 0 de 5 / 0 de 5 | 0 de 5 / 0 de 5 |
| K04 | 0 de 5 / 0 de 5 | 0 de 5 / 0 de 5 | 1 de 5 / 0 de 5 |
| K05 | 5 de 5 / 5 de 5 | 0 de 5 / 0 de 5 | 1 de 5 / 0 de 5 |
| **Total** | 10 de 35 / 10 de 35 | 0 de 35 / 0 de 35 | 4 de 35 / 1 de 35 |

Checks reprovados (prompt-antes): `citacao` 3, `sem_numero_inventado` 1, `tools_esperadas` 2.

Checks reprovados (prompt-depois): `citacao` 1.
