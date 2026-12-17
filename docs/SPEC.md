# SPEC: Projeto 1 `health-data-governance-shield` (v1.1)

**Subtítulo:** Governança de dados, mascaramento LGPD e gateway de IA local governado para dados de saúde (100% sintéticos)
**Prazo:** semanas 1–8 (3–5 h/semana). Entregas: **v0.1.0 na semana 4** (núcleo) e **v1.0.0 na semana 8** (gateway, IA local e interface).
**Disciplinas PUC Minas:** 04 (Governança: DAMA-DMBOK2, DMM) · 05 (Segurança: LGPD, ISO 27000, NIST, mascaramento) · 13 (IA aplicada)
**Decisões:** ADR-001 (segregação LGPD e defesa em duas camadas) · ADR-002 (IA local em CPU com cascata de especialistas)
**Regra de custo:** nada exige cartão de crédito, API paga ou GPU.

> **Histórico:** a v1.0 previa um adaptador de LLM externo e 5 documentos de governança. A v1.1 corta escopo, adota IA local em CPU (ADR-002) e organiza o código em camadas (núcleo, terminal, API e interface).

---

## 1. Problema de Negócio

Operadoras de saúde e cooperativas médicas querem democratizar análises e usar IA generativa sem expor:
- **dados pessoais** (LGPD, Art. 5º, I): CPF, nome, e-mail, telefone, data de nascimento;
- **dados pessoais sensíveis** (LGPD, Art. 5º, II, e Art. 11): dados de saúde, como CID e procedimentos vinculados a um beneficiário.

O projeto demonstra, em código auditável e reproduzível, como **separar a ingestão restrita do consumo analítico e de IA** usando classificação, pseudonimização, supressão de células pequenas, privilégio mínimo no banco e um gateway de IA local com trilha de auditoria.

**Precisão conceitual (vale para o código e para a documentação):**
- **Pseudonimização** (token HMAC) **continua sendo dado pessoal** perante a LGPD (Art. 12 e Art. 13, §4º). Por isso a Silver também é restrita.
- A Gold usa **agregação com supressão de células pequenas** (`HAVING COUNT(DISTINCT beneficiario_token) >= 5`). Isso **não é k-anonimato**, que é uma propriedade de microdados linha a linha.
- `default_transaction_read_only` na role de IA é **defesa adicional, não barreira**: o usuário pode desligá-lo na sessão. A barreira real são os **privilégios** (`GRANT` e `REVOKE`).

---

## 2. Arquitetura em Camadas

```
src/shield/          ← NÚCLEO: toda a lógica de negócio, sem depender de interface
   ├── cli.py        → terminal (Typer + Rich)          semanas 1–4
   ├── api.py        → API HTTP (FastAPI)               semanas 5–6
   └── ui/           → interface (Streamlit), SÓ chama a API   semanas 7–8
```

- A interface não contém lógica; o que é testado é o núcleo.
- Terminal, API e interface podem ser trocados sem mexer no núcleo.

```mermaid
flowchart LR
    GEN["Gerador sintético<br/>(Faker + validate-docbr)"] --> RAW[("raw_restricted")]
    RAW -->|"Pandera + regras"| Q[("quarantine")]
    RAW -->|"HMAC · redação · faixa etária"| SIL[("silver_masked")]
    SIL -->|"agregação + supressão n>=5"| GOLD[("gold_analytics<br/>views")]
    U(("Usuário")) --> GW["Gateway IA local<br/>(cascata ADR-002)"]
    GW -->|"role_ai_readonly<br/>só SELECT nas views"| GOLD
    GW --> AUD[("gov_audit.ai_audit_log<br/>somente INSERT")]
```

---

## 3. Modelo de Acesso no Banco (PostgreSQL 17)

| Schema | Conteúdo | `role_etl_writer` | `role_ai_readonly` | `role_audit_writer` |
|---|---|---|---|---|
| `raw_restricted` | Dados sintéticos com PII | leitura e escrita | **sem acesso** | sem acesso |
| `silver_masked` | Pseudonimizado | leitura e escrita | **sem acesso** | sem acesso |
| `gold_analytics` | Views agregadas | leitura e escrita | **somente SELECT nas views** | sem acesso |
| `gov_audit` | `ai_audit_log` | sem acesso | sem acesso | **somente INSERT** (log apenas acrescentado, nunca alterado) |
| `public` | — | `REVOKE ALL FROM PUBLIC` | — | — |

