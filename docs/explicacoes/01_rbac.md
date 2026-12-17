# Modelo de acesso no banco, explicado pelo autor

Como usar este arquivo: em cada pergunta há um **Entendendo** (orientação curta) e um espaço **Minha explicação**. Leia a orientação, confira no código indicado e escreva a resposta com as suas palavras, como se explicasse para um colega numa entrevista. Quando conseguir explicar sem olhar a orientação, apague os blocos "Entendendo".

---

## 1. Por que a IA não consegue ler `raw_restricted`, mesmo se o código da aplicação tiver um bug?

> **Entendendo:** no PostgreSQL, para ler uma tabela o usuário precisa de duas permissões: `USAGE` no schema (a "pasta") e `SELECT` na tabela. A role da IA (`role_ai_readonly`) só recebeu `USAGE` no schema `gold_analytics`. Nunca recebeu nada em `raw_restricted`. Então, mesmo que o código Python monte um SQL errado ou malicioso, quem executa é o banco, e o banco recusa com `permission denied`. A proteção não depende do código estar certo: ela está **no banco**.
>
> **Onde ver:** `sql/01_schemas_and_roles.sql` (os `GRANT`) e a primeira linha da matriz em `uv run shield db check`.

**Minha explicação:**

---

## 2. Qual a diferença entre a role de grupo e o usuário de login, e por que separar?

> **Entendendo:** a **role de grupo** (`role_ai_readonly`) é como um "cargo": guarda as permissões, mas ninguém entra no banco com ela (`NOLOGIN`). O **usuário de login** (`app_ai`) é a "pessoa": tem senha e se conecta, e herda as permissões por ser membro do grupo. Separar permite trocar a senha, criar um segundo usuário (por exemplo, para outro serviço) ou desligar um acesso sem mexer nas permissões, e as permissões ficam documentadas num lugar só.
>
> **Onde ver:** `LOGIN_ROLES` em `src/shield/db.py`.

**Minha explicação:**

---

## 3. Por que `default_transaction_read_only` não é uma barreira de segurança?

> **Entendendo:** essa configuração faz toda transação da IA começar em "somente leitura". Mas é só um **padrão da sessão**: o próprio usuário pode desligar com o comando `SET TRANSACTION READ WRITE`. Por isso ela é uma defesa extra (evita escrita por acidente), e não a proteção principal. A barreira real são os **privilégios**: mesmo desligando o modo somente leitura, a IA não tem `INSERT` em lugar nenhum. O teste faz exatamente isso: desliga o modo somente leitura e tenta escrever, e o banco recusa.
>
> **Onde ver:** `_READ_WRITE` em `src/shield/access_matrix.py` e a linha "Desligar read_only e escrever em dados brutos" da matriz.

**Minha explicação:**

---

## 4. Como este controle falharia? (cite pelo menos 2 cenários)

> **Entendendo:** todo controle tem pontos fracos, e saber dizê-los mostra maturidade. Exemplos para você analisar:
> - **Alguém dá permissão a mais:** um `GRANT SELECT ON raw_restricted... TO role_ai_readonly` feito à mão, para "resolver rápido" um problema. Foi o que fizemos de propósito na sabotagem: o `db check` pegou.
> - **A aplicação usa o usuário errado:** se o gateway se conectar como `app_etl` ou como administrador, as permissões da IA não valem.
> - **Senha vazada:** quem tiver a senha do `app_etl` lê os dados brutos.
> - **Uma view mal escrita na Gold:** se uma view expuser CPF, a IA consegue ler, porque tem permissão na view.
>
> Para cada cenário, pense também em **como detectar ou evitar**: rodar o `db check` no CI, usar uma senha por ambiente e testar o que cada view da Gold retorna.

**Minha explicação:**

---

## 5. Como o teste prova que o controle funciona?

> **Entendendo:** o teste não "confia" na configuração: ele **tenta de verdade**. Sobe um PostgreSQL real (testcontainers), cria tudo do zero e, para cada linha da matriz, conecta como aquele usuário e executa a ação. Se o banco recusar com `permission denied`, o resultado é NEGADO; se executar, é PERMITIDO. Depois compara com o esperado. Dois detalhes importantes:
> - Um erro qualquer (por exemplo, tabela inexistente) conta como **ERRO**, não como NEGADO. Assim o teste não passa "por sorte".
> - Toda tentativa termina com rollback: nada fica gravado.
>
> E a prova de que o teste não é decorativo: quando demos permissão a mais de propósito, ele **falhou**.
>
> **Onde ver:** `tests/integration/test_rbac.py` e `run_probe` em `src/shield/access_matrix.py`.

**Minha explicação:**
