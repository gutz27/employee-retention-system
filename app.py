from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify, send_file
import joblib
import numpy as np
import mysql.connector
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
import json  # For report_data
from io import BytesIO
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.pdfbase.pdfmetrics import stringWidth
from datetime import datetime
import csv
from werkzeug.utils import secure_filename
import sys
import pandas as pd

app = Flask(__name__)
app.secret_key = 'your_secret_key_here'  # Replace with a strong random string!

model = joblib.load("employee_attrition_model_v3.pkl")

DB_CONFIG = {
    'host': 'localhost',
    'user': 'root',
    'password': '',
    'database': 'employee_retention_system'
}

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

class User(UserMixin):
    def __init__(self, id, username, full_name):
        self.id = id
        self.username = username
        self.full_name = full_name

def get_db_connection():
    return mysql.connector.connect(**DB_CONFIG)

@login_manager.user_loader
def load_user(user_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT id, username, full_name FROM users WHERE id = %s", (user_id,))
    user = cursor.fetchone()
    cursor.close()
    conn.close()
    if user:
        return User(user['id'], user['username'], user['full_name'])
    return None

def fetch_employees():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM employees ORDER BY date_added DESC")
    employees = cursor.fetchall()
    cursor.close()
    conn.close()
    return employees

def insert_employee(data):
    conn = get_db_connection()
    cursor = conn.cursor()
    add_emp = ("INSERT INTO employees "
               "(employee_id, employee_name, age, gender, education, experience, performance, years_at_company, wlb, promotion, overtime, "
               "job_satisfaction, env_satisfaction, job_involvement, relationship_satisfaction, marital_status, monthly_income, distance, num_companies, over18) "
               "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)")
    emp_id = "EMP" + str(np.random.randint(100000, 999999))
    emp_data = (
        emp_id,
        data['employee_name'],
        data['age'],
        data['gender'],
        data['education'],
        data['experience'],
        data['performance'],
        data['years_at_company'],
        data['wlb'],
        data['promotion'],
        data['overtime'],
        data['job_satisfaction'],
        data['env_satisfaction'],
        data['job_involvement'],
        data['relationship_satisfaction'],
        data['marital_status'],
        data['monthly_income'],
        data['distance'],
        data['num_companies'],
        data.get('over18', 'Y')
    )
    cursor.execute(add_emp, emp_data)
    conn.commit()
    cursor.close()
    conn.close()

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM users WHERE username = %s", (username,))
        user = cursor.fetchone()
        cursor.close()
        conn.close()
        if user and check_password_hash(user['password_hash'], password):
            user_obj = User(user['id'], user['username'], user['full_name'])
            login_user(user_obj)
            log_activity(user_obj.id, "Logged in")
            flash("Logged in successfully.", "success")
            return redirect(url_for("dashboard"))   # <-- Redirect to dashboard
        else:
            flash("Invalid username or password.", "danger")
    return render_template("login.html")

@app.route("/logout")
@login_required
def logout():
    if current_user.is_authenticated:
        log_activity(current_user.id, "Logged out")
    logout_user()
    flash("Logged out.", "info")
    return redirect(url_for("login"))

@app.route("/")
@login_required
def home():
    return redirect(url_for("dashboard"))

@app.route("/dashboard")
@login_required
def dashboard():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT COUNT(*) AS total_employees FROM employees")
    total_employees = cursor.fetchone()["total_employees"]
    cursor.execute("SELECT COUNT(*) AS male_count FROM employees WHERE gender='Male'")
    male_count = cursor.fetchone()["male_count"]
    cursor.execute("SELECT COUNT(*) AS female_count FROM employees WHERE gender='Female'")
    female_count = cursor.fetchone()["female_count"]
    cursor.execute("SELECT AVG(years_at_company) AS avg_years_at_company FROM employees")
    avg_years_at_company = round(cursor.fetchone()["avg_years_at_company"] or 0, 2)
    # Education level counts
    cursor.execute("SELECT education, COUNT(*) as count FROM employees GROUP BY education")
    edu_counts = {row['education']: row['count'] for row in cursor.fetchall()}
    cursor.execute("SELECT monthly_income, COUNT(*) as count FROM employees GROUP BY monthly_income")
    # normalize DB enum ('Low'/'High') to numeric keys used by templates/model (Low=0, High=1)
    income_rows = cursor.fetchall()
    income_counts = {0: 0, 1: 0}
    for row in income_rows:
        val = row.get('monthly_income')
        cnt = int(row.get('count', 0))
        if isinstance(val, str):
            key = 1 if val.strip().lower() == 'high' else 0
        else:
            try:
                key = int(val)
            except Exception:
                key = 0
        income_counts[key] = cnt
    # years_at_companys histogram data
    cursor.execute("SELECT years_at_company FROM employees")
    years_at_company_list = [row['years_at_company'] for row in cursor.fetchall()]

    # Performance rating counts
    cursor.execute("SELECT performance, COUNT(*) as count FROM employees GROUP BY performance")
    performance_counts = {row['performance']: row['count'] for row in cursor.fetchall()}

    # Work-life balance counts
    cursor.execute("SELECT wlb, COUNT(*) as count FROM employees GROUP BY wlb")
    wlb_counts = {row['wlb']: row['count'] for row in cursor.fetchall()}

    analytics = {
        "total_employees": total_employees,
        "male_count": male_count,
        "female_count": female_count,
        "avg_years_at_company": avg_years_at_company,
        "edu_counts": edu_counts,
        "income_counts": income_counts,
        "years_at_company_list": years_at_company_list,
        "performance_counts": performance_counts,
        "wlb_counts": wlb_counts
    }
    cursor.close()
    conn.close()
    return render_template("dashboard.html", user=current_user, analytics=analytics)

@app.route("/index", methods=["GET", "POST"])
@login_required
def index():
    if request.method == "POST":
        employee_name = request.form["employee_name"]
        age = int(request.form["age"])
        gender = request.form["gender"]
        education = int(request.form["education"])
        experience = int(request.form["experience"])
        performance = int(request.form["performance"])
        years_at_company = int(request.form["years_at_company"])
        wlb = int(request.form["wlb"])
        promotion = int(request.form["promotion"])
        overtime = request.form["overtime"]
        job_satisfaction = int(request.form["job_satisfaction"])
        env_satisfaction = int(request.form["env_satisfaction"])
        job_involvement = int(request.form["job_involvement"])
        relationship_satisfaction = int(request.form["relationship_satisfaction"])
        marital_status = request.form["marital_status"]
        # monthly_income is stored in the DB as ENUM('Low','High') — keep as string
        monthly_income = request.form["monthly_income"]
        distance = int(request.form["distance"])
        num_companies = int(request.form["num_companies"])
        over18 = request.form.get("over18", "Y")

        insert_employee({
            'employee_name': employee_name,
            'age': age,
            'gender': gender,
            'education': education,
            'experience': experience,
            'performance': performance,
            'years_at_company': years_at_company,
            'wlb': wlb,
            'promotion': promotion,
            'overtime': overtime,
            'job_satisfaction': job_satisfaction,
            'env_satisfaction': env_satisfaction,
            'job_involvement': job_involvement,
            'relationship_satisfaction': relationship_satisfaction,
            'marital_status': marital_status,
            'monthly_income': monthly_income,
            'distance': distance,
            'num_companies': num_companies,
            'over18': over18
        })
        log_activity(current_user.id, f"Added employee: {employee_name}")
        flash("Employee added.", "success")
        return redirect(url_for("index"))
    employees = fetch_employees()
    return render_template("index.html", employees=employees)
    

@app.route("/update", methods=["POST"])
@login_required
def update():
    data = request.get_json()
    row_id = data.get("row")
    field = data.get("field")
    value = data.get("value")

    # Validate field name against allowed columns
    allowed_fields = [
        "employee_name", "age", "gender", "education", "experience", "performance",
        "years_at_company", "wlb", "promotion", "overtime", "job_satisfaction", "env_satisfaction",
        "job_involvement", "relationship_satisfaction", "marital_status", "monthly_income",
        "distance", "num_companies", "over18"
    ]
    if field not in allowed_fields:
        return jsonify({"success": False, "error": "Invalid field"})

    # Optional: type conversion for integer fields
    int_fields = [
        "age", "education", "experience", "performance", "years_at_company", "wlb", "promotion",
        "job_satisfaction", "env_satisfaction", "job_involvement", "relationship_satisfaction",
        "monthly_income", "distance", "num_companies"
    ]
    if field in int_fields:
        try:
            value = int(value)
        except ValueError:
            return jsonify({"success": False, "error": "Invalid value type"})

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(f"UPDATE employees SET {field} = %s WHERE id = %s", (value, row_id))
        conn.commit()
        cursor.close()
        conn.close()
        return jsonify({"success": True})
    except Exception as e:
        cursor.close()
        conn.close()
        return jsonify({"success": False, "error": str(e)})

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        full_name = request.form["full_name"]
        email = request.form["email"]

        password_hash = generate_password_hash(password)

        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO users (username, password_hash, full_name, email) VALUES (%s, %s, %s, %s)",
                (username, password_hash, full_name, email)
            )
            conn.commit()
            cursor.close()
            conn.close()
            flash("Registration successful. Please log in.", "success")
            return redirect(url_for("login"))
        except mysql.connector.IntegrityError:
            flash("Username or email already exists.", "danger")
        except Exception as e:
            flash(f"Error: {e}", "danger")
    return render_template("register.html")

