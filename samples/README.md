
# Sample data

Small, fictional sample files for trying out the app. All data is made up; any names or emails are fake (example.com).

| File | What it is | Columns |
|---|---|---|
| `support-tickets-sample.jsonl` | Customer support tickets, one JSON object per line | `ticket_id`, `created_at`, `channel`, `subject`, `text` |
| `product-analytics-sample.csv` | Product usage metrics per app area | `area`, `metric` (active_users or drop_off_rate), `date`, `value` |

## How to use them
1. Sign in and open a workspace.
2. Go to **Imports** and upload a file.
3. Check the column suggestions, confirm, and read the import report.

Import the tickets file with the source type **Support tickets**; `text` is the feedback, `created_at` the date and `ticket_id` the record ID, and `channel` and `subject` are kept with each record.

To import product metrics, choose the source type **Product metrics** on the Imports page. The `area` column is matched as the dimension. The imported values appear on the Metrics page.
