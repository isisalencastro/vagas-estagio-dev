# Database do Notion

## 1. Propriedades

Crie a database com **exatamente** estes nomes. O workflow escreve por nome —
uma letra ou acento diferente e a criação da página falha com `400`.

| Nome da propriedade | Tipo no Notion | Quem preenche | Observação |
|---|---|---|---|
| `Título da vaga`    | Title      | workflow | É a coluna-título, toda database já tem uma. Renomeie. |
| `Empresa`           | Text       | workflow | |
| `Link da vaga`      | URL        | workflow | Também é a chave de deduplicação. |
| `Fonte`             | Select     | workflow | Opções: `LinkedIn`, `Gupy`, `Indeed`. |
| `Compatibilidade`   | Number     | workflow | Formate como *Percent* se quiser ver `85%`. |
| `Status`            | Select     | **você**  | O workflow só grava `Encontrada`; o resto você move na mão. |
| `Remoto`            | Checkbox   | workflow | |
| `Data encontrada`   | Date       | workflow | |
| `Por que combina`   | Text       | workflow | Extra: a justificativa do score. Se não quiser, apague a propriedade **e** a linha `'Por que combina'` do nó `Notion: criar vaga`. |

### Opções sugeridas para `Status`

`Encontrada` · `Me candidatei` · `Dinâmica em grupo` · `Teste técnico` ·
`Entrevista` · `Aprovada` · `Recusada` · `Descartei`

Só `Encontrada` precisa existir antes de rodar — as outras você cria conforme
usa. Um `Select` aceita valor novo pela API; um `Status` **não**, e é por isso
que o schema usa Select. Se preferir o visual de kanban do tipo Status, o
Notion converte Select → Status depois, sem perder dados.

## 2. Token de integração

1. <https://www.notion.so/my-integrations> → **New integration**.
2. Nome: `n8n vagas`. Tipo: *Internal*. Capabilities: marque **Insert content**
   e **Read content**.
3. Copie o **Internal Integration Secret** (começa com `ntn_` ou `secret_`).
4. Abra a sua database no Notion → menu `···` (canto superior direito) →
   **Connections** → **Connect to** → escolha `n8n vagas`.

> O passo 4 é o que mais trava gente. Sem conectar a integração à página, o
> token é válido mas a API responde `404 object_not_found` — parece erro de ID,
> mas é permissão.

## 3. ID da database

Abra a database como página inteira e olhe a URL:

```
https://www.notion.so/seuworkspace/23f8a1b4c5d6480e9f2a1b3c4d5e6f70?v=...
                                  └──────── o ID é esta parte ────────┘
```

São 32 caracteres hexadecimais. Pode colar com ou sem hífens. Esse valor vai
no campo `notion_db_id` do nó **Configuração**.

## 4. Conferir antes de rodar o workflow

Troque `SEU_TOKEN` e `SEU_DB_ID` e rode no terminal da VPS:

```bash
curl -s -X POST "https://api.notion.com/v1/databases/SEU_DB_ID/query" \
  -H "Authorization: Bearer SEU_TOKEN" \
  -H "Notion-Version: 2022-06-28" \
  -H "Content-Type: application/json" \
  -d '{"page_size":1}' | head -c 400
```

- `{"object":"list", ...}` → token e ID corretos, pode seguir.
- `object_not_found` → falta o passo 2.4 (conectar a integração à database).
- `unauthorized` → o token está errado.
