import os
import sqlite3
import socket
from flask import Flask, request, jsonify, render_template, send_from_directory
from werkzeug.utils import secure_filename
import qrcode

# Always compute paths relative to this file so it works on any server
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__, template_folder=os.path.join(BASE_DIR, 'templates'),
            static_folder=os.path.join(BASE_DIR, 'static'))

# Configure Vercel serverless environment paths gracefully
IS_VERCEL = bool(os.environ.get('VERCEL'))

if IS_VERCEL:
    UPLOAD_FOLDER = '/tmp/uploads'
    DB_PATH = '/tmp/menu.db'
else:
    UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'uploads')
    DB_PATH = os.path.join(BASE_DIR, 'menu.db')

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024 # 16 MB max
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
ADMIN_PASSWORD = "admin123"

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    conn.execute('''
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            availability INTEGER DEFAULT 1,
            image_path TEXT,
            image_path TEXT,
            category TEXT DEFAULT 'Snacks',
            description TEXT DEFAULT ''
        )
    ''')
    try:
        conn.execute("ALTER TABLE items ADD COLUMN category TEXT DEFAULT 'Snacks'")
    except sqlite3.OperationalError:
        pass # Column might already exist
    try:
        conn.execute("ALTER TABLE items ADD COLUMN description TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass # Column might already exist
    conn.commit()
    conn.close()

# Auto-initialize database on import so PythonAnywhere runs this!
init_db()

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def generate_qr():
    # Directs all scans to your live domain!
    url = "https://delifreshinfopark.pythonanywhere.com"
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=4,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    qr_path = os.path.join('static', 'home_qr.png')
    os.makedirs('static', exist_ok=True)
    img.save(qr_path)
    print(f"Server accessible at: {url}")
    print(f"QR Code saved to: {os.path.abspath(qr_path)}")

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/static/<path:filename>')
def serve_static(filename):
    return send_from_directory('static', filename)

@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json()
    if data and data.get('password') == ADMIN_PASSWORD:
        return jsonify({"success": True, "token": ADMIN_PASSWORD})
    return jsonify({"success": False, "message": "Invalid password"}), 401

def check_auth():
    token = request.headers.get('X-Admin-Password')
    return token == ADMIN_PASSWORD

@app.route('/api/items', methods=['GET'])
def get_items():
    # If starting up inside Vercel, the DB will often be wiped. We must ensure table schema exists dynamically:
    if IS_VERCEL:
        init_db()
        
    conn = get_db_connection()
    items = conn.execute('SELECT * FROM items').fetchall()
    conn.close()
    return jsonify([dict(item) for item in items])

@app.route('/api/items', methods=['POST'])
def add_item():
    if not check_auth(): return jsonify({"error": "Unauthorized"}), 401
    name = request.form.get('name')
    price = request.form.get('price')
    availability = request.form.get('availability', 1)
    
    category = request.form.get('category', 'Snacks')
    description = request.form.get('description', '')
    
    if not name or not price:
        return jsonify({"error": "Name and price are required"}), 400
    
    image_path = None
    if 'image' in request.files:
        file = request.files['image']
        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(filepath)
            image_path = f"/static/uploads/{filename}"
            
    conn = get_db_connection()
    conn.execute('INSERT INTO items (name, price, availability, image_path, category, description) VALUES (?, ?, ?, ?, ?, ?)',
                 (name, price, availability, image_path, category, description))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/items/<int:item_id>', methods=['POST'])
def edit_item(item_id):
    if not check_auth(): return jsonify({"error": "Unauthorized"}), 401
    
    name = request.form.get('name')
    price = request.form.get('price')
    availability = request.form.get('availability')
    category = request.form.get('category')
    description = request.form.get('description')
    # Handle partial updates gracefully
    conn = get_db_connection()
    item = conn.execute('SELECT * FROM items WHERE id = ?', (item_id,)).fetchone()
    if not item:
        conn.close()
        return jsonify({"error": "Item not found"}), 404
    
    update_fields = []
    update_values = []
    
    if name is not None:
        update_fields.append("name = ?")
        update_values.append(name)
    if price is not None:
        update_fields.append("price = ?")
        update_values.append(price)
    if availability is not None:
        update_fields.append("availability = ?")
        update_values.append(availability)
    if category is not None:
        update_fields.append("category = ?")
        update_values.append(category)
    if description is not None:
        update_fields.append("description = ?")
        update_values.append(description)
        
    if 'image' in request.files:
        file = request.files['image']
        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(filepath)
            image_path = f"/static/uploads/{filename}"
            update_fields.append("image_path = ?")
            update_values.append(image_path)
            
    if update_fields:
        query = f"UPDATE items SET {', '.join(update_fields)} WHERE id = ?"
        update_values.append(item_id)
        conn.execute(query, update_values)
        conn.commit()
    conn.close()
    
    return jsonify({"success": True})

@app.route('/static/uploads/<path:filename>')
def serve_uploads(filename):
    if IS_VERCEL:
        return send_from_directory('/tmp/uploads', filename)
    else:
        return send_from_directory(os.path.join(BASE_DIR, 'static', 'uploads'), filename)

@app.route('/api/items/<int:item_id>', methods=['DELETE'])
def delete_item(item_id):
    if not check_auth(): return jsonify({"error": "Unauthorized"}), 401
    conn = get_db_connection()
    conn.execute('DELETE FROM items WHERE id = ?', (item_id,))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

if __name__ == '__main__':
    generate_qr()
    # Run the server on 0.0.0.0 so smartphones can access it on local network
    app.run(host='0.0.0.0', port=5000, debug=True)
