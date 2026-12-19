import json
import os
import time
from datetime import timedelta
from functools import wraps
from urllib.parse import urlparse

import joblib
import pandas as pd
from flask import (
    Flask, abort, redirect, render_template, request, session, url_for
)
from werkzeug.security import check_password_hash

from config import LOW_STOCK_LIMIT, SECRET_KEY, USERS
from db import get_db_connection

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(
    __name__,
    template_folder=os.path.join(BASE_DIR, "templates"),
    static_folder=os.path.join(BASE_DIR, "static"),
)

app.secret_key = SECRET_KEY
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)

model = joblib.load(os.path.join(BASE_DIR, "model.pkl"))


# ---------------- LOGIN HELPERS ----------------
# Two roles:
#   owner      -> everything (stock, reports, customers, analytics)
#   shopkeeper -> record sales and use predictions only

def current_role():
    return session.get("role")


def admin_required():
    """True when the logged-in user is the owner."""
    return current_role() == "owner"


def landing_page(role):
    return url_for("admin") if role == "owner" else url_for("dashboard")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_role():
            return redirect(url_for("admin_login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def owner_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_role():
            return redirect(url_for("admin_login", next=request.path))
        if current_role() != "owner":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def is_safe_next(target):
    if not target or not target.startswith("/") or target.startswith("//"):
        return False
    return "\\" not in target and not urlparse(target).netloc


# Block repeated wrong passwords: 5 failures in 5 minutes per IP address.
FAILED_LOGINS = {}
MAX_FAILURES = 5
LOCK_SECONDS = 300


def is_locked(ip):
    now = time.time()
    attempts = [t for t in FAILED_LOGINS.get(ip, []) if now - t < LOCK_SECONDS]
    FAILED_LOGINS[ip] = attempts
    return len(attempts) >= MAX_FAILURES


def record_failure(ip):
    FAILED_LOGINS.setdefault(ip, []).append(time.time())


@app.before_request
def same_origin_guard():
    """Reject form posts that come from another website (basic CSRF guard)."""
    if request.method == "POST":
        origin = request.headers.get("Origin") or request.headers.get("Referer")
        if origin and urlparse(origin).netloc != request.host:
            abort(400)


@app.after_request
def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    return response


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(500)
def show_error(error):
    code = getattr(error, "code", 500)
    messages = {
        400: ("Request blocked", "This request could not be verified. Please go back and try again."),
        403: ("Owner access only", "Your account can record sales and use predictions. Ask the owner for this page."),
        404: ("Page not found", "The page you are looking for does not exist."),
        500: ("Something went wrong", "The server hit an error. Please try again in a moment."),
    }
    title, message = messages.get(code, messages[500])
    return render_template("error.html", code=code, title=title, message=message), code


def log_stock_change(cursor, stock_id, action, change, before, after):
    """Write who changed stock. Never breaks the main action if the log table is missing."""
    try:
        cursor.execute("""
            INSERT INTO stock_log (
                stock_id, changed_by, action,
                quantity_change, quantity_before, quantity_after
            )
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            stock_id, session.get("username", "unknown"),
            action, change, before, after
        ))
    except Exception as error:
        app.logger.warning("stock_log not written: %s", error)


# ---------------- HOME ----------------

@app.route("/")
@login_required
def home():
    return redirect(url_for("dashboard"))


# ---------------- DASHBOARD ----------------

@app.route("/dashboard")
@login_required
def dashboard():

    connection = get_db_connection()

    if connection is None:
        return "Database connection failed"

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                COUNT(*) AS total_predictions,
                COALESCE(SUM(
                    CASE WHEN prediction = 1 THEN 1 ELSE 0 END
                ), 0) AS likely_count,
                COALESCE(SUM(
                    CASE WHEN prediction = 0 THEN 1 ELSE 0 END
                ), 0) AS unlikely_count
            FROM prediction_history
        """)

        stats = cursor.fetchone()

        cursor.execute("""
            SELECT
                DATE_FORMAT(sale_date, '%Y-%m') AS month,
                COALESCE(SUM(total_amount), 0) AS revenue
            FROM sales
            GROUP BY DATE_FORMAT(sale_date, '%Y-%m')
            ORDER BY month ASC
        """)

        monthly_sales = cursor.fetchall()

        cursor.execute("""
            SELECT
                showroom_name,
                COALESCE(SUM(total_amount), 0) AS revenue
            FROM sales
            GROUP BY showroom_name
            ORDER BY showroom_name
        """)

        showroom_data = cursor.fetchall()

        cursor.execute("""
            SELECT showroom_name, product_brand, product_name, quantity
            FROM stock
            WHERE quantity <= %s
            ORDER BY quantity ASC, product_name ASC
            LIMIT 10
        """, (LOW_STOCK_LIMIT,))

        low_stock_items = cursor.fetchall()

    except Exception as error:
        return "Dashboard Error: " + str(error)

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "dashboard.html",
        stats=stats,
        monthly_sales=monthly_sales,
        showroom_data=showroom_data,
        low_stock_items=low_stock_items
    )


# ---------------- SHOWROOM ----------------

@app.route("/showroom")
@login_required
def showroom():
    return render_template("showroom.html")


# ---------------- PRODUCTS ----------------

PRODUCT_IMAGES = {
    "mobile":  "https://images.unsplash.com/photo-1592899677977-9c10ca588bbd?w=600&h=450&fit=crop",
    "laptop":  "https://images.unsplash.com/photo-1496181133206-80ce9b88a853?w=600&h=450&fit=crop",
    "tv":      "https://images.unsplash.com/photo-1593359677879-a4bb92f829d1?w=600&h=450&fit=crop",
    "tablet":  "https://images.unsplash.com/photo-1544244015-0df4b3ffc6b0?w=600&h=450&fit=crop",
    "watch":   "https://images.unsplash.com/photo-1523275335684-37898b6baf30?w=600&h=450&fit=crop",
    "audio":   "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?w=600&h=450&fit=crop",
    "default": "https://images.unsplash.com/photo-1498049794561-7780e7231661?w=600&h=450&fit=crop",
}


def product_image(category, name=""):
    """Pick a picture from the product category (works for names like 'Smart Watches')."""
    text = f"{category} {name}".lower()

    rules = [
        ("watch", ["watch"]),
        ("tablet", ["tablet", "ipad"]),
        ("laptop", ["laptop", "notebook", "macbook"]),
        ("tv", ["television", " tv", "tv ", "smart tv"]),
        ("mobile", ["phone", "mobile", "iphone", "galaxy"]),
        ("audio", ["headphone", "earphone", "earbud", "speaker", "audio", "accessor"]),
    ]

    for key, words in rules:
        if any(word in f" {text} " for word in words):
            return PRODUCT_IMAGES[key]

    return PRODUCT_IMAGES["default"]


@app.route("/products")
@login_required
def products():

    connection = get_db_connection()

    if connection is None:
        abort(500)

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                stock_id, showroom_name, product_category,
                product_brand, product_name, quantity, unit_price
            FROM stock
            ORDER BY product_category, product_brand, product_name
        """)

        items = cursor.fetchall()

    except Exception as error:
        app.logger.error("Products error: %s", error)
        abort(500)

    finally:
        cursor.close()
        connection.close()

    for item in items:
        item["image"] = product_image(item["product_category"], item["product_name"])
        item["fallback_image"] = PRODUCT_IMAGES["default"]

    categories = sorted({item["product_category"] for item in items})

    return render_template(
        "products.html",
        items=items,
        categories=categories,
        low_stock_limit=LOW_STOCK_LIMIT
    )


# ---------------- STOCK MANAGEMENT ----------------

@app.route("/stock")
@owner_required
def stock():

    if not admin_required():
        return redirect(url_for("admin_login"))

    connection = get_db_connection()

    if connection is None:
        return "Database connection failed"

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                stock_id,
                showroom_name,
                product_category,
                product_brand,
                product_name,
                quantity,
                unit_price,
                updated_at
            FROM stock
            ORDER BY updated_at DESC
        """)

        stock_records = cursor.fetchall()

        cursor.execute("""
            SELECT
                COUNT(*) AS total_products,
                COALESCE(SUM(quantity), 0) AS total_quantity,
                COALESCE(SUM(
                    CASE WHEN quantity <= 5 THEN 1 ELSE 0 END
                ), 0) AS low_stock
            FROM stock
        """)

        stock_stats = cursor.fetchone()

    except Exception as error:
        return "Stock Error: " + str(error)

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "stock.html",
        stock_records=stock_records,
        stock_stats=stock_stats
    )