@app.route("/predict", methods=["GET", "POST"])
@login_required
def predict():
    gender = request.args.get("gender")
    sort = request.args.get("sort", "employee_name")
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    query = "SELECT * FROM employees"
    params = []
    if gender:
        query += " WHERE gender = %s"
        params.append(gender)
    query += f" ORDER BY {sort}"
    cursor.execute(query, tuple(params))
    employees = cursor.fetchall()
    cursor.close()
    conn.close()
    predictions = []
    prediction_group_id = None
    if request.method == "POST":
        selected_ids = request.form.getlist("selected_employees")
        marital_status_map = {"Single": 0, "Married": 1, "Divorced": 2, "Widowed": 3}

        features_rows = []
        emp_refs = []
        for emp_id in selected_ids:
            emp = next((e for e in employees if str(e['id']) == str(emp_id)), None)
            if not emp:
                continue
            # build feature row in the exact order your model expects
            features_rows.append([
                emp['age'],
                1 if emp['gender'] == "Male" else 0,
                emp['education'],
                emp.get('experience', 0),
                emp.get('performance', 0),
                emp.get('years_at_company', 0),
                emp.get('wlb', 0),
                emp.get('promotion', 0),
                1 if str(emp.get('overtime', '')).lower() in ('yes', 'y', 'true', '1') else 0,
                emp.get('job_satisfaction', 0),
                emp.get('env_satisfaction', 0),
                emp.get('job_involvement', 0),
                emp.get('relationship_satisfaction', 0),
                marital_status_map.get(emp.get('marital_status', ''), 0),
                1 if str(emp.get('monthly_income', '')).lower() == 'high' else 0,  # <-- Low=0, High=1
                emp.get('distance', 0),
                emp.get('num_companies', 0),
                1 if str(emp.get('over18', 'Y')).lower() in ('y', 'yes', '1', 'true') else 0
            ])

            emp_refs.append(emp)

        predictions = []
        prediction_group_id = None
        if features_rows:
            # determine column names (use model.feature_names_in_ if available)
            if hasattr(model, "feature_names_in_"):
                cols = list(model.feature_names_in_)
            else:
                cols = ["age","gender_enc","education","experience","performance","years_at_company","wlb",
                        "promotion","overtime_enc","job_satisfaction","env_satisfaction",
                        "job_involvement","relationship_satisfaction","marital_status_enc",
                        "monthly_income","distance","num_companies","over18_enc"]

            X = pd.DataFrame(features_rows, columns=cols)
            preds = model.predict(X)
            probas = model.predict_proba(X)

            for i, emp in enumerate(emp_refs):
                raw = preds[i]
                if raw == 1 or str(raw) == '1' or str(raw).lower() == 'leave':
                    label = "Leave"
                else:
                    label = "Stay"
                confidence = round(max(probas[i]) * 100, 1)
                predictions.append({
                    "employee_name": emp.get("employee_name") or "",
                    "employee_id": emp.get("employee_id") or "",
                    "employee_db_id": emp.get("id"),   # DB PK for saving
                    "result": label,
                    "confidence": confidence,
                    "score": float(max(probas[i]))    # store probability/score
                })

            # Create prediction group and save predictions to DB so generate_reports button can use it
            conn2 = get_db_connection()
            cursor2 = conn2.cursor()
            try:
                cursor2.execute(
                    "INSERT INTO prediction_groups (run_by, remarks) VALUES (%s, %s)",
                    (current_user.id, "Batch prediction")
                )
                conn2.commit()
                prediction_group_id = cursor2.lastrowid

                insert_sql = """
                    INSERT INTO predictions
                    (prediction_group_id, employee_id, predicted_retention, prediction_score, predicted_by)
                    VALUES (%s, %s, %s, %s, %s)
                """
                for p in predictions:
                    cursor2.execute(
                        insert_sql,
                        (
                            prediction_group_id,
                            p["employee_db_id"],
                            p["result"],
                            p["score"],
                            current_user.id
                        )
                    )
                conn2.commit()
            except Exception as e:
                conn2.rollback()
                print("Error saving prediction group:", e)
            finally:
                cursor2.close()
                conn2.close()

            # remove helper employee_db_id and score before sending to template
            for p in predictions:
                p.pop("employee_db_id", None)
                p.pop("score", None)

        # render template with predictions and the new group id
        return render_template("predict.html", employees=employees, predictions=predictions, prediction_group_id=prediction_group_id)
    return render_template(
        "predict.html",
        employees=employees,
        predictions=predictions,
        prediction_group_id=prediction_group_id
    )

