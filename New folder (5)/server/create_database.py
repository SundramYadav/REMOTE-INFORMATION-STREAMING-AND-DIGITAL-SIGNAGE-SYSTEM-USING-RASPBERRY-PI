# create_database.py

import sqlite3

# Connect to (or create) database
conn = sqlite3.connect('database.db')
cur = conn.cursor()

# Create uploads table
cur.execute('''
CREATE TABLE IF NOT EXISTS uploads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT,
    pdffile TEXT default NULL,
    start TEXT,
    end TEXT,
    screens TEXT,
    timestamp TEXT
)
''')

# Create users table
cur.execute('''
CREATE TABLE IF NOT EXISTS users (
    email TEXT PRIMARY KEY,
    password TEXT,
    otp TEXT
)
''')

# Insert a default user (optional)
cur.execute("INSERT OR IGNORE INTO users (email, password, otp) VALUES (?, ?, ?)", 
            ('admin', 'admin', ''))

# Save and close
conn.commit()
conn.close()

print("database.db created with default user: admin / admin")
