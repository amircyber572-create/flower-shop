import os
import sqlite3
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, g

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-before-deploying")
DATABASE = os.environ.get("DATABASE_PATH", "flower_shop.db")

PRODUCTS = [
    ("دسته گل رز قرمز", "ترکیبی از رزهای قرمز با بسته‌بندی شیک", 890000, "rose.jpg"),
    ("دسته گل آفتابگردان", "آفتابگردان‌های شاداب برای هدیه‌ای پرانرژی", 650000, "sunflower.jpg"),
    ("باکس گل صورتی", "ترکیب گل‌های لطیف صورتی در باکس هدیه", 1250000, "pinkbox.jpg"),
    ("دسته گل لیلیوم", "لیلیوم‌های زیبا با رایحه‌ای دلنشین", 980000, "lily.jpg"),
    ("دسته گل سفید", "ترکیبی مینیمال از گل‌های سفید و سبز", 790000, "white.jpg"),
    ("باکس گل رز", "رزهای منتخب در جعبه‌ای لوکس", 1490000, "rosebox.jpg"),
]

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(_):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()

def init_db():
    conn = sqlite3.connect(DATABASE)
    conn.execute("""CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
        description TEXT NOT NULL, price INTEGER NOT NULL, image TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT, customer TEXT NOT NULL,
        phone TEXT NOT NULL, address TEXT NOT NULL, items TEXT NOT NULL,
        total INTEGER NOT NULL, status TEXT DEFAULT 'جدید')""")
    count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    if count == 0:
        conn.executemany("INSERT INTO products(name,description,price,image) VALUES(?,?,?,?)", PRODUCTS)
    conn.commit()
    conn.close()

@app.template_filter("money")
def money(value):
    return f"{int(value):,}"

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapper

@app.route("/")
def index():
    products = db().execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    return render_template("index.html", products=products)

@app.route("/product/<int:product_id>")
def product(product_id):
    item = db().execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
    if not item:
        return redirect(url_for("index"))
    return render_template("product.html", item=item)

@app.route("/cart/add/<int:product_id>", methods=["POST"])
def add_cart(product_id):
    item = db().execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
    if not item:
        flash("محصول پیدا نشد.")
        return redirect(url_for("index"))
    cart = session.get("cart", {})
    key = str(product_id)
    cart[key] = cart.get(key, 0) + 1
    session["cart"] = cart
    flash("محصول به سبد خرید اضافه شد.")
    return redirect(request.referrer or url_for("index"))

@app.route("/cart")
def cart():
    cart_data = []
    total = 0
    for pid, qty in session.get("cart", {}).items():
        item = db().execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
        if item:
            subtotal = item["price"] * qty
            total += subtotal
            cart_data.append({"item": item, "qty": qty, "subtotal": subtotal})
    return render_template("cart.html", cart_data=cart_data, total=total)

@app.route("/cart/remove/<int:product_id>", methods=["POST"])
def remove_cart(product_id):
    cart = session.get("cart", {})
    cart.pop(str(product_id), None)
    session["cart"] = cart
    return redirect(url_for("cart"))

@app.route("/checkout", methods=["GET", "POST"])
def checkout():
    cart_data, total, names = [], 0, []
    for pid, qty in session.get("cart", {}).items():
        item = db().execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
        if item:
            total += item["price"] * qty
            names.append(f'{item["name"]} × {qty}')
    if not names:
        flash("سبد خرید شما خالی است.")
        return redirect(url_for("index"))
    if request.method == "POST":
        customer = request.form.get("customer", "").strip()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        if not customer or not phone or not address:
            flash("لطفاً همه فیلدها را کامل کنید.")
        else:
            db().execute("INSERT INTO orders(customer,phone,address,items,total) VALUES(?,?,?,?,?)",
                         (customer, phone, address, "، ".join(names), total))
            db().commit()
            session["cart"] = {}
            return render_template("success.html")
    return render_template("checkout.html", total=total)

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = os.environ.get("ADMIN_USER", "admin")
        password = os.environ.get("ADMIN_PASSWORD", "ChangeMe123!")
        if request.form.get("username") == username and request.form.get("password") == password:
            session["admin"] = True
            return redirect(url_for("admin"))
        flash("نام کاربری یا رمز عبور اشتباه است.")
    return render_template("admin_login.html")

@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect(url_for("index"))

@app.route("/admin")
@admin_required
def admin():
    products = db().execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    orders = db().execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
    return render_template("admin.html", products=products, orders=orders)

@app.route("/admin/product/add", methods=["POST"])
@admin_required
def admin_add_product():
    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()
    try:
        price = int(request.form.get("price", "0"))
    except ValueError:
        price = 0
    if name and description and price > 0:
        db().execute("INSERT INTO products(name,description,price,image) VALUES(?,?,?,?)",
                     (name, description, price, "default.jpg"))
        db().commit()
        flash("محصول اضافه شد.")
    return redirect(url_for("admin"))

@app.route("/admin/product/delete/<int:product_id>", methods=["POST"])
@admin_required
def admin_delete_product(product_id):
    db().execute("DELETE FROM products WHERE id=?", (product_id,))
    db().commit()
    return redirect(url_for("admin"))

@app.route("/admin/order/status/<int:order_id>", methods=["POST"])
@admin_required
def admin_order_status(order_id):
    status = request.form.get("status", "در حال بررسی")
    db().execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))
    db().commit()
    return redirect(url_for("admin"))

with app.app_context():
    init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