- Roles de grupo `NOLOGIN` recebem os privilégios. Os usuários de login (`app_etl`, `app_ai`, `app_audit`) são membros dessas roles, e as senhas vêm de variáveis de ambiente.
- `CONNECT` no banco é revogado de `PUBLIC`: um usuário novo e sem grupo não consegue nem se conectar.
- O usuário `app_ai` tem `default_transaction_read_only = on`, `statement_timeout = 5s` e `search_path = gold_analytics`.
- Imagem: `pgvector/pgvector:1.0.0-pg17`, fixada por digest. Já traz o pgvector exigido pelo ADR-002, então não há troca de imagem na semana 5.

---

## 4. Escopo Funcional por Módulo

### Módulo A: Dados sintéticos (`synthetic_data.py`), semana 2
- `Faker("pt_BR")` com semente 42; CPF e CNS válidos via **validate-docbr**.
- `raw_beneficiarios` (cpf, nome, data_nascimento, email, telefone, plano, uf, municipio) e `raw_atendimentos` (guia, beneficiario_id, especialidade, grupo_cid, tipo_procedimento, valor_cobrado, data_atendimento, prestador).
- ~3% de anomalias injetadas: CPF inválido, valor negativo, data futura.

### Módulo B: Qualidade, classificação e mascaramento (`quality.py`, `privacy.py`), semanas 2–3
- `governance/data_catalog.yaml`: classificação por coluna (`PUBLICO`, `INTERNO`, `PII_DIRETO`, `SENSIVEL_SAUDE`), dono, retenção e técnica de proteção.
- Qualidade com **Pandera** (schemas declarativos) mais regras de negócio próprias → `quarantine_atendimentos` com `failed_rules`.
- Raw → Silver: token HMAC-SHA256 (chave em variável de ambiente; vazamento e rotação documentados no ADR-001); remoção de nome, e-mail e telefone; data de nascimento → `faixa_etaria`.
- Silver → Gold: views agregadas por `especialidade`, `uf` e `mes`, com supressão de células abaixo de 5 beneficiários distintos.
- **Evolução (semanas 5–8):** **PostgreSQL Anonymizer** como segunda camada de mascaramento, aplicada pelo próprio banco.

### Módulo C: Validação de SQL (`sql_guard.py`), semana 4
- **sqlglot**: exatamente uma instrução, somente `SELECT`, lista de views permitidas, lista de funções permitidas (bloqueia `pg_sleep`, `current_setting`, `pg_catalog` e `information_schema`), `LIMIT` máximo.
- Usado no modo SQL livre (secundário, desligado por padrão) e como camada extra para qualquer SQL vindo de fora.

### Módulo D: Gateway de IA local (ADR-002), semanas 5–8
- Cascata: filtro de PII (regras + validate-docbr) → roteamento por embeddings (**fastembed + pgvector**, limiar de confiança) → extração determinística de parâmetros → consulta aprovada (`governance/approved_queries.yaml`) → modelo de frase → LLM local opcional (**llama.cpp/Ollama**, saída restrita a JSON) → conferência numérica.
- Status registrados: `ALLOWED`, `BLOCKED_PII`, `BLOCKED_SQL`, `NEEDS_CLARIFICATION`, `INVALID_PARAM`, `QUERY_ERROR`, `LLM_DISCARDED`.
- `gov_audit.ai_audit_log`: `request_id`, horário, pergunta sanitizada, consulta escolhida, confiança, parâmetros, status, latência por etapa, tokens.
- **FastAPI** (`POST /v1/ask`) e logs JSON com **structlog**.

### Módulo E: Interfaces
- **Terminal (semanas 1–4):** `shield db init`, `shield db check` (matriz de acesso), `shield seed`, `shield pipeline`, `shield guard "<sql>"`; mais tarde `shield ask "<pergunta>"` e `shield audit`.
- **Interface (semanas 7–8):** **Streamlit** com 4 páginas (Pipeline, Catálogo, Pergunte aos Dados, Auditoria), chamando só a API.

### Módulo F: Governança (`governance/`)
- `data_catalog.yaml` e `approved_queries.yaml` (contratos versionados, validados por teste);
- `GOVERNANCA.md` (uma página): linhagem em Mermaid, glossário mínimo, política de uso de IA e autoavaliação DMM em tabela.

---

## 5. Estrutura de Diretórios

