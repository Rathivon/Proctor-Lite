import sqlite3
import json

conn = sqlite3.connect('proctorlite.db')
conn.row_factory = sqlite3.Row
c = conn.cursor()

print("=== ALL SESSIONS ===")
rows = c.execute("SELECT id, candidate_name, student_email, exam_code, status, risk_score, score, max_score, cheating_status, started_at, ended_at FROM sessions ORDER BY started_at DESC").fetchall()
for r in rows:
    print(dict(r))

print("\n=== ACTIVE SESSIONS ===")
active = c.execute("SELECT * FROM sessions WHERE status = 'active'").fetchall()
for r in active:
    print(dict(r))

print("\n=== TOTAL COUNTS ===")
total = c.execute("SELECT count(*) as cnt FROM sessions").fetchone()['cnt']
flagged = c.execute("SELECT count(*) as cnt FROM sessions WHERE cheating_status = 'cheated' OR status = 'flagged'").fetchone()['cnt']
print(f"Total sessions: {total}, Flagged sessions: {flagged}")

print("\n=== FLAGGED BREAKDOWN ===")
flagged_rows = c.execute("SELECT candidate_name, count(*) as session_count, sum(risk_score) as total_risk FROM sessions WHERE cheating_status = 'cheated' OR status = 'flagged' GROUP BY candidate_name").fetchall()
for r in flagged_rows:
    print(dict(r))

print("\n=== RECENT EVENTS TOP VIOLATIONS ===")
ev_counts = c.execute("SELECT session_id, count(*) as event_cnt FROM events GROUP BY session_id ORDER BY event_cnt DESC LIMIT 5").fetchall()
for r in ev_counts:
    print(dict(r))