@app.route("/prediction_history", methods=["GET"])
@login_required
def prediction_history():
    group_id = request.args.get("group_id", type=int)
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if group_id:
        # Show predictions in a specific group
        cursor.execute("""
            SELECT g.id, g.run_at, g.run_by, g.remarks, u.full_name AS run_by_name
            FROM prediction_groups g
            LEFT JOIN users u ON g.run_by = u.id
            WHERE g.id = %s
        """, (group_id,))
        selected_group = cursor.fetchone()

        cursor.execute("""
            SELECT p.id, p.employee_id, e.employee_name, p.predicted_retention, p.prediction_score, p.predicted_at
            FROM predictions p
            LEFT JOIN employees e ON p.employee_id = e.id
            WHERE p.prediction_group_id = %s
            ORDER BY p.predicted_at
        """, (group_id,))
        predictions = cursor.fetchall()
        cursor.close()
        conn.close()
        return render_template(
            "prediction_history.html",
            group_selected=True,
            selected_group=selected_group,
            predictions=predictions,
            datetime=datetime
        )
    else:
        # Show all prediction groups
        cursor.execute("""
            SELECT
                g.id,
                g.run_at,
                g.run_by,
                g.remarks,
                u.full_name AS run_by_name,
                (SELECT COUNT(*) FROM predictions p WHERE p.prediction_group_id = g.id) AS num_predictions
            FROM prediction_groups g
            LEFT JOIN users u ON g.run_by = u.id
            ORDER BY g.run_at DESC
        """)
        prediction_groups = cursor.fetchall()
        cursor.close()
        conn.close()
        return render_template(
            "prediction_history.html",
            group_selected=False,
            prediction_groups=prediction_groups,
            datetime=datetime
        )