# ---------------- ADD STOCK ----------------

@app.route("/add_stock", methods=["POST"])
@owner_required
def add_stock():

    if not admin_required():
        return redirect(url_for("admin_login"))

    showroom_name = request.form.get("showroom_name")
    product_category = request.form.get("product_category")
    product_brand = request.form.get("product_brand")
    product_name = request.form.get("product_name")

    try:
        quantity = int(request.form.get("quantity", 0))
        unit_price = float(request.form.get("unit_price", 0))
    except (ValueError, TypeError):
        return "Invalid quantity or price"

    if not all([
        showroom_name,
        product_category,
        product_brand,
        product_name
    ]):
        return "Please fill all product details"

    if quantity < 0 or unit_price <= 0:
        return "Enter valid quantity and price"

    connection = get_db_connection()

    if connection is None:
        return "Database connection failed"

    cursor = connection.cursor()

    try:
        cursor.execute("""
            INSERT INTO stock (
                showroom_name,
                product_category,
                product_brand,
                product_name,
                quantity,
                unit_price
            )
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            showroom_name,
            product_category,
            product_brand,
            product_name,
            quantity,
            unit_price
        ))

        log_stock_change(
            cursor, cursor.lastrowid, "new", quantity, 0, quantity
        )

        connection.commit()

    except Exception as error:
        connection.rollback()
        return "Stock Error: " + str(error)

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("stock"))


# ---------------- UPDATE STOCK ----------------

@app.route("/update_stock", methods=["POST"])
@owner_required
def update_stock():

    if not admin_required():
        return redirect(url_for("admin_login"))

    # "add" increases the existing quantity; "remove" decreases it.
    try:
        stock_id = int(request.form.get("stock_id", "0"))
        change_quantity = int(request.form.get("quantity", "0"))
    except (ValueError, TypeError):
        return "Invalid stock ID or quantity. Enter a whole number."

    action = request.form.get("action", "add").strip().lower()

    if stock_id <= 0:
        return "Invalid stock ID."

    if change_quantity <= 0:
        return "Please enter a quantity greater than zero."

    if action not in ("add", "remove"):
        return "Invalid stock action. Choose Add or Remove."

    connection = get_db_connection()
    if connection is None:
        return "Database connection failed."

    cursor = connection.cursor()

    try:
        cursor.execute(
            "SELECT quantity FROM stock WHERE stock_id = %s FOR UPDATE",
            (stock_id,)
        )
        record = cursor.fetchone()

        if record is None:
            connection.rollback()
            return "Stock ID not found."

        current_quantity = int(record[0])

        if action == "add":
            new_quantity = current_quantity + change_quantity
        else:
            if change_quantity > current_quantity:
                connection.rollback()
                return (
                    f"Cannot remove {change_quantity}. "
                    f"Only {current_quantity} items are available."
                )
            new_quantity = current_quantity - change_quantity

        cursor.execute("""
            UPDATE stock
            SET quantity = %s,
                updated_at = CURRENT_TIMESTAMP
            WHERE stock_id = %s
        """, (new_quantity, stock_id))

        log_stock_change(
            cursor, stock_id, action,
            change_quantity, current_quantity, new_quantity
        )

        connection.commit()

    except Exception as error:
        connection.rollback()
        return "Stock Update Error: " + str(error)

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("stock"))


# ---------------- SALES PAGE ----------------

@app.route("/sales")
@login_required
def sales():

    connection = get_db_connection()

    if connection is None:
        return "Database connection failed"

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                stock_id,
                showroom_name,
                product_category,
                product_brand,
                product_name,
                quantity,
                unit_price
            FROM stock
            WHERE quantity > 0
            ORDER BY showroom_name, product_name
        """)

        stock_products = cursor.fetchall()

    except Exception as error:
        return "Sales Page Error: " + str(error)

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "sales.html",
        stock_products=stock_products
    )


