# Nota: o que mudou da v1 para a v2 (caso C06)

22/12/2026. Servidor `comer-fora-mcp` 0.3.0 para 0.3.1. Agente `copiloto-comer-fora` (`gemini-3.5-flash-lite`), mesmo prompt dos dois lados.

## O problema

"O que mudou na política de Giftback da v1 para a v2?" tem quatro respostas: o máximo caiu de 20% para 15%, a validade caiu de 90 para 30 dias, o acúmulo com outros benefícios passou a ser proibido e o percentual só pode mudar uma vez por semana. As duas versões somam 11 seções (6 na v2, 5 na v1), e a busca devolvia as 5 mais parecidas com a pergunta. O agente comparava só o que recebia: falava do percentual e da validade e não dizia que faltava o resto. A resposta era fiel aos trechos e incompleta.

## A mudança

Em `Buscador.buscar`, com `incluir_revogados` e duas versões do mesmo assunto entre os trechos, as seções que faltam das duas vão ao final, a vigente primeiro. Assinatura, descrição e hash das tools não mudaram, e o gate de recuperação deu os mesmos números. A resposta passa de `k` trechos nesse caso.

## Resultado

| | Servidor 0.3.0 | Servidor 0.3.1 |
|---|---|---|
| Seções das duas versões entregues ao agente | 5 de 11 | 11 de 11 |
| Resposta cita o acúmulo e o limite semanal | 0 de 4 | 5 de 5 |
| Checks em código | 4 de 4 | 5 de 5 |
| Nota do juiz em `correcao` | 1 em todas as 4 | 2 na única julgada |

No run completo com o servidor 0.3.1 ([`resposta_2026-12-22_busca-completa.md`](resposta_2026-12-22_busca-completa.md)), o C06 passou nos checks e o juiz primário deu 2, 2 e 2. No run julgado anterior, com o servidor 0.2.0, o caso foi reprovado.

O critério "cita o acúmulo e o limite semanal" é uma busca pelas palavras no texto, não uma nota.

## Limites

- São 4 e 5 repetições. A quinta do servidor 0.3.0 se perdeu num timeout do juiz, e o servidor já tinha sido trocado.
- A cota diária do juiz acabou durante as repetições: só 1 das 5 respostas do servidor 0.3.1 tem nota. Com a do run completo, são duas respostas julgadas, ambas com nota máxima.
- As seções só são completadas se as duas versões aparecerem entre os `k` primeiros trechos e o agente pedir `incluir_revogados`.

Dados: [`servidor-030`](repeticoes_2026-12-22_servidor-030.json) e [`prompt-antes`](repeticoes_2026-12-22_prompt-antes.json) (servidor 0.3.1, prompt v5).
