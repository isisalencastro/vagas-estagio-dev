# Notion database

Only needed for the n8n workflow.

## 1. Properties

Create the database with **exactly** these names. The workflow writes by name, so one different letter or accent makes Notion answer `400`.

| Property | Type | Filled by | Notes |
| --- | --- | --- | --- |
| `Título da vaga` | Title | workflow | Every database already has a title column. Rename it |
| `Empresa` | Text | workflow | |
| `Link da vaga` | URL | workflow | Also the deduplication key |
| `Fonte` | Select | workflow | Options: `LinkedIn`, `Gupy`, `Indeed` |
| `Compatibilidade` | Number | workflow | 0 to 100 |
| `Status` | Select | **you** | The workflow only writes `Encontrada` |
| `Remoto` | Checkbox | workflow | |
| `Data encontrada` | Date | workflow | |
| `Por que combina` | Text | workflow | The reason for the score |

Suggested options for `Status`: `Encontrada`, `Me candidatei`, `Dinâmica em grupo`, `Teste técnico`, `Entrevista`, `Aprovada`, `Recusada`, `Descartei`. Only `Encontrada` must exist before the first run.

Use a Select, not Notion's Status type: the API cannot create new options in a Status.

## 2. Integration

1. Open <https://www.notion.so/my-integrations> and create an internal integration with **Read content** and **Insert content**.
2. Copy its secret.
3. In the database, open the `···` menu, choose **Connections** and connect the integration.

Without step 3 the secret is valid but the API answers `404 object_not_found`. It looks like a wrong id, but it is a permission.

## 3. Database id

Open the database as a full page. The id is the 32 characters before `?v=`:

```
https://www.notion.so/workspace/23f8a1b4c5d6480e9f2a1b3c4d5e6f70?v=...
```

It goes in the `notion_db_id` field of the **Configuração** node.

## 4. Check before running

```bash
curl -s -X POST "https://api.notion.com/v1/databases/YOUR_DB_ID/query" \
  -H "Authorization: Bearer YOUR_SECRET" \
  -H "Notion-Version: 2022-06-28" \
  -H "Content-Type: application/json" \
  -d '{"page_size":1}' | head -c 400
```

- `{"object":"list", ...}`: the secret and the id are right.
- `object_not_found`: connect the integration to the database.
- `unauthorized`: the secret is wrong.