@app.route("/generate_reports", methods=["GET", "POST"])
@login_required
def generate_reports():
    if request.method == "GET":
        group_id = request.args.get("group_id", type=int)
        predictions = []
        if group_id:
            conn = get_db_connection()
            cursor = conn.cursor(dictionary=True)
            cursor.execute("""
                SELECT 
                    p.id,
                    p.employee_id,
                    e.employee_id as employee_code,
                    e.employee_name,
                    p.predicted_retention,
                    p.prediction_score,
                    p.predicted_at,
                    p.predicted_by,
                    u.full_name AS predicted_by_name
                FROM predictions p
                LEFT JOIN employees e ON p.employee_id = e.id
                LEFT JOIN users u ON p.predicted_by = u.id
                WHERE p.prediction_group_id = %s
                ORDER BY p.predicted_at DESC
            """, (group_id,))
            predictions = cursor.fetchall()
            cursor.close()
            conn.close()
        num_stay = sum(1 for p in predictions if p['predicted_retention'] == 'Stay')
        num_leave = sum(1 for p in predictions if p['predicted_retention'] == 'Leave')
        return render_template("generate_reports.html",
                               predictions=predictions,
                               num_stay=num_stay,
                               num_leave=num_leave,
                               selected_ids=[p['id'] for p in predictions],
                               group_id=group_id, datetime=datetime)
    # ...existing POST logic...
    selected_ids = request.form.getlist("selected_prediction[]")
    remarks = request.form.get("remarks", "").strip()
    if not selected_ids:
        flash("Please select at least one prediction to generate a report.", "warning")
        return redirect(url_for("prediction_history"))

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    format_strings = ','.join(['%s'] * len(selected_ids))
    query = f"""
        SELECT 
            p.id,
            p.employee_id,
            e.employee_id as employee_code,
            e.employee_name,
            p.predicted_retention,
            p.prediction_score,
            p.predicted_at,
            p.predicted_by,
            u.full_name AS predicted_by_name
        FROM predictions p
        LEFT JOIN employees e ON p.employee_id = e.id
        LEFT JOIN users u ON p.predicted_by = u.id
        WHERE p.id IN ({format_strings})
        ORDER BY p.predicted_at DESC
    """
    cursor.execute(query, tuple(selected_ids))
    predictions = cursor.fetchall()

    num_stay = sum(1 for p in predictions if p['predicted_retention'] == 'Stay')
    num_leave = sum(1 for p in predictions if p['predicted_retention'] == 'Leave')

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter
    margin = 40
    y = height - margin
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(margin, y, "Employee Retention Predictions Report")
    y -= 28

    pdf.setFont("Helvetica", 12)
    pdf.drawString(margin, y, f"Likely to Stay: {num_stay}   |   At Risk (Likely to Leave): {num_leave}")
    y -= 22

    table_headers = ["#", "Employee", "Result", "Confidence", "Date"]
    col_widths = [40, 180, 80, 80, 110]  # adjust widths as needed
    pdf.setFont("Helvetica-Bold", 11)
    x = margin
    for i, h in enumerate(table_headers):
        pdf.drawString(x, y, h)
        x += col_widths[i]
    y -= 16
    pdf.setFont("Helvetica", 10)

    line_height = 12
    padding = 6
    bottom_limit = 72

    def draw_wrapped_row(cells):
        nonlocal y
        # prepare wrapped lines per cell
        wrapped = []
        max_lines = 0
        for i, cell in enumerate(cells):
            max_w = col_widths[i] - 4  # small inner padding
            lines = wrap_text(cell, "Helvetica", 10, max_w)
            wrapped.append(lines)
            if len(lines) > max_lines:
                max_lines = len(lines)
        row_height = max_lines * line_height + padding
        if y - row_height < bottom_limit:
            pdf.showPage()
            # redraw headers on new page
            pdf.setFont("Helvetica-Bold", 11)
            xh = margin
            for i, h in enumerate(table_headers):
                pdf.drawString(xh, height - margin, h)
                xh += col_widths[i]
            pdf.setFont("Helvetica", 10)
            y = height - margin - 16
        # draw each cell's lines
        xcell = margin
        for i, lines in enumerate(wrapped):
            for li, line in enumerate(lines):
                pdf.drawString(xcell, y - (li * line_height), line)
            xcell += col_widths[i]
        y -= row_height

    for idx, p in enumerate(predictions, 1):
        row = [
            str(idx),
            get_emp_name(p),
            p['predicted_retention'],
            f"{round(float(p['prediction_score']) * 100, 1)}%",
            p['predicted_at'].strftime('%Y-%m-%d %H:%M') if p['predicted_at'] else "-"
        ]
        draw_wrapped_row(row)

    y -= 18
    pdf.setFont("Helvetica-Bold", 12)
    pdf.drawString(margin, y, "Remarks / Comments:")
    y -= 15
    pdf.setFont("Helvetica", 10)
    for line in remarks.splitlines():
        pdf.drawString(margin+10, y, line)
        y -= 13
        if y < 40:
            pdf.showPage()
            y = height - margin

    pdf.save()
    buffer.seek(0)

    report_data = json.dumps([
        {
            "id": p["id"],
            "date": p["predicted_at"].strftime('%Y-%m-%d %H:%M') if p['predicted_at'] else None,
            "employee": get_emp_name(p),
            "result": p["predicted_retention"],
            "confidence": round(float(p["prediction_score"]) * 100, 1),
            "predicted_by": p.get("predicted_by_name", f"User #{p['predicted_by']}")
        }
        for p in predictions
    ])
    report_name = f"Retention Report {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    description = f"Predictions: {' '.join([str(p['id']) for p in predictions])}\nRemarks: {remarks}"

    cursor2 = conn.cursor()
    cursor2.execute(
        "INSERT INTO reports (report_name, description, generated_by, report_data) VALUES (%s, %s, %s, %s)",
        (report_name, description, current_user.id, report_data)
    )
    conn.commit()
    cursor2.close()
    cursor.close()
    conn.close()

    log_activity(current_user.id, f"Generated report: {report_name}")

    return send_file(buffer, as_attachment=True, download_name="employee_retention_report.pdf", mimetype="application/pdf")

