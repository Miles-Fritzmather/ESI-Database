#!/usr/bin/env python3
"""
Process a GitHub Issue containing form submission data and add it to the SQLite database.

Usage:
    python process_submission.py --issue-body "<JSON string>" --issue-number 123

The script expects the issue body to be a JSON object with the form fields.
"""

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


DB_PATH = Path(__file__).parent.parent / "data" / "samples.db"


def init_db(conn: sqlite3.Connection) -> None:
    """Create the samples table if it doesn't exist."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS samples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            date TEXT,
            location TEXT,
            weather_conditions TEXT,
            site_conditions TEXT,
            river_flow_level TEXT,
            sample_type TEXT,
            notes TEXT,
            github_issue_number INTEGER
        )
    """)
    conn.commit()


def insert_sample(conn: sqlite3.Connection, data: dict, issue_number: int) -> int:
    """Insert a new sample record and return its ID."""
    cursor = conn.execute("""
        INSERT INTO samples (
            submitted_at,
            date,
            location,
            weather_conditions,
            site_conditions,
            river_flow_level,
            sample_type,
            notes,
            github_issue_number
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        datetime.now(timezone.utc).isoformat(),
        data.get("date", ""),
        data.get("location", ""),
        data.get("weather_conditions", ""),
        data.get("site_conditions", ""),
        data.get("river_flow_level", ""),
        data.get("sample_type", ""),
        data.get("notes", ""),
        issue_number,
    ))
    conn.commit()
    return cursor.lastrowid


def parse_issue_body(body: str) -> dict:
    """
    Parse the issue body as JSON.
    
    Expected format from Pipedream:
    {
        "date": "2024-01-15",
        "location": "Site A - River Mile 12",
        "weather_conditions": "Sunny, 72°F",
        "site_conditions": "Normal water clarity",
        "river_flow_level": "Medium",
        "sample_type": "Filtered",
        "notes": "Observed wildlife activity"
    }
    """
    try:
        # Try to parse as JSON directly
        return json.loads(body)
    except json.JSONDecodeError:
        # If the body contains markdown code blocks, extract JSON from them
        if "```json" in body:
            start = body.find("```json") + 7
            end = body.find("```", start)
            return json.loads(body[start:end].strip())
        elif "```" in body:
            start = body.find("```") + 3
            end = body.find("```", start)
            return json.loads(body[start:end].strip())
        else:
            raise ValueError(f"Could not parse issue body as JSON: {body[:200]}")


def main():
    parser = argparse.ArgumentParser(description="Process a form submission from a GitHub Issue")
    parser.add_argument("--issue-body", required=True, help="The issue body content (JSON)")
    parser.add_argument("--issue-number", required=True, type=int, help="The GitHub issue number")
    args = parser.parse_args()

    # Ensure data directory exists
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    # Parse the submission data
    data = parse_issue_body(args.issue_body)
    print(f"Parsed submission data: {json.dumps(data, indent=2)}")

    # Connect to database and process
    conn = sqlite3.connect(DB_PATH)
    try:
        init_db(conn)
        record_id = insert_sample(conn, data, args.issue_number)
        print(f"Successfully inserted record with ID: {record_id}")
        
        # Print current record count
        count = conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
        print(f"Total records in database: {count}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
