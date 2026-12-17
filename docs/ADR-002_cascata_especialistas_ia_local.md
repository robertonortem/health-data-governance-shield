# ADR-002: IA Local em CPU com Cascata de Especialistas e Roteamento por Confiança

- **Status:** Aprovado
- **Data:** 2026-12-17
- **Responsável:** Roberto Carlos da Silva
- **Relação:** complementa o ADR-001 (o mock determinístico no CI continua valendo; não há adaptador de LLM externo).

## 1. Contexto e Problema
O AI Governance Gateway precisa responder perguntas em linguagem natural sobre dados de saúde agregados com quatro restrições:
1. **Custo zero** e **nenhum dado enviado para fora** (nenhuma API externa);
2. Rodar em **qualquer máquina comum, sem GPU** (mínimo 8 GB de RAM);
3. **Não alucinar** números, tabelas ou junções;
4. **Baixa latência**: a resposta essencial deve sair em menos de 100 ms.

Modelos pequenos (1–4B parâmetros) rodando em CPU são viáveis, mas erram com frequência quando precisam gerar SQL livre com junções.

## 2. Opções Avaliadas
- **Opção A: LLM externo gera SQL livre (text-to-SQL).** Qualidade melhor, mas tem custo, envia dados para fora, depende de internet e ainda exige validação pesada do SQL gerado.
- **Opção B: LLM local gera SQL livre.** Custo zero, porém um modelo pequeno em CPU tende a errar junções e filtros e a inventar colunas. Além disso, a latência fica na casa dos segundos.
- **Opção C: Cascata de especialistas com roteamento por confiança (Escolhida).** A tarefa é dividida em etapas pequenas, cada uma resolvida pelo componente mais simples que dá conta dela. **O modelo nunca escreve SQL nem faz junções.** Ele escolhe uma consulta aprovada pela governança; o banco faz o cruzamento; o código confere a resposta.

## 3. Decisão

### 3.1 Pipeline

| # | Etapa | Componente | Comportamento quando falha |
|---|---|---|---|
| 1 | Filtro de PII | Regras determinísticas (CPF com dígito verificador, e-mail, telefone, CNS) | Bloqueia (`BLOCKED_PII`) |
| 2 | Entender a pergunta | Embeddings multilíngues (ONNX/`fastembed`) + similaridade com perguntas de exemplo de cada consulta aprovada (pgvector), combinada com busca textual do PostgreSQL (busca híbrida) | Confiança abaixo do limiar: pede esclarecimento (`NEEDS_CLARIFICATION`) e mostra as 2–3 opções mais próximas |
| 3 | Extrair parâmetros | Código determinístico: UFs, meses e datas, busca aproximada de especialidades contra o catálogo | Valor fora do catálogo: rejeita (`INVALID_PARAM`) |
| 4 | Junção e cruzamento | PostgreSQL: views e views materializadas da camada Gold, com índices | — |
| 5 | Executar | Consulta **parametrizada** do catálogo, role `role_ai_readonly`, `statement_timeout` | Timeout ou erro: `QUERY_ERROR` |
| 6 | Responder | **Modelo de frase determinístico** (padrão). Opcional: LLM local quantizado (`llama.cpp`) reescreve em linguagem natural usando só o resultado da consulta e a definição do catálogo | — |
| 7 | Conferir a resposta | Todo número citado pelo LLM precisa existir no resultado da consulta | Divergência: descarta o texto do LLM e usa o modelo de frase (`LLM_DISCARDED`) |

Toda etapa registra seu resultado em `ai_audit_log` (`request_id`, consulta escolhida, confiança, parâmetros, status, latência por etapa e tokens quando houver LLM).

### 3.2 Catálogo de consultas aprovadas (camada semântica)
Arquivo versionado `governance/approved_queries.yaml`. Cada item tem:
- `id`, descrição e dono;
- perguntas de exemplo (de 5 a 10, usadas para gerar os embeddings);
- SQL parametrizado sobre as views Gold;
- parâmetros com tipo e domínio válido;
- modelo de frase da resposta.

Adicionar uma consulta é uma decisão de governança: passa por PR e por teste, como qualquer contrato de dados.

### 3.3 Modo SQL livre (secundário)
O `sql_guard` (AST via `sqlglot`, lista de views e funções permitidas, `LIMIT`) continua no projeto como segunda camada e para demonstrar o caminho de SQL livre. Ele fica desligado por padrão.

### 3.4 Desempenho
- Modelos carregados **uma única vez** na inicialização da API.
- LLM quantizado (Q4, GGUF); embeddings em ONNX.
- Embeddings das perguntas de exemplo pré-calculados e guardados no pgvector.
- Cache por pergunta normalizada mais parâmetros.
- Views materializadas atualizadas pelo pipeline.
- Contexto do LLM limitado ao resultado da consulta e à definição do catálogo.
- **Meta:** p95 abaixo de 100 ms sem LLM; abaixo de 3 s com LLM numa CPU comum de 4 núcleos.

### 3.5 Modelos
- Embeddings: modelo multilíngue pequeno (família `multilingual-e5-small` ou `paraphrase-multilingual-MiniLM`).
- LLM opcional: modelo de 1–4B com **licença permissiva verificada tamanho por tamanho** (candidatos: Phi-4-mini/MIT, Qwen2.5-1.5B/Apache-2.0).
- Os arquivos dos modelos **não entram no Git**. O script `scripts/download_models.py` baixa versões fixas e confere o hash SHA-256.

### 3.6 CI
- O CI usa embeddings reais (modelo pequeno, em cache) para testar o roteamento e um **mock no lugar do LLM**.
- Um workflow manual opcional (`workflow_dispatch`) roda a suíte com o LLM real.

## 4. Consequências, Riscos e Mitigações
- **Trade-off aceito:** o gateway só responde ao que está no catálogo de consultas aprovadas. Ele é menos "mágico" que um text-to-SQL livre, mas é previsível, auditável e seguro, que é o objetivo de um ambiente regulado.
- **Risco:** um limiar de confiança mal calibrado gera esclarecimentos demais ou roteamento errado.
  **Mitigação:** um conjunto de avaliação (`tests/evals/routing_eval.yaml`, com perguntas e a consulta esperada) mede acurácia, taxa de esclarecimento e taxa de rota errada. O limiar é escolhido por esses números e documentado.
- **Risco:** o LLM inventa números ou conclusões.
  **Mitigação:** conferência numérica obrigatória (etapa 7) e uso do modelo de frase como resposta padrão.
- **Risco:** máquina com pouca RAM.
  **Mitigação:** o LLM é opcional; as etapas 1 a 5 e o modelo de frase rodam com menos de 1 GB.
- **Esforço estimado:** 8–10 h nas semanas 5–8 do Projeto 1.
