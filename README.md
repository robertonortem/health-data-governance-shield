# Health Data Governance Shield

Demonstração reproduzível em código de como separar dados de saúde com PII do consumo analítico e de IA local, com privilégio mínimo imposto pelo próprio PostgreSQL e conformidade com a LGPD.

> Em construção: v0.1.0 prevista para a semana 4. 100% dados sintéticos.

## O que já está provado

- A role de IA é bloqueada pelo próprio PostgreSQL (`permission denied`) ao tentar ler dados com PII, e isso é verificado automaticamente em teste de integração.

## Como rodar

Pré-requisitos: Docker, Python 3.12+ e `uv`.

Copie o arquivo de variáveis de ambiente e edite as senhas locais em `.env`:

- Linux e macOS (ou Git Bash no Windows): `cp .env.example .env`
- Windows (PowerShell): `Copy-Item .env.example .env`

Em seguida, suba o banco, instale o ambiente, aplique os privilégios e rode as verificações:

```bash
docker compose up -d
uv sync
uv run shield db init
uv run shield db check
uv run pytest
```

## Dados sintéticos e quarentena

```bash
uv run shield db init
uv run shield data generate --seed 42 --beneficiarios 500
uv run shield data check
uv run shield catalog check
```

- `uv run shield db init`: cria ou atualiza os esquemas, roles, privilégios, tabelas da camada Raw e a tabela `raw_restricted.quarentena`.
- `uv run shield data generate --seed 42 --beneficiarios 500`: apaga e recarrega as tabelas da Raw e a quarentena com massa 100% sintética e reprodutível, com cerca de 3% de anomalias injetadas e data de corte fixa em 30/06/2026.
- `uv run shield data check`: valida os registros da Raw com Pandera e regras de negócio e grava em `raw_restricted.quarentena` apenas `tabela_origem`, `chave` e `regras_falhas`, sem copiar dados pessoais.
- `uv run shield catalog check`: compara `governance/data_catalog.yaml` com as colunas reais do banco e falha se alguma coluna da Raw não estiver classificada.

## Silver e Gold

```bash
uv run shield data transform
uv run shield gold show vw_atendimentos_especialidade_uf_mes
```

O comando `shield data transform` lê da Raw apenas os registros fora da quarentena, não seleciona `nome`, `email` nem `telefone`, converte `data_nascimento` em faixa etária da ANS e calcula `beneficiario_token` em Python com HMAC-SHA256. Como registro pseudonimizado continua sendo dado pessoal pela LGPD, `silver_masked` permanece restrita e `gold_analytics` expõe somente views agregadas que suprimem grupos com menos de 5 beneficiários distintos. O comando `shield gold show` executa a leitura conectando como `app_ai`, que tem `SELECT` apenas nas views da Gold e nenhuma permissão na Raw ou na Silver.

## Documentação

- [docs/SPEC.md](docs/SPEC.md)
- [docs/ADR-001_arquitetura_lgpd_ia.md](docs/ADR-001_arquitetura_lgpd_ia.md)
- [docs/ADR-002_cascata_especialistas_ia_local.md](docs/ADR-002_cascata_especialistas_ia_local.md)

## Licença

MIT. Veja o arquivo [LICENSE](LICENSE).
