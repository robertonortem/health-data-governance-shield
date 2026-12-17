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
```

## O que está provado (v0.1.0)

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
src/shield/          synthetic · carga · quality · catalog · privacy · silver · gold · sql_guard · cli
governance/          data_catalog.yaml (classificação LGPD por coluna)
tests/unit/          regras puras, catálogo, validador, fuzzing
tests/property/      Hypothesis: nenhum dado pessoal chega à Silver
tests/integration/   PostgreSQL real: privilégios, pipeline, supressão, defesa em profundidade
tests/evals/         adversarial_sql.yaml (71 ataques, 13 consultas legítimas)
docs/                SPEC, ADRs e explicações do autor por módulo
```

## Qualidade e segurança do próprio repositório

CI com ruff, mypy (estrito), bandit, pip-audit, gitleaks, zizmor e pytest; actions fixadas por SHA; Dependabot com período de espera de 7 dias; imagem do PostgreSQL fixada por digest; banco exposto só em `127.0.0.1`.

## Próximos passos (v1.0.0)

Gateway de IA local em CPU ([ADR-002](docs/ADR-002_cascata_especialistas_ia_local.md)): filtro de PII na pergunta, roteamento por embeddings para consultas aprovadas, trilha de auditoria somente-inserção, API e interface simples. A IA escolhe uma consulta aprovada e preenche parâmetros; ela não escreve SQL.

## Licença

MIT. Veja [LICENSE](LICENSE).