# ---------------- ADD SALE ----------------

@app.route("/add_sale", methods=["POST"])
@login_required
def add_sale():

    showroom_name = request.form.get("showroom_name")
    product_category = request.form.get("product_category")
    product_brand = request.form.get("product_brand")
    product_name = request.form.get("product_name")

    try:
        quantity = int(request.form.get("quantity", 0))
        unit_price = float(request.form.get("unit_price", 0))
    except (ValueError, TypeError):
        return "Invalid quantity or price"

    if not all([
        showroom_name,
        product_category,
        product_brand,
        product_name
    ]):
        return "Please select a valid stock product"

    if quantity <= 0 or unit_price <= 0:
        return "Quantity and price must be greater than zero"

    connection = get_db_connection()

    if connection is None:
        return "Database connection failed"

    cursor = connection.cursor()

    try:
        cursor.execute("""
            SELECT stock_id, quantity, unit_price
            FROM stock
            WHERE showroom_name = %s
              AND product_category = %s
              AND LOWER(TRIM(product_brand)) = LOWER(TRIM(%s))
              AND LOWER(TRIM(product_name)) = LOWER(TRIM(%s))
            FOR UPDATE
        """, (
            showroom_name,
            product_category,
            product_brand,
            product_name
        ))

        stock_record = cursor.fetchone()

        if stock_record is None:
            connection.rollback()
            return "Product not found in selected showroom stock."

        stock_id, available_quantity, stock_price = stock_record

        if available_quantity < quantity:
            connection.rollback()
            return (
                f"Insufficient stock! Available: {available_quantity}, "
                f"Requested: {quantity}"
            )

        unit_price = float(stock_price)
        total_amount = quantity * unit_price

        cursor.execute("""
            INSERT INTO sales (
                showroom_name,
                product_name,
                product_brand,
                product_category,
                quantity,
                unit_price,
                total_amount,
                sale_date
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, CURDATE())
        """, (
            showroom_name,
            product_name,
            product_brand,
            product_category,
            quantity,
            unit_price,
            total_amount
        ))

        cursor.execute("""
            UPDATE stock
            SET quantity = quantity - %s
            WHERE stock_id = %s
              AND quantity >= %s
        """, (
            quantity,
            stock_id,
            quantity
        ))

        if cursor.rowcount != 1:
            raise Exception("Stock update failed. Please try again.")

        connection.commit()

    except Exception as error:
        connection.rollback()
        return "Error adding sale: " + str(error)

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("sales"))