@app.route("/bulk_upload", methods=["POST"])
@login_required
def bulk_upload():
    file = request.files["csv_file"]
    filename = file.filename.lower()
    if filename.endswith(".csv"):
        df = pd.read_csv(file)
    elif filename.endswith(".xlsx"):
        df = pd.read_excel(file)
    else:
        flash("Unsupported file type. Please upload a CSV or Excel file.", "danger")
        return redirect(url_for("index"))

    conn = get_db_connection()
    cursor = conn.cursor()
    added = 0
    for _, row in df.iterrows():
        emp_id = "EMP" + str(np.random.randint(100000, 999999))
        try:
            # safe getters and defaults
            emp_name = row.get("employee_name") or row.get("name") or ""
            age = int(row.get("age", 0))
            gender = row.get("gender", "Male")
            education = int(row.get("education", 0))
            experience = int(row.get("experience", 0))
            performance = int(row.get("performance", 0))
            years_at_company = int(row.get("years_at_company", 0))
            wlb = int(row.get("wlb", 0))
            promotion = int(row.get("promotion", 0))
            overtime = row.get("overtime", "No")
            job_satisfaction = int(row.get("job_satisfaction", 0))
            env_satisfaction = int(row.get("env_satisfaction", 0))
            job_involvement = int(row.get("job_involvement", 0))
            relationship_satisfaction = int(row.get("relationship_satisfaction", 0))
            marital_status = row.get("marital_status", "Single")
            monthly_income = str(row.get("monthly_income", "Low"))  # keep DB enum values 'Low'/'High'
            distance = int(row.get("distance", 0))
            num_companies = int(row.get("num_companies", 0))
            over18 = row.get("over18", "Y")

            cursor.execute(
                "INSERT INTO employees (employee_id, employee_name, age, gender, education, experience, performance, years_at_company, wlb, promotion, overtime, job_satisfaction, env_satisfaction, job_involvement, relationship_satisfaction, marital_status, monthly_income, distance, num_companies, over18) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    emp_id,
                    emp_name,
                    age,
                    gender,
                    education,
                    experience,
                    performance,
                    years_at_company,
                    wlb,
                    promotion,
                    overtime,
                    job_satisfaction,
                    env_satisfaction,
                    job_involvement,
                    relationship_satisfaction,
                    marital_status,
                    monthly_income,
                    distance,
                    num_companies,
                    over18
                )
            )
            added += 1
            # log each successfully added employee
            try:
                log_activity(current_user.id, f"Bulk uploaded employee: {emp_name} (emp_id={emp_id})")
            except Exception as _:
                # ensure bulk upload continues even if logging fails
                pass
        except Exception as e:
            print(f"Error adding row: {row} - {e}")
            continue
    conn.commit()
    # log summary of bulk upload
    try:
        log_activity(current_user.id, f"Bulk upload completed: {added} employees added from file {filename}")
    except Exception:
        pass
    cursor.close()
    conn.close()
    flash(f"Successfully added {added} employees.", "success")
    return redirect(url_for("index"))

