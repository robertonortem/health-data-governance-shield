# Health Data Governance Shield

[![CI](https://github.com/robertonortem/health-data-governance-shield/actions/workflows/ci.yml/badge.svg)](https://github.com/robertonortem/health-data-governance-shield/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![PostgreSQL 17](https://img.shields.io/badge/PostgreSQL-17-336791)
![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green)

Demonstração reproduzível de como separar dados de saúde com dados pessoais do consumo analítico e de IA, com privilégio mínimo imposto pelo próprio PostgreSQL, alinhada à LGPD. **Todos os dados são sintéticos.**

A pergunta que o projeto responde: *como deixar um assistente de IA consultar dados de saúde sem que ele consiga ver quem é o paciente, mesmo que alguém tente enganá-lo?* A resposta não está no prompt: está no banco, em camadas, e cada camada tem um teste que prova que ela funciona.

```mermaid
flowchart LR
    GEN["Gerador sintético<br/>(semente fixa)"] -->|app_etl| RAW[("raw_restricted<br/>dados pessoais")]
    RAW -->|"Quality Gate<br/>(Pandera)"| Q[("quarentena<br/>só chave + regras")]
    RAW -->|"HMAC · redação · faixa etária"| SIL[("silver_masked<br/>pseudonimizada")]
    SIL -->|"agregação + supressão < 5"| GOLD[("gold_analytics<br/>3 views")]
    SQL["SQL de fora"] -->|"sql_guard (AST)"| GOLD
    GOLD -->|"app_ai: só SELECT<br/>nas 3 views"| IA(("IA / analista"))
    U(("Pergunta")) --> GW["Assistente<br/>(cascata, sem LLM)"]
    GW -->|"consulta aprovada"| GOLD
    GW -->|"app_audit: só INSERT"| AUD[("gov_audit")]
```

## Assistente de consulta (chat)

```bash
uv run shield ui                                   # abre http://localhost:8501
uv run shield ask "Quanto foi gasto com cardiologia em 2026?"
```

Um chat que responde perguntas em português sobre os dados agregados, com gráfico e tabela, e mostra em "Como cheguei a essa resposta" a consulta escolhida, os filtros, o SQL e a latência de cada etapa. Ele **não escreve SQL e não usa modelo de linguagem**: é uma cascata de especialistas pequenos ([ADR-002](docs/ADR-002_cascata_especialistas_ia_local.md)) que roda em qualquer CPU.

1. **Filtro de dado pessoal**: CPF (com dígito verificador), e-mail, telefone, cartão SUS e pedidos de dado individual ("liste os nomes dos pacientes") são bloqueados antes de tudo.
2. **Parâmetros de lista fechada**: estado, especialidade, mês, ano, diagnóstico (CID), plano e faixa etária; texto livre nunca chega ao SQL.
3. **Intenção**: a pergunta vira *medida* + *dimensão* e aponta uma das 11 consultas de [`approved_queries.yaml`](governance/approved_queries.yaml); um roteador TF-IDF com limiar fica de reserva.
4. **Consulta aprovada** executada como `app_ai` (só as views Gold) e **resposta por modelo de frase**: todo número do texto sai do resultado (teste de propriedade).
5. **Auditoria** de toda pergunta como `app_audit`, que insere e lê mas não altera nem apaga (teste); a pergunta é gravada já sanitizada.

**Acerto do roteador, medido em perguntas escritas sem ver o código:** 83,2% no conjunto cego, com 15,8% de rota errada ([avaliação completa](docs/AVALIACAO_ROTEADOR.md)). O número de 98,9% do conjunto usado para ajustar não é o oficial.

Para uma demonstração com menos supressão, gere mais beneficiários: `uv run shield data generate --seed 42 --beneficiarios 3000` e depois `data check` e `data transform`. A interface só escuta em `localhost`.

## O que está provado

Cada linha abaixo é um teste automático que roda no CI contra um PostgreSQL 17 real (testcontainers).

| Controle | Como é provado |
|---|---|
| A IA não lê dados pessoais | `app_ai` recebe `permission denied` na Raw e na Silver; só tem `SELECT` nas 3 views Gold, concedido view a view. |
| Modo somente leitura não é a barreira | O teste desliga o read-only da sessão e tenta escrever: quem barra é o privilégio. |
| Permissão a mais é detectada | Teste de sabotagem concede um privilégio indevido e confirma que a matriz de acesso acusa. |
| Dados ruins não passam | 3 tipos de anomalia injetados (~3%) vão para a quarentena; atendimento de beneficiário barrado também é barrado. |
| Nenhum dado pessoal chega à Silver ou à Gold | Hypothesis gera massas aleatórias e procura CPF, nome, e-mail e telefone em todo campo; um teste de integração varre o banco. Removendo a redação de propósito, os testes reprovam (provado). |
| Células pequenas somem | Na borda: com 4 beneficiários a linha não aparece, com 5 aparece. |
| Catálogo é contrato | Toda coluna do banco tem classificação LGPD; coluna nova sem classificação reprova o CI. |
| Assistente não vaza nem inventa | Pergunta com CPF é bloqueada e não aparece na auditoria; toda consulta aprovada passa no `sql_guard`; números da resposta vêm só do resultado; a interface é testada com `AppTest`. |
| Auditoria só de inclusão | `app_audit` recebe `permission denied` em `UPDATE`, `DELETE` e `TRUNCATE`; `app_ai` não lê a auditoria. |
| SQL malicioso é barrado | `sql_guard` bloqueia **71 de 71** casos adversariais e aceita as 13 consultas legítimas, que depois rodam no banco como `app_ai`. |

**Defesa em profundidade, medida.** Rodando os 71 ataques direto no banco como `app_ai`, sem o validador, **23 executam**. Nenhum lê a Raw ou a Silver (o privilégio segura), mas passam leitura do catálogo do sistema, `generate_series` gigante, blocos `DO` e `set_config('statement_timeout', '0', false)`, que desliga o tempo limite da própria sessão. Nem o privilégio nem o validador bastam sozinhos.

## Como rodar (menos de 5 minutos)

Pré-requisitos: Docker, [uv](https://docs.astral.sh/uv/) e Git.

```bash
git clone https://github.com/robertonortem/health-data-governance-shield.git
cd health-data-governance-shield
uv sync
uv run shield setup            # cria o .env com senhas e chave HMAC aleatórias
docker compose up -d --wait    # PostgreSQL 17 só em 127.0.0.1:5433
uv run shield db init          # schemas, roles, tabelas e views
uv run shield db check         # matriz de acesso: tudo deve estar ✔
```

Pipeline completo com dados sintéticos:

```bash
uv run shield data generate --seed 42 --beneficiarios 500   # Raw, como app_etl
uv run shield data check                                    # Quality Gate e quarentena
uv run shield data transform                                # Silver pseudonimizada
uv run shield gold show vw_beneficiarios_faixa_plano        # Gold, lida como app_ai
uv run shield catalog check                                 # catálogo x banco
```

Validador de SQL:

```bash
uv run shield guard "SELECT plano, sum(beneficiarios_distintos) FROM vw_beneficiarios_faixa_plano GROUP BY plano" --executar
uv run shield guard "SELECT set_config('statement_timeout', '0', false)"   # BLOQUEADO
```

Testes (sobem um PostgreSQL descartável sozinhos):

```bash
uv run pytest
```

Para desligar o banco: `docker compose down` (os dados ficam no volume `shield-pgdata`; `docker compose down -v` apaga).

## Decisões e precisão conceitual

- **Pseudonimização não é anonimização.** O token HMAC-SHA256 com chave secreta continua sendo dado pessoal (LGPD, art. 12 e art. 13, §4º): quem tem a chave e uma lista de CPFs recalcula os tokens. Por isso a Silver também é restrita.
- **Supressão de células pequenas não é k-anonimato**, e supressão simples não impede ataque por diferença entre recortes. Há também custo de utilidade: com 500 beneficiários, a view por especialidade, UF e mês esconde cerca de 86% das células.
- **A chave HMAC fica no Python**, nunca em SQL, para não aparecer em logs do banco. Cada token guarda a versão da chave (rotação).
- **O SQL executado é o regenerado da árvore validada**, nunca o texto recebido.
- **Sem dados reais, sem custo.** Tudo roda localmente; nenhuma API paga.

Detalhes em [docs/ADR-001](docs/ADR-001_arquitetura_lgpd_ia.md) e no plano em [docs/SPEC.md](docs/SPEC.md).

## Estrutura

```
sql/                 01 schemas e roles · 02 Raw · 03 quarentena · 04 Silver · 05 views Gold
src/shield/          synthetic · carga · quality · catalog · privacy · silver · gold · sql_guard
                     pii_filter · params · intencao · router · gateway · auditoria · cli · ui/
governance/          data_catalog.yaml (classificação LGPD) · approved_queries.yaml (11 consultas)
tests/unit/          regras puras, catálogo, validador, fuzzing
tests/property/      Hypothesis: nenhum dado pessoal chega à Silver
tests/integration/   PostgreSQL real: privilégios, pipeline, supressão, defesa em profundidade
tests/evals/         adversarial_sql.yaml (71 ataques) · routing_eval/holdout (avaliação do roteador)
docs/                SPEC, ADRs e explicações do autor por módulo
```

## Qualidade e segurança do próprio repositório

CI com ruff, mypy (estrito), bandit, pip-audit, gitleaks, zizmor e pytest; actions fixadas por SHA; Dependabot com período de espera de 7 dias; imagem do PostgreSQL fixada por digest; banco exposto só em `127.0.0.1`.

## Próximos passos (v1.0.0)

Roteador por embeddings em CPU comparado no mesmo conjunto cego, API (`POST /v1/ask`), modelo de linguagem local opcional só para redigir a frase (com conferência numérica que descarta resposta com número inventado) e medição de latência.

## Licença

MIT. Veja [LICENSE](LICENSE).
