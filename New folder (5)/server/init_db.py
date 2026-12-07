import sqlite3

# Create (or connect to) the database
conn = sqlite3.connect('database.db')
c = conn.cursor()

# Create uploads table
c.execute('''
CREATE TABLE IF NOT EXISTS uploads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT,
    start TEXT,
    end TEXT,
    screens TEXT,
    timestamp TEXT
)
''')

# Create users table
c.execute('''
CREATE TABLE IF NOT EXISTS users (
    email TEXT PRIMARY KEY,
    password TEXT,
    otp TEXT
)
''')

# Insert an admin user
c.execute("INSERT OR IGNORE INTO users (email, password, otp) VALUES (?, ?, ?)",
          ('admin', 'admin', ''))

conn.commit()
conn.close()

print("Database initialized with admin user.")
