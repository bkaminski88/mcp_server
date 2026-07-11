import sqlite3

conn = sqlite3.connect("application.db")
conn.execute("""CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company TEXT,
    role TEXT,
    status TEXT,
    notes TEXT,
    last_updated TEXT
)""")

rows = [
    ("Experis / EdTech", "AI Enablement Lead", "applied", "", "2026-07-11"),
    ("Tebra", "AI Automation Engineer", "applied", "", "2026-07-11"),
    ("Axios", "AI Enablement Lead", "applied", "", "2026-07-11"),
    ("Proofpoint", "AI Integration Specialist", "applied", "", "2026-07-11"),
    ("Camunda", "AI Process Forward Deployed Engineer", "applied", "", "2026-07-11"),
    ("NetDocuments", "Internal AI Strategy Director", "applied", "", "2026-07-11"),
    ("Cohesity", "Senior Enablement AI Specialist", "applied", "", "2026-07-11"),
    ("Juniper Square", "AI Enablement Lead", "applied", "", "2026-07-11"),
    ("Camunda", "AI Process Forward Deployed Engineer", "warm_contact",
     "Petek, VP Global Enablement - responded positively, follow up after leave", "2026-07-11"),
    ("Commvault", "", "warm_contact",
     "Kyleigh - responded positively, follow up after leave", "2026-07-11"),
    ("Cognition", "AI Enablement Engineer", "saved", "", "2026-07-11"),
    ("Omada Health", "Senior IT Engineer AI Enablement", "saved", "", "2026-07-11"),
    ("Tilt", "Agentic AI Lead", "saved", "$250K-$280K, verifying fit", "2026-07-11"),
    ("Precisely", "Professional Services AI Enablement Analyst", "saved", "", "2026-07-11"),
    ("Appfire", "Senior AI Automation Engineer", "saved", "", "2026-07-11"),
    ("Cloudinary", "Senior AI Integrations Engineer", "saved", "", "2026-07-11"),
]

conn.executemany(
    "INSERT INTO applications (company, role, status, notes, last_updated) VALUES (?, ?, ?, ?, ?)",
    rows,
)
conn.commit()
print("Seeded", conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0], "rows")
conn.close()