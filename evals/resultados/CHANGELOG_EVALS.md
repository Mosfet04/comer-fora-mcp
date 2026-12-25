# O que mudou por causa dos evals

Cada entrada liga uma medição a uma mudança. Os números vêm dos relatórios desta pasta, que são a fonte. Todas as datas são de 21/12/2026, exceto onde indicado. O agente não é determinístico: com 5 repetições, uma diferença de 1 ou 2 casos não é evidência.

## 1. Check `argumentos_do_simulador` (eval)

**Medição.** No smoke, o agente chamou `simular_giftback` no K05 com `taxa_retorno_estimada = 0,2`, que a pergunta não traz.
**Mudança.** Novo check: todo argumento numérico passado ao simulador precisa estar escrito na pergunta. Os números que o agente repete das descrições dos parâmetros ("0.10 é 10%") passaram a ser aceitos no `sem_numero_inventado`, porque o check lê essas descrições do schema MCP (caso K04).
**Limite.** O check roda no eval, não em produção.

## 2. Linha no prompt do agente (configuração v2 → v3)

**Medição.** 5 repetições por lado, só checks em código ([`repeticoes_2026-12-21_antes_depois.md`](repeticoes_2026-12-21_antes_depois.md)):

| Caso | Taxa inventada, prompt original | Taxa inventada, prompt novo |
|---|---|---|
| K02 | 5 de 5 | 5 de 5 |
| K05 | 4 de 5 | 1 de 5 |

**Mudança.** Uma linha a mais no prompt: nunca assumir a taxa de retorno, o ticket médio nem as reservas; pedir ao usuário. Resolveu o K05 em parte e não mexeu no K02.
**Falso alarme.** No run completo, o total caiu de 33 para 31 de 36 (S11 e A04). O S11 não falhou em nenhuma das 5 repetições dos dois lados. O A04 falha em 12 de 20 execuções com o prompt original e em 14 de 20 com o novo (Fisher p = 0,74): é instável por si e anterior à mudança. Detalhe: [`mudanca_prompt_taxa_de_retorno.md`](mudanca_prompt_taxa_de_retorno.md).

## 3. Taxa de retorno opcional no contrato da tool (servidor 0.1.0 → 0.2.0)

**Medição.** O K02 não traz a taxa, e a tool a exigia: o agente tinha que inventá-la para chamar o simulador, e o prompt não resolvia. 5 repetições ([`repeticoes_2026-12-21_contrato-antes_contrato-depois.md`](repeticoes_2026-12-21_contrato-antes_contrato-depois.md)):

| Caso | Taxa inventada, contrato 0.1.0 | Taxa inventada, contrato 0.2.0 | Simulador chamado, 0.1.0 → 0.2.0 |
|---|---|---|---|
| K02 | 5 de 5 | 0 de 5 | 5 de 5 → 5 de 5 |
| K05 | 1 de 5 | 0 de 5 | 1 de 5 → 5 de 5 |

**Mudança.** `simular_giftback` aceita a chamada sem a taxa: devolve o custo e a taxa de equilíbrio, deixa a receita e o líquido nulos e lista `taxa_retorno_estimada` em `faltando`. O hash fixado no orquestrador do `simular_giftback` mudou de `a6e4ac6b00d2…` para `414aa4cf6341…`; o do `buscar_regras_comer_fora` ficou em `2c9c2c07b0cf…`. O caso K02 passou a esperar a chamada do simulador e o pedido da taxa.
**Limites.** O contrato deixou de exigir a taxa, mas não impede o agente de inventar uma. O resultado foi 0 de 5, com intervalo de confiança de 95% de 0% a 43% (Wilson), e só o eval pega uma invenção (`argumentos_do_simulador`). Se a resposta final pede a taxa só foi avaliado pelo juiz num run: K02 e K05 receberam 2, 2 e 2. Detalhe: [`mudanca_contrato_taxa_de_retorno.md`](mudanca_contrato_taxa_de_retorno.md).

## 4. Números e argumentos por código; juiz só para tom e completude