# ---------------- SALES HISTORY ----------------

@app.route("/sales_history")
@login_required
def sales_history():

    connection = get_db_connection()

    if connection is None:
        return "Database connection failed"

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT *
            FROM sales
            ORDER BY sale_date DESC
        """)

        records = cursor.fetchall()

        cursor.execute("""
            SELECT
                COUNT(*) AS total_records,
                COALESCE(SUM(quantity), 0) AS total_products,
                COALESCE(SUM(total_amount), 0) AS revenue
            FROM sales
        """)

        stats = cursor.fetchone()

        total_revenue = float(stats["revenue"] or 0)
        total_records = int(stats["total_records"] or 0)
        total_products = int(stats["total_products"] or 0)

    except Exception as error:
        return "Sales History Error: " + str(error)

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "sales_history.html",
        records=records,
        stats=stats,
        total_revenue=total_revenue,
        total_records=total_records,
        total_products=total_products
    )


# ---------------- SALES ANALYTICS ----------------

@app.route("/sales_analytics")
@owner_required
def sales_analytics():

    connection = get_db_connection()

    if connection is None:
        return "Database connection failed"

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                COUNT(*) AS total_orders,
                COALESCE(SUM(quantity), 0) AS total_products,
                COALESCE(SUM(total_amount), 0) AS total_revenue
            FROM sales
        """)

        stats = cursor.fetchone()

        cursor.execute("""
            SELECT
                showroom_name,
                COALESCE(SUM(total_amount), 0) AS revenue
            FROM sales
            GROUP BY showroom_name
        """)

        showroom_data = cursor.fetchall()

        cursor.execute("""
            SELECT
                product_category,
                COALESCE(SUM(total_amount), 0) AS revenue
            FROM sales
            GROUP BY product_category
        """)

        category_data = cursor.fetchall()

        cursor.execute("""
            SELECT
                product_brand,
                COALESCE(SUM(total_amount), 0) AS revenue
            FROM sales
            GROUP BY product_brand
        """)

        brand_data = cursor.fetchall()

        cursor.execute("""
            SELECT
                DATE_FORMAT(sale_date, '%Y-%m') AS month,
                COALESCE(SUM(total_amount), 0) AS revenue
            FROM sales
            GROUP BY DATE_FORMAT(sale_date, '%Y-%m')
            ORDER BY month ASC
        """)

        monthly_data = cursor.fetchall()

    except Exception as error:
        return "Sales Analytics Error: " + str(error)

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "sales_analytics.html",
        stats=stats,
        showroom_data=showroom_data,
        category_data=category_data,
        brand_data=brand_data,
        monthly_data=monthly_data
    )


