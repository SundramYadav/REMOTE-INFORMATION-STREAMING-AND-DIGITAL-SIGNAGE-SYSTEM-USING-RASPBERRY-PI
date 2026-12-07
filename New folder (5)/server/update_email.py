# server/update_email.py
import sqlite3

conn = sqlite3.connect('database.db')
cur = conn.cursor()

# Old and new emails
old_email = 'admin@gmail.com'
new_email = 'sakshi16.elekrolabs@gmail.com'

# Update the email
cur.execute('UPDATE users SET email=? WHERE email=?', (new_email, old_email))
conn.commit()

print(f"Email updated from {old_email} to {new_email}")
conn.close()
