# Avaliação do roteador do assistente

O roteador decide qual consulta aprovada responde a uma pergunta. Errar aqui não vaza dado
(toda consulta é agregada e aprovada), mas responde outra coisa. Por isso o erro é medido.

## Método

- **Conjunto de desenvolvimento** (`tests/evals/routing_eval.yaml`, 94 perguntas): escrito por
  um autor que não viu os exemplos do roteador. Depois da primeira medição, foi usado para
  ajustar os dicionários. O número dele é otimista por construção.
- **Conjunto cego** (`tests/evals/routing_holdout.yaml`, 95 perguntas, 15 fora do escopo):
  escrito depois, também sem ver o código nem o conjunto anterior. **O número oficial é a
  primeira medição nele**, antes de qualquer ajuste.
- Métricas: **acerto** (consulta certa; para pergunta fora do escopo, não responder),
  **esclarecimento** (o assistente pediu para reformular) e **rota errada** (respondeu outra
  consulta). Rota errada é a pior: o usuário recebe uma resposta que não pediu.

Rode: `uv run shield eval-routing` (ou `uv run pytest tests/unit/test_routing_eval.py`).

## Resultados

| Versão do roteador | Conjunto | Acerto | Esclarecimento | Rota errada |
|---|---|---|---|---|
| v1: só TF-IDF dos exemplos | desenvolvimento (cego na época) | 62,8% | 9,6% | 27,7% |
| v2: medida + dimensão + TF-IDF de reserva | desenvolvimento (já usado para ajustar) | 98,9% | 0,0% | 1,1% |
| **v2, primeira medição** | **cego** | **83,2%** | **1,1%** | **15,8%** |
| v2 + correção estrutural (abaixo) | cego (já visto) | 84,2% | 1,1% | 14,7% |

## O que os erros ensinaram

1. **Similaridade de palavras não generaliza para paráfrase.** "Despesa acumulada",
   "unidade da federação", "vidas por produto" quase não compartilham palavras com os
   exemplos. Decompor a pergunta em *medida* (atendimentos, valor, valor médio,
   beneficiários) e *dimensão* (especialidade, estado, mês, diagnóstico, faixa, plano)
   resolveu a maior parte.
2. **Regra confiante demais é perigosa fora do escopo.** No conjunto cego, 6 de 15 perguntas
   fora do escopo ("receita de risoto", "custo da folha salarial") foram respondidas com
   confiança alta, porque uma palavra do domínio disparava a regra. Correção estrutural: a
   regra só decide quando a pergunta diz o que medir; senão, decide o roteador de reserva,
   que tem limiar. Ainda sobram casos ("custo mensal da folha" tem medida e dimensão).
3. **Vocabulário formal e de gestão** ("eventos assistenciais", "frente clínica", "praças
   estaduais", "linha contratual") é a maior fonte de erro restante.

## Próximos passos

- Roteador por *embeddings* multilíngues em CPU (ADR-002), comparado com este no mesmo
  conjunto cego, e um **terceiro conjunto cego** para a medição seguinte.
- Pedir esclarecimento quando medida e dimensão vierem de palavras de baixa evidência.
- O portão de regressão no CI exige: desenvolvimento ≥ 95%; cego ≥ 80% e rota errada ≤ 16%.