**Medição.** Numa chamada de juiz sobre uma resposta real do K05, com a taxa inventada, o juiz deu 2, 2 e 2 (a nota máxima). A rubrica olha o que a resposta afirma, e a taxa inventada estava no argumento da tool ([`juiz_taxa_inventada_K05.md`](juiz_taxa_inventada_K05.md)). É um caso, não uma estatística.
**Mudança.** O que o código consegue conferir (números, argumentos de tool, citação, tools chamadas) é conferido por código. O juiz fica com tom e completude.

## 5. Juiz com modelo reserva

**Medição.** No dia, o provedor devolveu 503 e 429 em boa parte das chamadas do juiz, e os quatro relatórios completos de resposta do dia ficaram sem nota de juiz.
**Mudança.** `JUDGE_FALLBACK_MODEL`: só depois de esgotar os retries de 429, 503 ou timeout no primário, o mesmo caso é julgado pelo reserva. O modelo que julgou cada caso fica registrado (`judge_model_used`), e se o reserva também falhar o caso fica `judge_error`, nunca misturado em silêncio. O relatório e o [`RESUMO.md`](RESUMO.md) dizem quantos casos cada modelo julgou e quantos ficaram sem nota. Aprovação final e médias do juiz são calculadas só sobre os casos julgados, e os casos sem julgamento aparecem ao lado da nota.
**Resultado.** O run `20261221T192324Z-0b0d` teve duas passadas do juiz sobre as mesmas respostas: 20 de 36 julgados em 21/12 ([`resposta_2026-12-21_contrato-depois.md`](resposta_2026-12-21_contrato-depois.md)) e 35 de 36 em 22/12 ([`resposta_2026-12-22_contrato-depois.md`](resposta_2026-12-22_contrato-depois.md), que substitui o anterior). O P02 ficou sem julgamento, e não há terceira passada.

## 6. Gate de recuperação na CI

**Medição.** Hit@3, MRR e "vigente acima do revogado" da recuperação em bm25 e hybrid, em [`retrieval_2026-12-21.json`](retrieval_2026-12-21.json).
**Mudança.** `evals/limiares.yaml` guarda o último resultado e a folga de cada métrica, e o job `gate-da-base` falha se uma métrica cair abaixo do piso. Para provar que ele reprova, o PR #1 desligou de propósito a regra "vigente na frente do revogado": o gate falhou com vigente acima do revogado em 0,20 no bm25 (piso 1,00) e o PR foi fechado sem merge.

## 7. Busca devolve as duas versões completas (servidor 0.3.0 → 0.3.1)

**Medição.** No C06, a busca entregava 5 das 11 seções das duas versões, e a resposta omitia o acúmulo e o limite semanal em 4 de 4 repetições de 22/12.
**Mudança.** Com `incluir_revogados` e duas versões do mesmo assunto no resultado, as seções que faltam vão ao final. Os hashes das tools e os números do gate não mudaram. Com as 11 seções, a resposta citou os dois pontos em 5 de 5.
**Run completo com o juiz** (`20261222T185821Z-db41`, [`resposta_2026-12-22_busca-completa.md`](resposta_2026-12-22_busca-completa.md)): aprovação atual de 31 de 36 e estrita de 27 de 36; o C06 recebeu 2, 2 e 2. O run julgado anterior deu 32 de 35 e 28 de 35, com o P02 sem nota. Com um run de cada lado, a diferença geral não é evidência de melhora nem de piora.
**Terceiro juiz.** O C02 ficou sem nota porque o primário e o reserva falharam por sobrecarga. Só ele foi julgado pelo `gemini-helium`, trocando `JUDGE_FALLBACK_MODEL` naquela execução; a configuração padrão não mudou. No relatório, os tokens e o custo desse caso (2.500 tokens) estão somados na linha do reserva, com o preço dele. Detalhe: [`comparacao_v1_v2_C06.md`](comparacao_v1_v2_C06.md).