```text
health-data-governance-shield/
├── .github/
│   ├── workflows/ci.yml           # qualidade, segredos, auditoria de workflows e testes
│   ├── dependabot.yml
│   └── pull_request_template.md   # o que foi gerado, o que verifiquei, o que mudei
├── AGENTS.md                      # regras para agentes de IA (sem citar ferramentas)
├── docker-compose.yml             # PostgreSQL 17 + pgvector (fixado por digest)
├── .env.example
├── .pre-commit-config.yaml
├── pyproject.toml / uv.lock
├── docs/
│   ├── SPEC.md
│   ├── ADR-001_arquitetura_lgpd_ia.md
│   ├── ADR-002_cascata_especialistas_ia_local.md
│   └── explicacoes/               # textos do autor, com as próprias palavras, um por módulo crítico
├── governance/
│   ├── data_catalog.yaml
│   ├── approved_queries.yaml
│   └── GOVERNANCA.md
├── sql/
│   ├── 01_schemas_and_roles.sql
│   ├── 02_raw_tables.sql
│   ├── 03_quarentena.sql
│   ├── 04_silver.sql
│   └── 05_gold_views.sql
├── src/shield/
│   ├── config.py   db.py   access_matrix.py   cli.py
│   ├── synthetic.py   carga.py   quality.py   catalog.py   privacy.py   silver.py   gold.py
│   ├── sql_guard.py
│   ├── router.py   params.py   answer.py   ai_gateway.py   api.py
│   └── ui/
└── tests/
    ├── unit/
    ├── integration/               # testcontainers: Postgres real
    ├── property/                  # Hypothesis: PII nunca vaza; SQL malicioso sempre bloqueado
    └── evals/                     # adversarial_sql.yaml, adversarial_prompts.yaml, routing_eval.yaml
```

---

## 6. Ferramentas

| Camada | Ferramentas |
|---|---|
| Ambiente e qualidade | uv (lockfile), ruff, mypy, pre-commit |
| Segurança do repositório | bandit, pip-audit, gitleaks, zizmor, Dependabot; actions fixadas por SHA |
| Banco | PostgreSQL 17, pgvector, psycopg 3; PostgreSQL Anonymizer (semanas 5–8) |
| Dados | Faker, validate-docbr, Pandera |
| SQL | sqlglot |
| IA local | fastembed, pgvector, llama.cpp ou Ollama, saída restrita a JSON |
| Interfaces | Typer + Rich, FastAPI + Pydantic v2, Streamlit, structlog |
| Testes | pytest, testcontainers, Hypothesis, Schemathesis, pytest-benchmark |

---

## 7. Cronograma

| Semana | Entrega | "Pronto quando" |
|---|---|---|
| 1 | Fundação: repositório, CI, pre-commit, AGENTS.md, ADRs, esquemas e roles, CLI `db init` e `db check` | CI verde com teste de integração provando `permission denied` |
| 2 | Dados sintéticos, catálogo, Pandera e quarentena | Mesma semente gera os mesmos dados; anomalias caem na quarentena |
| 3 | Mascaramento, Silver, views Gold, testes de propriedade | O teste falha se a redação for removida (provado uma vez) |
| 4 | `sql_guard` + evals adversariais + README → **v0.1.0 pública** | Clonar, rodar e ver tudo verde em menos de 5 minutos |
| 5–6 | Filtro de PII, roteador, parâmetros, consultas aprovadas, API, auditoria, Schemathesis | `routing_eval` com acurácia publicada |
| 7–8 | LLM local opcional, conferência numérica, Streamlit, Anonymizer, benchmark, GIF no README → **v1.0.0** | p95 abaixo de 100 ms sem LLM, medido |

---

## 8. Critérios de Aceite

**v0.1.0 (semana 4)**
- [ ] `docker compose up -d` e `uv run shield db init` criam esquemas e roles; `uv run shield db check` mostra a matriz de acesso esperada.
- [ ] Testes de integração (testcontainers) provam: `app_ai` recebe `permission denied` em `raw_restricted` e `silver_masked`; `app_ai` não escreve nem cria objetos; um usuário fora dos grupos não conecta.
- [ ] Testes de propriedade (Hypothesis) provam que nenhum CPF, e-mail, telefone ou nome da massa sintética chega à Silver ou à Gold.
- [ ] `sql_guard` bloqueia 100% de `tests/evals/adversarial_sql.yaml` (cerca de 30 casos) e aceita as consultas legítimas.
- [ ] Views Gold suprimem células com menos de 5 beneficiários distintos.
- [ ] CI verde: ruff, mypy, bandit, pip-audit, gitleaks, zizmor e pytest.
- [ ] Zero dados reais; nenhuma menção ao empregador ou a ferramentas de IA no repositório.

**v1.0.0 (semana 8)**
- [ ] O gateway roda 100% offline em CPU; o `routing_eval` mede acurácia, taxa de esclarecimento e taxa de rota errada, com o limiar documentado.
- [ ] Uma resposta do LLM com número que não existe no resultado é descartada e trocada pelo modelo de frase (teste).
- [ ] Toda requisição gera uma linha em `ai_audit_log`; `app_audit` não consegue alterar nem apagar registros (teste).
- [ ] p95 abaixo de 100 ms sem LLM (pytest-benchmark), publicado no README.
- [ ] Interface Streamlit com as 4 páginas e GIF de demonstração no README.