@app.route("/activity_logs")
@login_required
def activity_logs():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT l.id, l.user_id, u.full_name, l.action, l.log_time
        FROM activity_logs l
        LEFT JOIN users u ON l.user_id = u.id
        ORDER BY l.log_time DESC
        LIMIT 200
    """)
    logs = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template("activity_logs.html", logs=logs)

def log_activity(user_id, action):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO activity_logs (user_id, action) VALUES (%s, %s)",
            (user_id, action)
        )
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Activity log error: {e}")

@app.route("/delete_employees", methods=["POST"])
@login_required
def delete_employees():
    selected_ids = request.form.getlist("selected_employees")
    if not selected_ids:
        flash("No employees selected for deletion.", "warning")
        return redirect(url_for("index"))
    conn = get_db_connection()
    cursor = conn.cursor()
    format_strings = ','.join(['%s'] * len(selected_ids))
    cursor.execute(f"DELETE FROM employees WHERE id IN ({format_strings})", tuple(selected_ids))
    conn.commit()
    cursor.close()
    conn.close()
    log_activity(current_user.id, f"Deleted employees: {', '.join(selected_ids)}")
    flash(f"Deleted {len(selected_ids)} employee(s).", "success")
    return redirect(url_for("index"))

@app.route("/activity_logs_report", methods=["POST"])
@login_required
def activity_logs_report():
    start_date = request.form.get("start_date")
    end_date = request.form.get("end_date")
    if not start_date or not end_date:
        flash("Please provide both start and end dates.", "warning")
        return redirect(url_for("activity_logs"))

    try:
        # include full day range
        start_dt = datetime.strptime(start_date, "%Y-%m-%d")
        end_dt = datetime.strptime(end_date, "%Y-%m-%d")
        start_str = start_dt.strftime("%Y-%m-%d 00:00:00")
        end_str = (end_dt.replace(hour=23, minute=59, second=59)).strftime("%Y-%m-%d 23:59:59")
    except Exception:
        flash("Invalid date format.", "danger")
        return redirect(url_for("activity_logs"))

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT l.id, l.user_id, u.full_name, l.action, l.log_time
        FROM activity_logs l
        LEFT JOIN users u ON l.user_id = u.id
        WHERE l.log_time BETWEEN %s AND %s
        ORDER BY l.log_time DESC
    """, (start_str, end_str))
    logs = cursor.fetchall()
    cursor.close()
    conn.close()

    if not logs:
        flash("No activity logs found for the selected range.", "info")
        return redirect(url_for("activity_logs"))

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter
    margin = 40
    y = height - margin

    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(margin, y, f"Activity Logs ({start_date} to {end_date})")
    y -= 28

    pdf.setFont("Helvetica-Bold", 11)
    headers = ["ID", "User", "Action", "Time"]
    col_widths = [40, 150, 260, 110]
    x = margin
    pdf.setFont("Helvetica-Bold", 11)
    for i, h in enumerate(headers):
        pdf.drawString(x, y, h)
        x += col_widths[i]
    y -= 16
    pdf.setFont("Helvetica", 9)

    line_height = 12
    padding = 6
    bottom_limit = 72

    def draw_wrapped_row_logs(cells):
        nonlocal y
        wrapped = []
        max_lines = 0
        for i, cell in enumerate(cells):
            max_w = col_widths[i] - 4
            lines = wrap_text(cell, "Helvetica", 9, max_w)
            wrapped.append(lines)
            if len(lines) > max_lines:
                max_lines = len(lines)
        row_height = max_lines * line_height + padding
        if y - row_height < bottom_limit:
            pdf.showPage()
            pdf.setFont("Helvetica-Bold", 11)
            xh = margin
            for i, h in enumerate(headers):
                pdf.drawString(xh, height - margin, h)
                xh += col_widths[i]
            pdf.setFont("Helvetica", 9)
            y = height - margin - 16
        xcell = margin
        for i, lines in enumerate(wrapped):
            for li, line in enumerate(lines):
                pdf.drawString(xcell, y - (li * line_height), line)
            xcell += col_widths[i]
        y -= row_height

    for log in logs:
        row = [
            str(log.get("id", "")),
            log.get("full_name") or "Unknown",
            (log.get("action") or ""),
            log.get("log_time").strftime("%Y-%m-%d %H:%M") if log.get("log_time") else ""
        ]
        draw_wrapped_row_logs(row)

    pdf.save()
    buffer.seek(0)

    log_activity(current_user.id, f"Generated activity logs PDF: {start_date} to {end_date}")

    filename = f"activity_logs_{start_date}_to_{end_date}.pdf"
    return send_file(buffer, as_attachment=True, download_name=filename, mimetype="application/pdf")

