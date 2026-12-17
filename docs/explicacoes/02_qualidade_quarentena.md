# Dados sintéticos, qualidade e quarentena, explicados pelo autor

Como usar este arquivo: em cada pergunta há um **Entendendo** (orientação curta), um **Onde ver** e um espaço **Minha explicação**. Leia a orientação, confira nos arquivos indicados e escreva a resposta com as suas palavras, como se explicasse para um colega numa entrevista. Quando conseguir explicar sem olhar a orientação, apague os blocos "Entendendo".

---

## 1. Por que a mesma semente precisa gerar exatamente os mesmos dados, e por que usar data de corte em vez de "hoje"?

> **Entendendo:** a semente funciona como o número de série de um experimento: com `--seed 42`, o gerador cria sempre os mesmos beneficiários, atendimentos e cerca de 3% de anomalias, em qualquer máquina. Isso permite reproduzir falhas nos testes, onde o CPF gerado pelo próprio código também é conferido por uma biblioteca independente (`validate-docbr`). Já a data de corte fixa (30/06/2026) funciona como a data de fechamento de um balanço: "data futura" significa depois do corte, e não depois do relógio de hoje. Sem isso, uma anomalia gerada para depois do corte passaria a parecer válida alguns meses depois e mudaria o resultado dos testes sozinha.
>
> **Onde ver:** `src/shield/synthetic.py` e `tests/unit/test_synthetic.py`.

**Minha explicação:**

_(escreva aqui)_

---

## 2. Por que a Raw não tem CHECK de negócio e a separação acontece depois, na quarentena?

> **Entendendo:** a camada Raw funciona como o protocolo de entrada de um cartório: registra o lote exatamente como chegou da origem, sem derrubar a carga inteira no meio por causa de uma linha com problema. Se o banco tivesse `CHECK` de negócio na Raw, o carregamento falharia no primeiro valor negativo ou descartaria o dado ruim sem deixar rastro para auditoria. Validar depois com Pandera em modo `lazy` permite avaliar todas as regras de uma vez, acumular todas as falhas do registro e separar o que está ruim sem apagar a evidência original.
>
> **Onde ver:** `src/shield/quality.py`, `sql/03_quarentena.sql` e `tests/integration/test_quality.py`.

**Minha explicação:**

_(escreva aqui)_

---

## 3. Por que a quarentena guarda só a chave e as regras, e não uma cópia do registro?

> **Entendendo:** copiar nome, CPF e dados clínicos para outra tabela violaria o princípio de minimização da LGPD sem ganho técnico, criando mais um depósito de dados pessoais para proteger. A quarentena funciona como uma etiqueta de bloqueio presa ao número do prontuário: grava em `raw_restricted.quarentena` apenas `tabela_origem`, `chave` e `regras_falhas`. Quando a camada Silver for construída, ela só precisará ler da Raw os registros cuja chave não esteja marcada na quarentena.
>
> **Onde ver:** `sql/03_quarentena.sql` e `src/shield/quality.py`.

**Minha explicação:**

_(escreva aqui)_

---

## 4. Por que um atendimento válido de um beneficiário com CPF inválido também vai para a quarentena?

> **Entendendo:** um atendimento não é analisado isoladamente: nas camadas seguintes ele é cruzado com o cadastro do beneficiário para calcular faixa etária, UF e o token usado na contagem de pessoas distintas. Se o beneficiário caiu na regra `cpf_invalido`, deixar o atendimento dele seguir geraria um registro órfão na junção ou propagaria um identificador calculado sobre um documento inválido. Por isso a regra `beneficiario_em_quarentena` barra também os atendimentos desse beneficiário, evitando que registro ruim vaze no cruzamento.
>
> **Onde ver:** `src/shield/quality.py` e `tests/integration/test_quality.py`.

**Minha explicação:**

_(escreva aqui)_

---

## 5. Para que serve o catálogo de dados, e por que ele é verificado contra o banco em vez de só existir como documento?

> **Entendendo:** o catálogo classifica cada coluna da Raw (`PUBLICO`, `INTERNO`, `PII_DIRETO`, `SENSIVEL_SAUDE`) e define a técnica de proteção correspondente (`NENHUMA`, `TOKEN_HMAC`, `REMOVER`, `FAIXA_ETARIA`, `AGREGAR_COM_SUPRESSAO`). Um catálogo que existe só como documento solto fica desatualizado na primeira coluna nova criada no banco com pressa. O comando `shield catalog check` compara o arquivo com as colunas reais do PostgreSQL e falha se faltar alguma, transformando o catálogo em contrato verificado automaticamente.
>
> **Onde ver:** `governance/data_catalog.yaml` e `src/shield/catalog.py`.

**Minha explicação:**

_(escreva aqui)_

---

## Frases que não usar

- "Os dados são anonimizados": os dados deste projeto são sintéticos desde a geração e, na camada Silver, são pseudonimizados (token HMAC), o que continua sendo dado pessoal perante a LGPD.
- "A quarentena apaga os dados ruins": a quarentena apenas marca a chave e as regras violadas; o registro original permanece na Raw e deixa de avançar para a Silver.
- "O Pandera garante a qualidade": o Pandera aplica apenas as regras que alguém escreveu no código; regra ausente não é verificada.
