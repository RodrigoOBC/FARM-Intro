# EDD — Entity Document Diagram

MongoDB data model for the FARM Stack To-Do App.

## Database

| Setting       | Value        |
|---------------|--------------|
| Database name | `farm_intro` (set via `DB_NAME` env var) |
| Driver        | pymongo 4.x `AsyncMongoClient` |
| appName       | `farm-intro-api` |

---

## Collections

### `tasks`

Stores to-do tasks created by users.

#### Fields

| Field       | BSON type | Required | Notes                                     |
|-------------|-----------|----------|-------------------------------------------|
| `_id`       | String    | Yes      | UUID v4 string (not ObjectId)             |
| `name`      | String    | Yes      | Display label for the task                |
| `description` | String  | No       | At most 500 characters; may be absent from older documents |
| `completed` | Boolean   | Yes      | `false` on creation; `true` when done     |
| `status` | String | No | `pending`, `in_progress`, or `completed` |
| `priority` | String | No | `low`, `medium`, or `high` |
| `tags` | Array of strings | No | Up to five unique tags, normalized to lowercase, 2–30 characters each |
| `due_date` | Date | No | Optional UTC calendar date in `YYYY-MM-DD` format |
| `created_at` | Date | Yes | UTC creation timestamp; legacy records receive API startup migration time |

#### Example Document

```json
{
  "_id": "00010203-0405-0607-0809-0a0b0c0d0e0f",
  "name": "Buy groceries",
  "description": "Milk and bread",
  "completed": false,
  "status": "pending",
  "priority": "medium",
  "tags": ["groceries"],
  "due_date": "2026-12-01T18:00:00Z"
}
```

#### Indexes

| Index      | Fields  | Type    | Notes                    |
|------------|---------|---------|--------------------------|
| `_id_`     | `_id`   | Default | Created automatically    |
| `status_1_priority_1` | `status`, `priority` | Recommended compound | Supports common filters |
| `tags_1` | `tags` | Recommended multikey | Supports tag filtering |
| `due_date_1` | `due_date` | Recommended single field | Supports overdue filtering |

The API builds filter queries in MongoDB. Search uses escaped regular expressions and does not interpret user input as a MongoDB expression.

---

## ER Diagram

```mermaid
erDiagram
    TASKS {
        string _id PK "UUID v4"
        string name
        string description "optional"
        boolean completed
    }
```

---

## Notes

- `_id` is a UUID string, not a MongoDB ObjectId. This is intentional so the frontend can use the ID directly without BSON serialisation.
- The `completed` field defaults to `false` in the Pydantic model; callers can omit it on creation.
- `name` is trimmed on creation and update and must contain 3–100 Unicode characters. `description` is optional and is limited to 500 characters. Existing documents without a description remain valid.
- `due_date` is optional, cannot be before the current UTC date, and may be removed with `null` on update. `is_overdue` is calculated from `due_date` and `completed` in responses; it is never stored.
- Deleting a task is a hard delete; there is no soft-delete or archive.
- The integration tests (`tests/test_integration.py`) create and drop a separate `farm_intro_integration_test` database and do not affect production data.