def wrap_text(text, font_name, font_size, max_width):
    if text is None:
        return [""]
    text = str(text)
    words = text.split()
    lines = []
    current = ""
    for w in words:
        test = current + (" " if current else "") + w
        if stringWidth(test, font_name, font_size) <= max_width:
            current = test
        else:
            if current:
                lines.append(current)
            # if single word is wider than box, break the word
            if stringWidth(w, font_name, font_size) > max_width:
                part = ""
                for ch in w:
                    if stringWidth(part + ch, font_name, font_size) <= max_width:
                        part += ch
                    else:
                        lines.append(part)
                        part = ch
                if part:
                    current = part
                else:
                    current = ""
            else:
                current = w
    if current:
        lines.append(current)
    if not lines:
        lines = [""]
    return lines

def get_emp_name(pred_row):
    """
    Return a human-friendly name for prediction/report rows.
    Accepts a DB row/dict that may contain employee_name, employee_code or employee_id.
    """
    if not pred_row:
        return "Unknown"
    # try explicit employee_name
    name = pred_row.get("employee_name") or pred_row.get("employee") or pred_row.get("full_name")
    if name:
        return str(name)
    # fallback to employee_code (employee.employee_id) or employee_id
    emp_code = pred_row.get("employee_code") or pred_row.get("employee_id")
    if emp_code:
        return f"Employee #{emp_code}"
    return "Unknown"

if __name__ == "__main__":
    app.run(debug=True)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