# ---------------- AI RECOMMENDATION ----------------

@app.route("/recommendation")
@login_required
def recommendation():

    connection = get_db_connection()

    if connection is None:
        return "Database connection failed"

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                st.stock_id,
                st.showroom_name,
                st.product_name,
                st.product_brand,
                st.product_category,
                st.unit_price,
                st.quantity,
                COALESCE(SUM(sa.quantity), 0) AS units_sold,
                COALESCE(SUM(sa.total_amount), 0) AS revenue
            FROM stock st

            LEFT JOIN sales sa
                ON sa.showroom_name = st.showroom_name
                AND LOWER(TRIM(sa.product_name)) =
                    LOWER(TRIM(st.product_name))
                AND LOWER(TRIM(sa.product_brand)) =
                    LOWER(TRIM(st.product_brand))

            WHERE st.quantity > 0

            GROUP BY
                st.stock_id,
                st.showroom_name,
                st.product_name,
                st.product_brand,
                st.product_category,
                st.unit_price,
                st.quantity

            ORDER BY units_sold DESC, st.quantity DESC
            LIMIT 12
        """)

        recommendations = cursor.fetchall()

    except Exception as error:
        return "Recommendation Error: " + str(error)

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "recommendation.html",
        recommendations=recommendations
    )




# ---------------- KAGGLE DATASET VIEWER ----------------

@app.route("/dataset")
@owner_required
def dataset():

    # Load the original CSV file from the project folder.
    dataset_path = os.path.join(app.root_path, "dataset.csv")

    if not os.path.exists(dataset_path):
        return (
            "Dataset file not found. Please place dataset.csv "
            "inside the Electronics_Showroom project folder."
        ), 404

    try:
        df = pd.read_csv(dataset_path)

        total_records = len(df)

        # Pagination: show 50 records on each page.
        try:
            page = int(request.args.get("page", 1))
        except (ValueError, TypeError):
            page = 1

        per_page = 50
        total_pages = max(1, (total_records + per_page - 1) // per_page)

        # Keep the requested page within the valid range.
        page = max(1, min(page, total_pages))

        start = (page - 1) * per_page
        end = start + per_page

        records = (
            df.iloc[start:end]
            .fillna("")
            .to_dict(orient="records")
        )

        columns = df.columns.tolist()

        return render_template(
            "dataset.html",
            records=records,
            columns=columns,
            page=page,
            total_pages=total_pages,
            total_records=total_records
        )

    except Exception as error:
        return "Dataset Viewer Error: " + str(error), 500


# ---------------- PREDICTION PAGE ----------------

@app.route("/prediction")
@login_required
def prediction():
    return render_template("prediction.html")


# ---------------- AI PREDICTION ----------------

@app.route("/predict", methods=["POST"])
@login_required
def predict():

    connection = None
    cursor = None

    try:
        customer_name = request.form.get("customer_name", "").strip()
        phone = request.form.get("phone", "").strip()

        product_category = request.form.get("product_category")
        product_brand = request.form.get("product_brand")

        product_price = float(request.form.get("product_price"))
        customer_age = int(request.form.get("customer_age"))
        customer_gender = int(request.form.get("customer_gender"))
        purchase_frequency = int(request.form.get("purchase_frequency"))
        customer_satisfaction = int(
            request.form.get("customer_satisfaction")
        )

        if not customer_name or not phone:
            return "Customer name and phone number are required"

        if not phone.isdigit() or len(phone) != 10:
            return "Enter a valid 10-digit phone number"

        if customer_gender not in [0, 1]:
            return "Invalid customer gender"

        if product_price <= 0:
            return "Product price must be greater than zero"

        if not 18 <= customer_age <= 100:
            return "Enter a valid customer age"

        if purchase_frequency < 0:
            return "Invalid purchase frequency"

        if customer_satisfaction not in [1, 2, 3, 4, 5]:
            return "Invalid customer satisfaction"

        gender_text = "Male" if customer_gender == 0 else "Female"

        input_data = pd.DataFrame([{
            "ProductCategory": product_category,
            "ProductBrand": product_brand,
            "ProductPrice": product_price,
            "CustomerAge": customer_age,
            "CustomerGender": customer_gender,
            "PurchaseFrequency": purchase_frequency,
            "CustomerSatisfaction": customer_satisfaction
        }])

        result = int(model.predict(input_data)[0])

        probabilities = model.predict_proba(input_data)[0]
        classes = list(model.classes_)

        purchase_probability = float(
            probabilities[classes.index(1)]
        ) * 100

        purchase_probability = round(purchase_probability, 2)

        if result == 1:
            prediction_result = "Likely to Purchase"
        else:
            prediction_result = "Unlikely to Purchase"

        connection = get_db_connection()

        if connection is None:
            return "Database connection failed"

        cursor = connection.cursor()

        cursor.execute("""
            SELECT customer_id
            FROM customers
            WHERE phone = %s
        """, (phone,))

        existing_customer = cursor.fetchone()

        if existing_customer:

            customer_id = existing_customer[0]

            cursor.execute("""
                UPDATE customers
                SET customer_name = %s,
                    customer_age = %s,
                    customer_gender = %s
                WHERE customer_id = %s
            """, (
                customer_name,
                customer_age,
                gender_text,
                customer_id
            ))

        else:

            cursor.execute("""
                INSERT INTO customers (
                    customer_name,
                    phone,
                    customer_age,
                    customer_gender
                )
                VALUES (%s, %s, %s, %s)
            """, (
                customer_name,
                phone,
                customer_age,
                gender_text
            ))

            customer_id = cursor.lastrowid

        cursor.execute("""
            INSERT INTO prediction_history (
                customer_id,
                product_category,
                product_brand,
                product_price,
                customer_age,
                customer_gender,
                purchase_frequency,
                customer_satisfaction,
                prediction,
                purchase_probability
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            customer_id,
            product_category,
            product_brand,
            product_price,
            customer_age,
            customer_gender,
            purchase_frequency,
            customer_satisfaction,
            result,
            purchase_probability
        ))

        connection.commit()

        return render_template(
            "prediction.html",
            prediction_result=prediction_result,
            purchase_probability=purchase_probability
        )

    except Exception as error:

        if connection:
            connection.rollback()

        return "Prediction Error: " + str(error)

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()


