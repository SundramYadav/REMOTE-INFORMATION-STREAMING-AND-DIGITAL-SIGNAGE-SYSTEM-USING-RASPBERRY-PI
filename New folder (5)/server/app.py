from flask import Flask, render_template, request, redirect, session, url_for, flash, send_from_directory, abort
from flask_cors import CORS
import os, sqlite3, smtplib, random, logging, time
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename
from flask import jsonify
import subprocess
import requests
from concurrent.futures import ThreadPoolExecutor
from functools import wraps
import uuid
from werkzeug.utils import safe_join
import fitz
import io
import docx
from PIL import Image

def parse_time_flexible(time_str):
    """Try multiple time formats for flexibility."""
    if not time_str:
        return None
    for fmt in ("%H:%M %d-%m-%Y", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(time_str, fmt)
        except (ValueError, TypeError):
            continue
    return None



app = Flask(__name__)
CORS(app)
app.secret_key = os.getenv('SECRET_KEY', 'change-this-secret-key')
UPLOAD_FOLDER = 'uploads'
CONVERTED_FOLDER = 'converted'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

log = logging.getLogger('werkzeug')
log.setLevel(logging.ERROR)

UPLOAD_FOLDER = os.path.join(app.root_path, 'uploads') 

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# print("Using database at:", os.path.abspath("database.db"))

# Create converted folder if it doesn't exist
os.makedirs(CONVERTED_FOLDER, exist_ok=True)




# --- Folder Configuration ---
UPLOAD_FOLDER = os.path.join('static', 'uploads')
AUDIO_FOLDER = os.path.join('static', 'audio')
DEBUG_FOLDER = os.path.join('static', 'debug_crops')
print("DEBUG_FOLDER path:", DEBUG_FOLDER)


app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Ensure all necessary folders exist
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(AUDIO_FOLDER, exist_ok=True)
os.makedirs(DEBUG_FOLDER, exist_ok=True)

# ------------------------- LOGIN REQUIRED DECORATOR -------------------------

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'email' not in session:
            return redirect('/login')
        return f(*args, **kwargs)
    return decorated_function

# ----------------------------- DATABASE INIT -----------------------------

conn = sqlite3.connect('database.db')
c = conn.cursor()
c.execute('''CREATE TABLE IF NOT EXISTS uploads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT,
    start TEXT,
    end TEXT,
    screens TEXT,
    timestamp TEXT
)''')
c.execute('''CREATE TABLE IF NOT EXISTS users (
    email TEXT PRIMARY KEY,
    password TEXT,
    otp TEXT
)''')
c.execute('''CREATE TABLE IF NOT EXISTS screens (
    screen_name TEXT PRIMARY KEY,
    screen_ip TEXT,
    location TEXT DEFAULT 'L01'
)''')
c.execute('''CREATE TABLE IF NOT EXISTS locations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL
)''')

conn.commit()
conn.close()

# ----------------------------- AUTH ROUTES -----------------------------

@app.route('/')
def index():
    return redirect('/login')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email'].strip()
        password = request.form['password'].strip()
        con = sqlite3.connect('database.db')
        cur = con.cursor()
        cur.execute('SELECT * FROM users WHERE email=? AND password=?', (email, password))
        user = cur.fetchone()
        con.close()
        if user:
            session['email'] = email
            return redirect('/dashboard')
        flash('Invalid credentials')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash("You have been logged out.")
    return redirect('/login')

@app.route('/forget', methods=['GET', 'POST'])
def forget():
    if request.method == 'POST':
        email = request.form['email'].strip()
        otp = str(random.randint(100000, 999999))
        con = sqlite3.connect('database.db')
        cur = con.cursor()
        cur.execute('SELECT * FROM users WHERE email=?', (email,))
        user = cur.fetchone()
        if user:
            cur.execute('UPDATE users SET otp=? WHERE email=?', (otp, email))
        else:
            cur.execute('INSERT INTO users (email, password, otp) VALUES (?, ?, ?)', (email, '', otp))
        con.commit()
        con.close()
        send_otp(email, otp)
        session['reset_email'] = email
        flash("OTP sent to your email.")
        return redirect('/reset')
    return render_template('forget_password.html')

@app.route('/reset', methods=['GET', 'POST'])
def reset():
    if request.method == 'POST':
        email = session.get('reset_email')
        otp_entered = request.form['otp'].strip()
        new_pass = request.form['new_password'].strip()
        con = sqlite3.connect('database.db')
        cur = con.cursor()
        cur.execute('SELECT otp FROM users WHERE email=?', (email,))
        row = cur.fetchone()
        if row and row[0].strip() == otp_entered:
            cur.execute('UPDATE users SET password=?, otp=NULL WHERE email=?', (new_pass, email))
            con.commit()
            flash("Password reset successful. Please login.")
            return redirect('/login')
        flash("Invalid OTP")
    return render_template('reset_password.html')

def send_otp(to_email, otp):
    try:
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(os.getenv('MAIL_USERNAME', ''), os.getenv('MAIL_PASSWORD', ''))  # Credentials from environment
        msg = f"Subject: OTP for Password Reset\n\nYour OTP is {otp}"
        server.sendmail('sakshi16.elekrolabs@gmail.com', to_email, msg)
        server.quit()
    except Exception as e:
        print("Email Error:", e)

@app.context_processor
def inject_now():
    return {'now': datetime.now()}


# ----------------------------- DASHBOARD -----------------------------

@app.route('/dashboard')
@login_required
def dashboard():
    import sqlite3
    from datetime import datetime

    now = datetime.now()

    def parse_time(time_str):
        """Try multiple time formats for flexibility."""
        for fmt in ("%H:%M %d-%m-%Y", "%Y-%m-%dT%H:%M"):
            try:
                return datetime.strptime(time_str, fmt)
            except ValueError:
                continue
        return None

    # === Open DB connection once ===
    con = sqlite3.connect('database.db')
    cur = con.cursor()

    # Step 1: Fetch all screens
    cur.execute("SELECT screen_name, screen_ip FROM screens")
    screen_data = cur.fetchall()

    # Step 2: Fetch all locations
    cur.execute("SELECT name FROM locations")
    location_data = cur.fetchall()

    locations = [row[0] for row in location_data]
    screens = []

    # Step 3: For each screen, get latest valid media
    for screen_name, screen_ip in screen_data:
        cur.execute("""
            SELECT start, end, filename
            FROM uploads
            WHERE screens LIKE ?
            ORDER BY id DESC
        """, (f"%{screen_name}%",))
        rows = cur.fetchall()

        start_time = end_time = filename = ''
        for start_str, end_str, file in rows:
            start_dt = parse_time(start_str)
            end_dt = parse_time(end_str)
            if start_dt and end_dt and start_dt <= now <= end_dt:
                start_time, end_time, filename = start_str, end_str, file
                break  # found the latest valid file

        screens.append({
            "id": screen_name,
            "ip": screen_ip,
            "status": "unknown",  # updated later via JS polling
            "start_time": start_time,
            "end_time": end_time,
            "filename": filename
        })

    # === Close DB once ===
    con.close()

    # Step 4: Render template
    return render_template(
        "dashboard.html",
        screens=screens,
        locations=locations,
        now=now
    )

# ----------------------------- screen Location -----------------------------

@app.route('/manage_locations', methods=['GET', 'POST'])
@login_required
def manage_locations():
    conn = sqlite3.connect('database.db')
    cur = conn.cursor()

    if request.method == 'POST':
        location_name = request.form.get('location_name', '').strip()
        if location_name:
            try:
                cur.execute("INSERT INTO locations (name) VALUES (?)", (location_name,))
                conn.commit()
                flash(f"Location '{location_name}' added successfully.")
            except sqlite3.IntegrityError:
                flash("Location already exists.")
        else:
            flash("Location name cannot be empty.")

    # Fetch all locations
    cur.execute("SELECT * FROM locations")
    locations = cur.fetchall()
    conn.close()

    return render_template('manage_locations.html', locations=locations)


@app.route('/remove_location', methods=['GET', 'POST'])
def remove_location():
    if request.method == 'POST':
        location_to_remove = request.form.get('location')
        if location_to_remove:
            # Assuming you store locations in an SQLite table named `locations`
            conn = sqlite3.connect('database.db')
            c = conn.cursor()
            c.execute("DELETE FROM locations WHERE name = ?", (location_to_remove,))
            conn.commit()
            conn.close()
            flash(f"Location '{location_to_remove}' removed successfully.", "success")
        return redirect(url_for('dashboard'))

    # GET request – load all locations to display
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    c.execute("SELECT name FROM locations")
    all_locations = [row[0] for row in c.fetchall()]
    conn.close()

    return render_template('remove_location.html', locations=all_locations)


@app.route('/edit_location', methods=['GET', 'POST'])
def edit_location():
    if request.method == 'POST':
        old_name = request.form.get('old_name')
        new_name = request.form.get('new_name')

        if old_name and new_name:
            conn = sqlite3.connect('database.db')
            c = conn.cursor()
            c.execute("UPDATE locations SET name = ? WHERE name = ?", (new_name, old_name))
            conn.commit()
            conn.close()
            flash(f"Location renamed from '{old_name}' to '{new_name}'", "success")
            return redirect(url_for('dashboard'))

    # GET method
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    c.execute("SELECT name FROM locations")
    all_locations = [row[0] for row in c.fetchall()]
    conn.close()

    return render_template('edit_location.html', locations=all_locations)


def get_screens_by_location(location_id):
    conn = sqlite3.connect("database.db")
    cursor = conn.cursor()
    cursor.execute("SELECT screen_name, screen_ip, location FROM screens WHERE location = ?", (location_id,))
    rows = cursor.fetchall()
    conn.close()
    screens = []
    for row in rows:
        screens.append({
            "id": row[0],
            "ip": row[1],
            "location": row[2],
            "status": "off",
            "filename": "",
            "start_time": "",
            "end_time": ""
        })
    return screens

@app.route('/screens_by_location/<loc_id>')
def screens_by_location(loc_id):
    screens = get_screens_by_location(loc_id)
    return jsonify({"screens": screens})

# ----------------------------- screen status -----------------------------

@app.route('/add_location', methods=['POST'])
def add_location():
    data = request.get_json()
    location_name = data.get('location')

    if not location_name:
        return jsonify({"success": False, "message": "Invalid location name."}), 400

    # Add to database (example using SQLite)
    try:
        conn = sqlite3.connect('database.db')
        cursor = conn.cursor()
        cursor.execute("INSERT INTO locations (name) VALUES (?)", (location_name,))
        conn.commit()
        conn.close()
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

# ----------------------------- screen status -----------------------------

@app.route('/screen_status')
@login_required
def screen_status():
    from datetime import datetime
    from concurrent.futures import ThreadPoolExecutor

    # Fetch all screen names and IPs
    con = sqlite3.connect('database.db')
    cur = con.cursor()
    cur.execute("SELECT screen_name, screen_ip FROM screens")
    screen_data = cur.fetchall()
    con.close()

    # Helper function to reliably check screen status
    def is_screen_alive(ip):
        try:
            response = requests.get(f"http://{ip}:5000/ping", timeout=1.5)
            if response.status_code == 200:
                return True
        except:
            pass
        try:
            response = requests.get(f"http://{ip}:5000/ping", timeout=1.5)
            if response.status_code == 200:
                return True
        except:
            return False
        return False

    # Function to get media + status for each screen
    def get_screen_status(name_ip):
        name, ip = name_ip
        now = datetime.now()

        filename = ''
        start_time = ''
        end_time = ''
        status = 'on' if is_screen_alive(ip) else 'off'

        # Check currently active media
        con = sqlite3.connect('database.db')
        cur = con.cursor()
        cur.execute("""
            SELECT filename, start, end 
            FROM uploads 
            WHERE screens LIKE ? 
            ORDER BY timestamp DESC
        """, (f'%{name}%',))
        rows = cur.fetchall()
        con.close()

        for filename_db, start_str, end_str in rows:
            try:
                start_dt = parse_time_flexible(start_str.strip())
                end_dt   = parse_time_flexible(end_str.strip())

                if start_dt <= now <= end_dt:
                    filename = filename_db
                    start_time = start_str
                    end_time = end_str
                    break
            except Exception:
                continue

        return {
            'id': name,
            'status': status,
            'filename': filename,
            'start_time': start_time,
            'end_time': end_time
        }

    # Run status check in parallel
    with ThreadPoolExecutor(max_workers=10) as executor:
        screens = list(executor.map(get_screen_status, screen_data))

    return {'screens': screens}


# ADD SCREEN
@app.route('/add_screen', methods=['GET', 'POST'])
@login_required
def add_screen():
    conn = sqlite3.connect('database.db')
    cur = conn.cursor()
    cur.execute("SELECT name FROM locations")
    locations = [row[0] for row in cur.fetchall()]
    conn.close()

    if request.method == 'POST':
        screen_name = request.form.get('screen_name', '').strip()
        screen_ip = request.form.get('screen_ip', '').strip()
        location = request.form.get('location', 'L01')

        if not screen_name or not screen_ip:
            flash("All fields are required.")
            return redirect(url_for("add_screen"))

        con = sqlite3.connect('database.db')
        cur = con.cursor()

        cur.execute('SELECT * FROM screens WHERE screen_name=?', (screen_name,))
        if cur.fetchone():
            flash("Screen name already exists.")
        else:
            try:
                # Save to database including location
                cur.execute('INSERT INTO screens (screen_name, screen_ip, location) VALUES (?, ?, ?)', 
                            (screen_name, screen_ip, location))
                con.commit()
                flash(f"Screen {screen_name} added successfully.")

                # Register on Raspberry Pi
                try:
                    response = requests.post(
                        f"http://{screen_ip}:5000/register_screen",
                        json={"screen_id": screen_name, "pi_ip": screen_ip},
                        timeout=10
                    )
                    if response.status_code == 200:
                        flash("Registered on device successfully.", "success")
                    else:
                        flash(f"Failed to register on device: {response.text}", "danger")
                except requests.exceptions.RequestException as e:
                    flash(f"Could not contact device: {e}", "danger")

            except Exception as e:
                flash(f"Error saving screen: {e}", "danger")
            finally:
                con.close()

        return redirect('/dashboard')

    return render_template('add_screen.html', locations=locations)

# REMOVE SCREEN
@app.route('/remove_screen', methods=['GET', 'POST'])
@login_required
def remove_screen():
    con = sqlite3.connect('database.db')
    cur = con.cursor()
    cur.execute("SELECT * FROM screens")
    screens = cur.fetchall()

    if request.method == 'POST':
        screen_name = request.form.get('screen_name')
        cur.execute("DELETE FROM screens WHERE screen_name=?", (screen_name,))
        con.commit()
        flash(f"Screen '{screen_name}' removed successfully.")
        return redirect('/remove_screen')

    con.close()
    return render_template('remove_screen.html', screens=screens)

# EDIT SCREEN
@app.route('/edit_screen', methods=['GET', 'POST'])
@login_required
def edit_screen():
    con = sqlite3.connect('database.db')
    cur = con.cursor()
    cur.execute("SELECT * FROM screens")
    screens = cur.fetchall()

    if request.method == 'POST':
        old_name = request.form.get('old_screen_name')
        new_name = request.form.get('new_screen_name').strip()
        new_ip = request.form.get('new_screen_ip').strip()

        if not new_name or not new_ip:
            flash("New name and IP are required.")
            return redirect('/edit_screen')

        cur.execute("UPDATE screens SET screen_name=?, screen_ip=? WHERE screen_name=?",
                    (new_name, new_ip, old_name))
        con.commit()
        flash(f"Screen '{old_name}' updated to '{new_name}' successfully.")
        return redirect('/edit_screen')

    con.close()
    return render_template('edit_screen.html', screens=screens)

# UPLOAD ROUTE

@app.route('/upload', methods=['GET', 'POST'])
@login_required
def upload():
    con = sqlite3.connect('database.db')
    cur = con.cursor()
    cur.execute("SELECT screen_name, screen_ip FROM screens")
    screens = cur.fetchall()
    con.close()

    screen_names = [s[0] for s in screens]
    screen_name_map = {s[0].lower(): s[0] for s in screens}

    selected_screen = request.args.get("screen") or request.args.get("screen_id")

    if selected_screen:
        selected_screen = screen_name_map.get(selected_screen.lower())
    if selected_screen not in screen_names:
        selected_screen = None

    if request.method == 'POST':
        con = sqlite3.connect('database.db')
        cur = con.cursor()
        
        files = request.files.getlist('files')

        for index, uploaded_file in enumerate(files):
            if uploaded_file.filename == '':
                continue

            filename = secure_filename(uploaded_file.filename)
            save_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            uploaded_file.save(save_path)

            start = request.form.get(f'start_time_{index}', '').strip()
            end = request.form.get(f'end_time_{index}', '').strip()
            ocr = request.form.get(f'ocr_{index}', 'no')
            interval = request.form.get(f'interval_{index}', '5').strip()

            if ocr == 'yes':
                filename_lower = uploaded_file.filename.lower()
                session_id = str(uuid.uuid4())
                session_folder = os.path.join(app.config['UPLOAD_FOLDER'], session_id)
                os.makedirs(session_folder, exist_ok=True)
                image_urls = []

                try:
                    if filename_lower.endswith('.pdf'):
                        uploaded_file.stream.seek(0)
                        doc = fitz.open(stream=uploaded_file.read(), filetype="pdf")
                        for page_num in range(len(doc)):
                            page = doc.load_page(page_num)
                            pix = page.get_pixmap(dpi=300)
                            image_filename = f"page_{page_num + 1}.png"
                            image_path = os.path.join(session_folder, image_filename)
                            pix.save(image_path)
                            image_urls.append(f"/{image_path.replace(os.path.sep, '/')}")  
                        doc.close()

                    elif filename_lower.endswith('.docx'):
                        uploaded_file.stream.seek(0)
                        document = docx.Document(uploaded_file)
                        image_counter = 1
                        for rel in document.part.rels.values():
                            if "image" in rel.target_ref:
                                image_part = rel.target_part
                                image_bytes = image_part.blob
                                image = Image.open(io.BytesIO(image_bytes))
                                image_filename = f"page_{image_counter}.png"
                                image_path = os.path.join(session_folder, image_filename)
                                image.save(image_path, "PNG")
                                image_urls.append(f"/{image_path.replace(os.path.sep, '/')}")  
                                image_counter += 1
                        if not image_urls:
                            return jsonify({"error": "No images found in the DOCX file."}), 400

                    else:
                        uploaded_file.stream.seek(0)
                        img = Image.open(uploaded_file.stream)
                        image_filename = "page_1.png"
                        image_path = os.path.join(session_folder, image_filename)
                        img.save(image_path, 'PNG')
                        image_urls.append(f"/{image_path.replace(os.path.sep, '/')}")
                  
                    if selected_screen:
                        screens_list = [selected_screen]
                    else:
                        screens_list = request.form.getlist(f'screens_{index}')
                    session['can_access_ocr_page'] = True
                    return render_template('upload_ocr.html', filename=image_urls,session_id= session_id,start=start,end=end,interval=interval,ocr=ocr,filepath=save_path,screens_list=screens_list)

                except Exception as e:
                    return jsonify({"error": f"Failed to process file: {str(e)}"}), 500
            
            if selected_screen:
                screens_list = [selected_screen]
            else:
                screens_list = request.form.getlist(f'screens_{index}')

            if 'all' in screens_list:
                screens_list = screen_names

            screens_str = ','.join(sorted(set(screens_list)))

            cur.execute("INSERT INTO uploads (filename, start, end, screens, timestamp) VALUES (?, ?, ?, ?, ?)",
                        (filename, start, end, screens_str, datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
            con.commit()

            for screen in screens_list:
                cur.execute("SELECT screen_ip FROM screens WHERE screen_name=?", (screen,))
                row = cur.fetchone()
                if row:
                    screen_ip = row[0]
                    try:
                        with open(save_path, 'rb') as f:
                            requests.post(
                                f"http://{screen_ip}:5000/upload",
                                files={'file': (filename, f)},
                                data={
                                    'start_time': start,
                                    'end_time': end,
                                    'screen_name': screen,
                                    'interval': interval if ocr == "no" else "0",
                                    'ocr': ocr
                                },
                                timeout=5
                            )
                        print(f"[✓] Scheduled file '{filename}' to {screen} ({screen_ip})")
                    except Exception as e:
                        print(f"[!] Error sending to {screen} ({screen_ip}):", e)
        
        con.close()
        return redirect(url_for('dashboard'))

    return render_template('upload.html', screens=screens, selected_screen=selected_screen)

# This function should be in your main server application, not the client app.py

# In app.py

@app.route('/upload_ocr', methods=['POST', 'GET'])
@login_required
def upload_document():
    if request.method == 'GET':
        if not session.get('can_access_ocr_page'):
            flash("You don't have permission to access this page directly.")
            return redirect(url_for('upload'))
        
        # Clear the session variable after granting access
        session.pop('can_access_ocr_page', None)

        filename = request.args.get('filename')
        return render_template('upload_ocr.html', filename=filename)

    if request.method == 'POST':
        with sqlite3.connect('database.db', timeout=10) as con:
            cur = con.cursor()

            # Path to the NEWLY generated PDF with merged crops
            cropped_pdf_path = request.form.get('filename', '').strip()
            # Path to the ORIGINAL file the user first uploaded
            original_file_path = request.form.get('filepath', '').strip()

            # --- Validate file paths ---
            if not (cropped_pdf_path and os.path.exists(cropped_pdf_path)):
                return jsonify({"error": "Cropped PDF path is missing or invalid."}), 400
            if not (original_file_path and os.path.exists(original_file_path)):
                return jsonify({"error": "Original file path is missing or invalid."}), 400

            cropped_pdf_filename = os.path.basename(cropped_pdf_path)
            original_filename = os.path.basename(original_file_path)

            start = request.form.get('start', '').strip()
            end = request.form.get('end', '').strip()
            interval = request.form.get('interval', '5').strip()
            ocr = request.form.get('ocr', 'yes')
            
            raw_screens = request.form.get('screens_list', '').strip()
            if raw_screens:
                import ast
                try:
                    screens_list = ast.literal_eval(raw_screens)
                except Exception:
                    screens_list = [raw_screens]
            else:
                screens_list = []

            # Assuming 'screen_names' is available in a wider scope if 'all' is used
            if 'all' in screens_list:
                cur.execute("SELECT screen_name FROM screens")
                screen_names = [row[0] for row in cur.fetchall()]
                screens_list = screen_names

            for screen in screens_list:
                cur.execute("""
                    INSERT INTO uploads (filename, pdffile, start, end, screens, timestamp)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    cropped_pdf_filename, # This is the file to be displayed
                    original_filename,    # This is the source file, for reference
                    start, end, screen,
                    datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                ))
                print(f"[DB] Inserted record for {screen}")

                cur.execute("SELECT screen_ip FROM screens WHERE screen_name=?", (screen,))
                row = cur.fetchone()
                if row:
                    screen_ip = row[0]
                    try:
                        # --- Open both files for sending ---
                        with open(cropped_pdf_path, 'rb') as cropped_f, \
                             open(original_file_path, 'rb') as original_f:
                            
                            # --- IMPORTANT: Define the files dictionary ---
                            # The main display file uses the key 'file'.
                            # The original file uses the key 'original_file'.
                            files_to_send = {
                                'file': (cropped_pdf_filename, cropped_f, 'application/pdf'),
                                'original_file': (original_filename, original_f)
                            }
                            
                            # --- Send the multi-file request ---
                            requests.post(
                                f"http://{screen_ip}:5000/upload",
                                files=files_to_send,
                                data={
                                    'start_time': start,
                                    'end_time': end,
                                    'screen_name': screen,
                                    'interval': interval if ocr == "no" else "0",
                                    'ocr': ocr
                                },
                                timeout=15
                            )
                        print(f"[✓] Sent '{cropped_pdf_filename}' and '{original_filename}' to {screen}")
                    except requests.exceptions.RequestException as e:
                        print(f"[!] Request failed for {screen}: {e}")
                    except Exception as e:
                        print(f"[!] An unexpected error occurred for {screen}: {e}")

        return redirect(url_for('dashboard'))







@app.route('/process', methods=['POST'])
def process_annotations():
    """
    Receives image annotations, crops them in sequence, merges them into a 
    single PDF, and saves it to a debug directory.
    """
    # --- Setup and Data Retrieval ---
    DEBUG_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "debug_crops")
    os.makedirs(DEBUG_FOLDER, exist_ok=True)

    print("🧭 DEBUG_FOLDER absolute path:", DEBUG_FOLDER)

    data = request.get_json()
    annotations = data.get('annotations')
    session_id = data.get('session_id')

    if not annotations or not session_id:
        return jsonify({"error": "Missing annotations or session ID"}), 400

    # We will store the cropped PIL.Image objects in memory here
    cropped_image_objects = []

    # --- Cropping Loop ---
    try:
        # Sort annotations by sequence to ensure correct order in the PDF
        for ann in annotations:
            image_filename = ann['image']
            proportional_coords = ann['coordinates']
            image_path = os.path.join(app.config['UPLOAD_FOLDER'], session_id, image_filename)

            print(f"Processing image for sequence {ann['sequence']}: {image_path}")
            if not os.path.exists(image_path):
                print(f"❌ Image not found, skipping: {image_path}")
                continue

            with Image.open(image_path) as img:
                full_width, full_height = img.size
                pixel_x = int(proportional_coords['x'] * full_width)
                pixel_y = int(proportional_coords['y'] * full_height)
                pixel_width = int(proportional_coords['width'] * full_width)
                pixel_height = int(proportional_coords['height'] * full_height)

                x1 = max(0, pixel_x)
                y1 = max(0, pixel_y)
                x2 = min(full_width, pixel_x + pixel_width)
                y2 = min(full_height, pixel_y + pixel_height)

                if x2 > x1 and y2 > y1:
                    # Crop the image and convert to grayscale
                    processed_img = img.crop((x1, y1, x2, y2)).convert('L')
                    
                    # Add the image object to our list instead of saving it
                    cropped_image_objects.append(processed_img)
                    print(f"✅ Cropped and collected sequence {ann['sequence']} for label '{ann['label']}'")
                else:
                    print(f"⚠️ Invalid crop box, skipping: {(x1, y1, x2, y2)}")

    except Exception as e:
        return jsonify({"error": f"An error occurred during image cropping: {str(e)}"}), 500

    # --- PDF Generation (after the loop) ---
    if not cropped_image_objects:
        return jsonify({"status": "No valid crops were generated to create a PDF."}), 200

    # Define the final PDF path
    pdf_filename = f"{session_id}_merged_crops.pdf"
    pdf_path = os.path.join(DEBUG_FOLDER, pdf_filename)
    
    print(f"\nMerging {len(cropped_image_objects)} cropped images into PDF: {pdf_path}")

    try {
        # The first image is saved, and the rest are appended
        first_image = cropped_image_objects[0]
        other_images = cropped_image_objects[1:];

        first_image.save(
            pdf_path,
            "PDF",
            resolution=100.0,
            save_all=True,
            append_images=other_images
        );
        
        print(f"🎉 PDF successfully created.");
        return jsonify({
            "status": "PDF successfully created", 
            "pdf_path": pdf_path,
            "crops_count": len(cropped_image_objects)
        });

    } except Exception as e {
        print(f"❌ Failed to save PDF. Error: {e}");
        return jsonify({"error": f"An error occurred while saving the PDF: {str(e)}"}), 500
    }



# HISTORY VIEW
@app.route('/history')
@login_required
def history():
    con = sqlite3.connect('database.db')
    cur = con.cursor()

    # # Delete entries older than 60 days
    # cutoff = datetime.now() - timedelta(days=60)
    # cur.execute("DELETE FROM uploads WHERE timestamp < ?", (cutoff.strftime('%Y-%m-%d %H:%M:%S'),))
    # con.commit()

    # Fetch uploads
    cur.execute("SELECT * FROM uploads ORDER BY id DESC")
    rows = cur.fetchall()

    # Fetch screen list for filter dropdown
    cur.execute("SELECT screen_name FROM screens")
    screens = cur.fetchall()

    selected_screen = request.args.get('screen')
    filtered_data = []

    now = datetime.now()

    for row in rows:
        # The uploads table has up to 7 columns: id, filename, start, end, screens, timestamp, pdffile
        if len(row) == 7:
            id, filename, start, end, screen_list, timestamp, pdffile = row
        else:
            id, filename, start, end, screen_list, timestamp = row
            pdffile = None
        end_time = parse_time_flexible(end)

        # Check if the screen filter matches
        if selected_screen and (not screen_list or selected_screen not in screen_list.split(',')):
            continue

        if end_time:
            allow_delete = now <= end_time
        else:
            allow_delete = False
        filtered_data.append({
            'id': id,
            'filename': filename,
            'pdffile': pdffile,
            'start': start,
            'end': end,
            'screens': screen_list,
            'timestamp': timestamp,
            'allow_delete': allow_delete
        })

    con.close()

    return render_template('history.html', data=filtered_data, screens=screens, selected_screen=selected_screen)

# DOWNLOAD FILE RECORD
@app.route('/download/<filename>')
@login_required
def download_file(filename):
    try:
        return send_from_directory(app.config['UPLOAD_FOLDER'], filename, as_attachment=True)
    except FileNotFoundError:
        return "File not found", 404

# DELETE FILE RECORD
@app.route('/delete/<int:id>')
@login_required
def delete(id):
    con = sqlite3.connect('database.db')
    cur = con.cursor()
    cur.execute("DELETE FROM uploads WHERE id=?", (id,))
    con.commit()
    con.close()
    return redirect('/history')

@app.route('/preview/<filename>')
def preview_file(filename):
    full_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    print(f"Preview request for: {full_path}")
    try:
        return send_from_directory(app.config['UPLOAD_FOLDER'], filename)
    except FileNotFoundError:
        print("File NOT FOUND.")
        abort(404)

# RUN SERVER
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
