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

## Documentação

- [docs/SPEC.md](docs/SPEC.md)
- [docs/ADR-001_arquitetura_lgpd_ia.md](docs/ADR-001_arquitetura_lgpd_ia.md)
- [docs/ADR-002_cascata_especialistas_ia_local.md](docs/ADR-002_cascata_especialistas_ia_local.md)

## Licença

MIT. Veja o arquivo [LICENSE](LICENSE).