# ---------------- PREDICTION HISTORY ----------------

@app.route("/history")
@login_required
def history():

    connection = get_db_connection()

    if connection is None:
        return "Database connection failed"

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                id,
                customer_id,
                product_category,
                product_brand,
                product_price,
                customer_age,
                customer_gender,
                purchase_frequency,
                customer_satisfaction,
                prediction,
                purchase_probability,

                CASE
                    WHEN prediction = 1
                    THEN 'Likely to Purchase'
                    ELSE 'Unlikely to Purchase'
                END AS prediction_result,

                created_at AS prediction_date

            FROM prediction_history
            ORDER BY created_at DESC
        """)

        records = cursor.fetchall()

        cursor.execute("""
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(
                    CASE WHEN prediction = 1 THEN 1 ELSE 0 END
                ), 0) AS likely_count,
                COALESCE(SUM(
                    CASE WHEN prediction = 0 THEN 1 ELSE 0 END
                ), 0) AS unlikely_count
            FROM prediction_history
        """)

        stats = cursor.fetchone()

    except Exception as error:
        return "History Error: " + str(error)

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "history.html",
        records=records,
        stats=stats
    )


# ---------------- REPORTS ----------------

@app.route("/reports")
@owner_required
def reports():

    connection = get_db_connection()

    if connection is None:
        return "Database connection failed"

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                COUNT(*) AS total_orders,
                COALESCE(SUM(quantity), 0) AS total_products,
                COALESCE(SUM(total_amount), 0) AS total_revenue,
                COALESCE(AVG(total_amount), 0) AS average_order_value
            FROM sales
        """)

        stats = cursor.fetchone()

        cursor.execute("""
            SELECT
                showroom_name,
                COUNT(*) AS total_orders,
                COALESCE(SUM(quantity), 0) AS total_products,
                COALESCE(SUM(total_amount), 0) AS revenue
            FROM sales
            GROUP BY showroom_name
        """)

        showroom_data = cursor.fetchall()

        cursor.execute("""
            SELECT
                product_category,
                COALESCE(SUM(total_amount), 0) AS revenue
            FROM sales
            GROUP BY product_category
        """)

        category_data = cursor.fetchall()

        cursor.execute("""
            SELECT
                DATE_FORMAT(sale_date, '%Y-%m') AS month,
                COALESCE(SUM(total_amount), 0) AS revenue
            FROM sales
            GROUP BY DATE_FORMAT(sale_date, '%Y-%m')
            ORDER BY month ASC
        """)

        monthly_data = cursor.fetchall()

        cursor.execute("""
            SELECT
                sale_id,
                showroom_name,
                product_name,
                product_brand,
                quantity,
                unit_price,
                total_amount,
                sale_date
            FROM sales
            ORDER BY sale_date DESC, sale_id DESC
            LIMIT 10
        """)

        recent_records = cursor.fetchall()

    except Exception as error:
        return "Reports Error: " + str(error)

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "reports.html",
        stats=stats,
        showroom_data=showroom_data,
        category_data=category_data,
        monthly_data=monthly_data,
        recent_records=recent_records
    )


