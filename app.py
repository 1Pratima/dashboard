from flask import Flask, render_template, request, redirect, session, send_file
import pymysql
import pandas as pd
from io import BytesIO
from datetime import date

app = Flask(__name__)
app.secret_key = "emp_dashboard_secret"


# ---------------- LOGIN ----------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        agent_code = request.form["agent_code"]

        conn = pymysql.connect(
            host="localhost",
            user="root",
            password="mysql",
            database="fineract_default_new",
            cursorclass=pymysql.cursors.DictCursor
        )
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT agent_code, agent_name
                FROM agent_details
                WHERE agent_code = %s
            """, (agent_code,))
            user = cursor.fetchone()
        conn.close()

        if user:
            session["agent_code"] = user["agent_code"]
            session["agent_name"] = user["agent_name"]
            return redirect("/")
        else:
            return render_template("login.html", error="Invalid login")

    return render_template("login.html")


# ---------------- DASHBOARD ----------------
@app.route("/")
def dashboard():
    if "agent_code" not in session:
        return redirect("/login")

    agent_code = session["agent_code"]

    # -------- FILTER INPUTS --------
    mode = request.args.get("mode", "day")
    from_date = request.args.get("from_date")
    to_date = request.args.get("to_date")

    today = date.today().strftime("%Y-%m-%d")
    if not from_date:
        from_date = today
    if mode == "range" and not to_date:
        to_date = today

    # -------- DATE CONDITIONS --------
    if mode == "day":
        #due_condition = "DATE(d.duedate) = %s"
        #col_condition = "DATE(col.transaction_date) = %s"
        params = (from_date, from_date,from_date,from_date, agent_code)


    else:  # range
        #due_condition = "DATE(d.duedate) BETWEEN %s AND %s"
        #col_condition = "DATE(col.transaction_date) BETWEEN %s AND %s"
        params = (from_date, to_date, from_date, to_date, agent_code)

    conn = pymysql.connect(
        host="localhost",
        user="root",
        password="mysql",
        database="fineract_default_new",
        cursorclass=pymysql.cursors.DictCursor
    )

    # -------- SUMMARY --------
    summary_sql = f"""
    SELECT
    COUNT(DISTINCT mc.id) AS customers,
    COALESCE(SUM(mlr.demand_amount),0) AS total_due,
    COALESCE(SUM(mlt.collected_amount),0) AS total_collected,
    (COALESCE(SUM(mlr.demand_amount),0) -
     COALESCE(SUM(mlt.collected_amount),0)) AS total_od
    FROM m_loan ml
    JOIN m_client mc ON ml.client_id = mc.id
    JOIN agent_details ag ON mc.agent_code = ag.agent_code

    JOIN (
        SELECT loan_id, SUM(principal_amount) AS demand_amount
        FROM m_loan_repayment_schedule
        WHERE duedate BETWEEN %s AND %s
        GROUP BY loan_id
    ) mlr ON mlr.loan_id = ml.id

    LEFT JOIN (
        SELECT loan_id, SUM(amount) AS collected_amount
        FROM m_loan_transaction
        WHERE transaction_type_enum = 2
        AND is_reversed = 0
        AND transaction_date BETWEEN %s AND %s
        GROUP BY loan_id
    ) mlt ON mlt.loan_id = ml.id

    WHERE ml.loan_status_id = 300
    AND ag.agent_code = %s
    """
    with conn.cursor() as cursor:
        cursor.execute(summary_sql, params)
        summary = cursor.fetchone()

    # -------- CUSTOMER DATA --------
    data_sql = f"""
    SELECT
    mc.display_name,
    mc.mobile_no,
    ml.id AS loan_id,
    COALESCE(mlr.demand_amount,0) AS demand,
    COALESCE(mlt.collected_amount,0) AS collected,
    (COALESCE(mlr.demand_amount,0) -
     COALESCE(mlt.collected_amount,0)) AS od
    FROM m_loan ml
    JOIN m_client mc ON ml.client_id = mc.id
    JOIN agent_details ag ON mc.agent_code = ag.agent_code

    JOIN (
        SELECT loan_id, SUM(principal_amount) AS demand_amount
        FROM m_loan_repayment_schedule
        WHERE duedate BETWEEN %s AND %s
        GROUP BY loan_id
    ) mlr ON mlr.loan_id = ml.id

    LEFT JOIN (
        SELECT loan_id, SUM(amount) AS collected_amount
        FROM m_loan_transaction
        WHERE transaction_type_enum = 2
        AND is_reversed = 0
        AND transaction_date BETWEEN %s AND %s
        GROUP BY loan_id
    ) mlt ON mlt.loan_id = ml.id

    WHERE ml.loan_status_id = 300
    AND ag.agent_code = %s
    """
    with conn.cursor() as cursor:
        cursor.execute(data_sql, params)
        rows = cursor.fetchall()

    conn.close()

    # ---------- CHART DATA ----------
    cust_labels = [r["display_name"] for r in rows]
    cust_od = [float(r["od"]) for r in rows]

    day_labels = [from_date]
    day_due = [float(summary["total_due"])]
    day_col = [float(summary["total_collected"])]

    chart_data = {
        "cust_labels": cust_labels,
        "cust_od": cust_od,
        "day_labels": day_labels,
        "day_due": day_due,
        "day_col": day_col,
        "od_total": float(summary["total_od"])
    }

    return render_template(
        "index.html",
        rows=rows,
        summary=summary,
        chart_data=chart_data,
        agent=session["agent_name"],
        mode=mode,
        from_date=from_date,
        to_date=to_date
    )


# ---------------- DOWNLOAD EXCEL ----------------
@app.route("/download")
def download():
    if "agent_code" not in session:
        return redirect("/login")

    agent_code = session["agent_code"]
    mode = request.args.get("mode", "day")
    from_date = request.args.get("from_date")
    to_date = request.args.get("to_date")

    if not from_date:
        from_date = date.today().strftime("%Y-%m-%d")
    if mode == "range" and not to_date:
        to_date = from_date

    # DATE LOGIC
    if mode == "day":
        #due_condition = "DATE(d.duedate) = %s"
        #col_condition = "DATE(col.transaction_date) = %s"
        params = (from_date, from_date,from_date,from_date, agent_code)


    else:
        #due_condition = "DATE(d.duedate) BETWEEN %s AND %s"
        #col_condition = "DATE(col.transaction_date) BETWEEN %s AND %s"
        params = (from_date, to_date, from_date, to_date, agent_code)

    conn = pymysql.connect(
        host="localhost",
        user="root",
        password="mysql",
        database="fineract_default_new"
    )

    sql = f"""
    SELECT
    c.display_name AS Customer,
    c.mobile_no AS Mobile,
    l.id AS Loan_ID,

    IFNULL(mlr.demand_amount, 0) AS Demand,
    IFNULL(mlt.collected_amount, 0) AS Collected,
    (IFNULL(mlr.demand_amount, 0) - IFNULL(mlt.collected_amount, 0)) AS OD

    FROM m_loan l
    JOIN m_client c 
    ON c.id = l.client_id
    JOIN agent_details e 
    ON e.agent_code = c.agent_code

    -- 🔹 DEMAND (DATE FILTER INSIDE)
    LEFT JOIN (
        SELECT
            loan_id,
            SUM(principal_amount) AS demand_amount
        FROM m_loan_repayment_schedule
        WHERE duedate BETWEEN %s AND %s
        GROUP BY loan_id
    ) mlr ON mlr.loan_id = l.id

    -- 🔹 COLLECTION (DATE FILTER INSIDE)
    LEFT JOIN (
        SELECT
            loan_id,
            SUM(amount) AS collected_amount
            FROM m_loan_transaction
            WHERE transaction_type_enum = 2
            AND is_reversed = 0
            AND transaction_date BETWEEN %s AND %s
            GROUP BY loan_id
        ) mlt ON mlt.loan_id = l.id

    WHERE e.agent_code = %s

    """

    df = pd.read_sql(sql, conn, params=params)
    conn.close()

    output = BytesIO()
    df.to_excel(output, index=False)
    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="collection_report.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


# ---------------- LOGOUT ----------------
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


# ---------------- RUN ----------------
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