## 8. "Buscar antes de perguntar" no prompt: testada e revertida (configuração v6)

**Medição.** 5 repetições por lado. O A04 foi de 3 para 5 de 5 nos checks. O A02, que pedia esclarecimento em 5 de 5, passou a presumir o assunto em 3 de 5.
**Decisão.** Prompt revertido (v7, igual à v5). Os checks em código não viam a piora, porque pedir esclarecimento só é avaliado pelo juiz: as repetições ganharam a opção `--juiz`. Detalhe: [`mudanca_prompt_buscar_antes_de_perguntar.md`](mudanca_prompt_buscar_antes_de_perguntar.md).

## 9. Tom consultivo no prompt: testado e descartado (configuração v10)

**Medição.** 23/12/2026, com o `gemini-3.5-flash-lite`. Os checks foram de 32 para 33 de 36, mas o A02 deixou de pedir esclarecimento em 5 de 5 repetições e o D01 foi de 2 para 0 de 5.
**Decisão.** Descartado. Detalhe: [`mudanca_prompt_tom_consultivo.md`](mudanca_prompt_tom_consultivo.md).

## 10. Modelo do agente: `gemini-3.5-flash-lite` para `gemini-4-hydrogen` (configuração v11)

**Medição.** 23/12/2026, mesmo prompt. Checks em 36 de 36 casos (antes, 32) e em 45 de 45 repetições (antes, 38). Aprovação estrita de 34 de 36 (antes, 29), com notas de um avaliador externo às cegas.
**Mudança.** O agente passou para o `gemini-4-hydrogen`. A latência p50 foi de 5,5 para 6,8 s, e o custo estimado por pergunta, de US$ 0,0012 para US$ 0,0082.
**Limites.** Um run completo por modelo. O juiz primário do projeto é o mesmo modelo e não deve julgar o agente enquanto isso não mudar. O [`RESUMO.md`](RESUMO.md) ainda é o do último run julgado, com o modelo anterior. Detalhe: [`troca_modelo_hydrogen.md`](troca_modelo_hydrogen.md).

## 11. Postura de vendas no prompt (configuração v14)

**Medição.** 23/12/2026, com o `gemini-4-hydrogen`. O tom do item 9 também falhou neste modelo (v12): D01 de 5 para 1 de 5 e fidelidade de 2,00 para 1,75. O novo bloco, com a resposta na primeira frase, passou em 36 de 36 casos e em 44 de 45 repetições. Às cegas contra o prompt anterior, foi preferido em 21 casos, contra 2, com 13 empates; o critério `consultivo` foi de 1,13 para 1,96.
**Mudança.** Bloco adotado. A rubrica de fidelidade dessa avaliação passou a tratar só de fatos: argumento de venda dito como possibilidade é permitido, por decisão de produto.
**Limites.** Um run por prompt, um avaliador, e o bloco foi ajustado sobre os mesmos casos. A latência p50 foi de 6,8 para 8,3 s. Detalhe: [`mudanca_prompt_postura_de_vendas.md`](mudanca_prompt_postura_de_vendas.md).

## 12. Respostas curtas no prompt (configurações v15 e v16)

**Medição.** 25/12/2026. Num teste com uma pessoa leiga, uma pergunta aberta recebeu 310 palavras e a leitura cansou. Com limite de tamanho e as fontes numa linha no fim, a mediana foi de 103 para 56 palavras (v15), com 36 de 36 casos e 45 de 45 repetições nos checks. Às cegas contra a v14, foi preferida em 28 casos, contra 2, com 6 empates.
**Mudança.** Adotada com um ajuste (v16): pergunta sobre custos recebe todos os tipos de custo, porque a v15 omitia o Giftback e os benefícios no A01. A v16 passou em 36 de 36 e em 50 de 50, com mediana de 54 palavras.
**Limites.** A v16 não teve avaliação às cegas. A latência p50 foi de 8,3 para 11,1 s. Detalhe: [`mudanca_prompt_respostas_curtas.md`](mudanca_prompt_respostas_curtas.md).
