## O que muda

<!-- Descreva a alteração em 1 a 3 linhas. -->

## O que foi gerado com apoio de IA

<!-- Liste os arquivos ou trechos gerados com apoio de IA, ou escreva "Nenhum". -->

## O que eu verifiquei e como

- [ ] SQL parametrizado ou montado com `psycopg.sql` (sem concatenação de entrada externa)
- [ ] Nenhum PII, senha ou chave HMAC em logs e mensagens de erro
- [ ] Testes falham se a regra de segurança ou qualidade quebrar
- [ ] Privilégios do banco continuam mínimos e validados pela matriz de acesso

## O que eu mudei na revisão

<!-- Descreva ajustes manuais feitos após revisar o código proposto. -->

## Checklist

- [ ] CI verde (`ruff`, `mypy`, `bandit`, `pip-audit`, `gitleaks`, `zizmor`, `pytest`)
- [ ] Sem segredos, senhas ou chaves no código e nos testes
- [ ] Sem dados reais (somente dados sintéticos)
- [ ] ADR ou `docs/SPEC.md` atualizados se alguma decisão arquitetural mudou
