import sqlite3
import os
from werkzeug.utils import secure_filename
from datetime import datetime

def handle_file_upload(request, upload_path):
    file = request.files['file']
    filename = secure_filename(file.filename)
    file.save(os.path.join(upload_path, filename))
    start = request.form['start_time']
    end = request.form['end_time']
    screens = ','.join(request.form.getlist('screens'))

    con = sqlite3.connect('db.sqlite3')
    cur = con.cursor()
    cur.execute("INSERT INTO uploads (filename, start_time, end_time, screens) VALUES (?, ?, ?, ?)",
                (filename, start, end, screens))
    con.commit()
