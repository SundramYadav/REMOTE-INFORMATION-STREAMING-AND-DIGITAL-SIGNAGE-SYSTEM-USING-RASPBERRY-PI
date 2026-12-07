import sqlite3

conn = sqlite3.connect('database.db')
cur = conn.cursor()

cur.execute("SELECT * FROM users")
users = cur.fetchall()

if users:
    print("Current Users in Database:")
    for u in users:
        print(f"Email: {u[0]}, Password: {u[1]}, OTP: {u[2]}")
else:
    print("No users found in database.")

conn.close()
