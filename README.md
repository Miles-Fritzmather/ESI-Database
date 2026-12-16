# Water Sample Database

Automated database for water sample collection data. Form submissions flow through automatically:

```text
ArcGIS Form → Pipedream Webhook → GitHub Issue → GitHub Action → SQLite DB (versioned)
```

## How It Works

1. Team member fills out ArcGIS form
2. ArcGIS sends webhook to Pipedream
3. Pipedream creates a GitHub Issue with the form data
4. GitHub Action automatically triggers, processes the data, and updates the database
5. Every update is a Git commit = full version history

## Setup Instructions

### 1. Create the GitHub Repository

1. Create a new repo on GitHub
2. Push this code to it:

   ```bash
   git init
   git add .
   git commit -m "Initial commit"
   git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO.git
   git push -u origin main
   ```

### 2. Set Up Pipedream

1. Go to [pipedream.com](https://pipedream.com) and create a free account
2. Create a new Workflow
3. **Trigger**: Select "HTTP / Webhook" → "HTTP Requests"
   - Copy the webhook URL (you'll need this for ArcGIS)
4. **Step 2**: Add a "GitHub" action → "Create Issue"
   - Connect your GitHub account
   - Repository: Select this repo
   - Title: `[SUBMISSION] New sample - {{steps.trigger.event.body.date}}`
   - Body: `{{JSON.stringify(steps.trigger.event.body)}}`
5. Deploy the workflow

### 3. Connect ArcGIS (when ready)

In your ArcGIS Survey123 or Field Maps:

1. Go to the survey settings → Webhooks
2. Add a new webhook pointing to your Pipedream URL
3. Configure it to send on new submissions

## Testing Without ArcGIS

You can test the entire pipeline with curl:

```bash
curl -X POST https://YOUR_PIPEDREAM_URL \
  -H "Content-Type: application/json" \
  -d '{
    "date": "2024-01-15",
    "location": "Site A - River Mile 12",
    "weather_conditions": "Sunny, 72°F",
    "site_conditions": "Normal water clarity",
    "river_flow_level": "Medium",
    "sample_type": "Filtered",
    "notes": "Test submission"
  }'
```

Or create a GitHub Issue manually:

1. Title: `[SUBMISSION] Test sample`
2. Body (must be valid JSON):

   ```json
   {
     "date": "2024-01-15",
     "location": "Test Location",
     "weather_conditions": "Sunny",
     "site_conditions": "Good",
     "river_flow_level": "Medium",
     "sample_type": "Filtered",
     "notes": "Manual test"
   }
   ```

## Database Schema

| Field | Type | Description |
| ------- | ------ | ------------- |
| id | INTEGER | Auto-increment primary key |
| submitted_at | TIMESTAMP | When processed by the system |
| date | TEXT | Sample collection date |
| location | TEXT | Collection location |
| weather_conditions | TEXT | Weather at time of collection |
| site_conditions | TEXT | Site conditions observed |
| river_flow_level | TEXT | River flow level |
| sample_type | TEXT | Filtered or Unfiltered |
| notes | TEXT | Additional notes |
| github_issue_number | INTEGER | Reference to the source issue |

## Viewing the Data

The database is a standard SQLite file. You can:

1. **Download and open locally** with any SQLite tool (DB Browser, DBeaver, etc.)
2. **Query via command line**:

   ```bash
   sqlite3 data/samples.db "SELECT * FROM samples"
   ```

3. **Check version history** via Git commits

## Version History

Every form submission creates a Git commit. To see history:

```bash
git log --oneline data/samples.db
```

To restore a previous version:

```bash
git checkout <commit-hash> -- data/samples.db
```

## Related projects (handoff)

These folders are snapshots of related work, copied in so future developers have everything in one place.

- `excel-translator/` — Python scripts that turn the lab Excel workbooks into SQLite/MySQL databases. Source, input workbooks and generated outputs all live under `excel-translator/venv/` (the folder is named `venv` but is **not** a virtualenv; it is un-ignored in `.gitignore`). Create a fresh virtualenv elsewhere to run it (needs pandas, openpyxl, pytest). Original local git history is not included.
- `vivian-analytics/` — Excel-to-charts analysis pipeline (scrape, analyze, plot). See `vivian-analytics/README.md`. Install with `pip install -e "vivian-analytics[dev]"`. Its `data/` folder is force-added so the raw inputs and derived outputs are included.
