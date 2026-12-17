# Diretrizes para Agentes de IA

Regras obrigatórias para agentes de IA que trabalham neste repositório:

1. Ler `docs/SPEC.md`, `docs/ADR-*.md` e este arquivo antes de propor ou gerar código.
2. Trabalhar em fatias pequenas: um módulo com seus testes por vez.
3. Escrever SQL sempre parametrizado ou montado com `psycopg.sql` (`Identifier` e `Literal`); é proibido concatenar entrada externa.
4. Nunca usar dados reais nem credenciais em código, testes ou exemplos; usar apenas dados sintéticos (Faker com semente fixa).
5. Não alterar privilégios de banco, `sql/` ou contratos em `governance/` sem atualizar os testes que os provam.
6. Garantir que toda mudança passe em `ruff`, `mypy`, `bandit` e `pytest`.
7. Manter módulos coesos, de preferência com menos de 300 linhas.
8. Configurar chamadas externas (banco, HTTP, modelos) com timeout explícito e alternativa determinística para o CI.
9. Nunca registrar PII, senhas ou a chave HMAC em logs.
10. Não citar ferramentas ou fornecedores de IA em commits, código ou documentos; não adicionar linhas de coautoria.

## Comandos úteis

```bash
uv sync
uv run pytest
uv run pytest -m "not integration"
uv run shield db init
uv run shield db check
pre-commit run --all-files
```