# ---------------- ADMIN LOGIN ----------------

@app.route("/admin-login", methods=["GET", "POST"])
def admin_login():

    if current_role():
        return redirect(landing_page(current_role()))

    error = None
    next_url = request.values.get("next", "")

    if request.method == "POST":

        ip = request.remote_addr or "unknown"

        if is_locked(ip):
            error = "Too many wrong attempts. Please wait 5 minutes and try again."

        else:
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            user = USERS.get(username)

            if user and check_password_hash(user["hash"], password):

                FAILED_LOGINS.pop(ip, None)
                session.clear()
                session.permanent = True
                session["role"] = user["role"]
                session["username"] = username

                if is_safe_next(next_url):
                    return redirect(next_url)

                return redirect(landing_page(user["role"]))

            record_failure(ip)
            error = "Invalid username or password. Please try again."

    return render_template(
        "admin_login.html",
        error=error,
        next_url=next_url
    )


# ---------------- LOGOUT ----------------

@app.route("/admin-logout")
def admin_logout():

    session.clear()

    return redirect(url_for("admin_login"))


# ---------------- ADMIN DASHBOARD ----------------

@app.route("/admin")
@owner_required
def admin():

    if not admin_required():
        return redirect(url_for("admin_login"))

    connection = get_db_connection()

    if connection is None:
        return "Database connection failed"

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                COUNT(*) AS total_orders,
                COALESCE(SUM(quantity), 0) AS total_products,
                COALESCE(SUM(total_amount), 0) AS total_revenue
            FROM sales
        """)

        sales_stats = cursor.fetchone()

        cursor.execute("""
            SELECT
                COUNT(*) AS total_predictions,
                COALESCE(SUM(
                    CASE WHEN prediction = 1 THEN 1 ELSE 0 END
                ), 0) AS likely_count,
                COALESCE(SUM(
                    CASE WHEN prediction = 0 THEN 1 ELSE 0 END
                ), 0) AS unlikely_count
            FROM prediction_history
        """)

        prediction_stats = cursor.fetchone()

        cursor.execute("""
            SELECT
                showroom_name,
                COUNT(*) AS total_orders,
                COALESCE(SUM(total_amount), 0) AS revenue
            FROM sales
            GROUP BY showroom_name
        """)

        showroom_data = cursor.fetchall()

        cursor.execute("""
            SELECT
                sale_id,
                showroom_name,
                product_name,
                product_brand,
                quantity,
                total_amount,
                sale_date
            FROM sales
            ORDER BY sale_date DESC
            LIMIT 10
        """)

        recent_sales = cursor.fetchall()

    except Exception as error:
        return "Admin Error: " + str(error)

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "admin.html",
        sales_stats=sales_stats,
        prediction_stats=prediction_stats,
        showroom_data=showroom_data,
        recent_sales=recent_sales
    )


# ---------------- CUSTOMERS ----------------

@app.route("/customers")
@owner_required
def customers():

    connection = get_db_connection()

    if connection is None:
        return "Database connection failed"

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                c.customer_id,
                c.customer_name,
                c.phone,
                c.customer_age,
                c.customer_gender,
                COUNT(p.customer_id) AS total_predictions,
                MAX(p.created_at) AS last_activity
            FROM customers c
            LEFT JOIN prediction_history p
                ON c.customer_id = p.customer_id
            GROUP BY
                c.customer_id,
                c.customer_name,
                c.phone,
                c.customer_age,
                c.customer_gender
            ORDER BY last_activity DESC
        """)

        customer_records = cursor.fetchall()

        cursor.execute("""
            SELECT COUNT(*) AS total_customers
            FROM customers
        """)

        customer_stats = cursor.fetchone()

        cursor.execute("""
            SELECT COUNT(*) AS total_predictions
            FROM prediction_history
            WHERE customer_id IS NOT NULL
        """)

        prediction_stats = cursor.fetchone()

    except Exception as error:
        return "Customers Error: " + str(error)

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "customers.html",
        customers=customer_records,
        total_customers=customer_stats["total_customers"],
        total_predictions=prediction_stats["total_predictions"]
    )


# ---------------- RUN APPLICATION ----------------



# ---------------- STOCK LOG ----------------

@app.route("/stock-log")
@owner_required
def stock_log():

    connection = get_db_connection()

    if connection is None:
        abort(500)

    cursor = connection.cursor(dictionary=True)
    records = []
    log_ready = True

    try:
        cursor.execute("""
            SELECT
                l.log_id, l.changed_at, l.changed_by, l.action,
                l.quantity_change, l.quantity_before, l.quantity_after,
                s.product_brand, s.product_name, s.showroom_name
            FROM stock_log l
            LEFT JOIN stock s ON s.stock_id = l.stock_id
            ORDER BY l.log_id DESC
            LIMIT 200
        """)
        records = cursor.fetchall()

    except Exception:
        log_ready = False

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "stock_log.html", records=records, log_ready=log_ready
    )


# ---------------- MODEL INSIGHTS ----------------

@app.route("/model-insights")
@owner_required
def model_insights():

    metrics_path = os.path.join(BASE_DIR, "static", "model_metrics.json")
    metrics = None

    if os.path.exists(metrics_path):
        with open(metrics_path, encoding="utf-8") as file:
            metrics = json.load(file)

    return render_template("model_insights.html", metrics=metrics)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)
