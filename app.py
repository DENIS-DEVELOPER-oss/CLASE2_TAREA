# app.py
import os
import io
import pandas as pd
from flask import Flask, jsonify, request, Response, render_template
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

# ---- Config ----
load_dotenv()

DB_USER = os.getenv("DB_USER", "root")
DB_PASS = os.getenv("DB_PASS", "")
DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = os.getenv("DB_PORT", "3306")
DB_NAME = os.getenv("DB_NAME", "tienda_alpaca_dw")

DATABASE_URL = f"mysql+pymysql://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
engine = create_engine(DATABASE_URL, pool_pre_ping=True, future=True)

# ---- Flask App ----
app = Flask(__name__)

# ---- Rutas básicas ----
@app.get("/")
def home():
    return "Flask OK — clase_2_practica"

@app.get("/ping-db")
def ping_db():
    try:
        with engine.connect() as conn:
            result = conn.execute(text("SELECT NOW() AS ahora")).mappings().one()
        return jsonify({"db_status": "ok", "ahora": str(result["ahora"])})
    except Exception as e:
        return jsonify({"db_status": "error", "detail": str(e)}), 500

@app.get("/check-dims")
def check_dims():
    tablas = ["dim_clientes", "dim_productos", "dim_empleados", "dim_tiempo", "fact_ventas"]
    conteos = {}
    try:
        with engine.connect() as conn:
            for t in tablas:
                try:
                    n = conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one()
                    conteos[t] = int(n)
                except Exception as sub_e:
                    conteos[t] = f"ERROR: {sub_e}"
        return jsonify(conteos)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ---- Ingesta Batch (formulario web) ----
@app.get("/upload")
def upload_form():
    return render_template("upload.html")

@app.post("/upload")
def upload_batch():
    id_carga = request.form.get("id_carga", "batch")
    up = request.files.get("file")
    if not up:
        return {"error": "archivo requerido"}, 400

    # Lee CSV o XLSX
    if up.filename.lower().endswith(".csv"):
        content = up.stream.read()
        df = pd.read_csv(io.BytesIO(content))
    elif up.filename.lower().endswith((".xls", ".xlsx")):
        df = pd.read_excel(up)
    else:
        return {"error": "Formato no soportado. Use CSV/XLSX."}, 400

    # Normaliza alias de columnas
    df = df.rename(columns={
        "fecha": "fecha_venta",
        "cliente": "cliente_nombre",
        "producto": "producto_nombre",
        "empleado": "empleado_nombre",
        "precio": "precio_unit"
    })

    required = ["fecha_venta","cliente_email","cliente_nombre","producto_nombre",
                "empleado_nombre","cantidad","precio_unit","descuento","metodo_pago","canal_venta"]
    for col in required:
        if col not in df.columns:
            if col == "descuento":
                df[col] = 0
            else:
                return {"error": f"Falta columna requerida: {col}"}, 400
    df["id_carga"] = id_carga

    with engine.begin() as conn:
        df.to_sql("stg_ventas", conn, if_exists="append", index=False, chunksize=5000, method="multi")

    return render_template("upload.html", ok=True, filas=len(df), id_carga=id_carga)

# ---- API ETL ----
@app.get("/api")
def api_docs():
    return render_template("api_docs.html")

@app.post("/api/ventas")
def api_post_ventas():
    data = request.get_json(force=True)
    if not isinstance(data, list):
        return {"error": "Debe enviar una lista JSON"}, 400
    df = pd.DataFrame(data)
    if "id_carga" not in df.columns:
        df["id_carga"] = "api"

    required = ["fecha_venta","cliente_email","cliente_nombre","producto_nombre",
                "empleado_nombre","cantidad","precio_unit","descuento","metodo_pago","canal_venta"]
    for col in required:
        if col not in df.columns:
            if col == "descuento":
                df[col] = 0
            else:
                return {"error": f"Falta columna requerida: {col}"}, 400

    with engine.begin() as conn:
        df.to_sql("stg_ventas", conn, if_exists="append", index=False, chunksize=5000, method="multi")
    return {"insertados": len(df)}

@app.post("/api/etl/run")
def run_etl():
    try:
        with engine.begin() as conn:
            conn.execute(text("CALL sp_cargar_ventas_desde_stg();"))
        return {"status": "ok", "mensaje": "ETL ejecutado"}
    except Exception as e:
        return {"error": str(e)}, 500

@app.get("/api/resumen")
def get_resumen():
    desde = request.args.get("desde", "2024-01-01")
    hasta = request.args.get("hasta", "2024-12-31")
    sql = text("""
        SELECT * FROM vw_resumen_diario
        WHERE fecha BETWEEN :d AND :h
        ORDER BY fecha
    """)
    try:
        with engine.begin() as conn:
            rows = conn.execute(sql, {"d": desde, "h": hasta}).mappings().all()
        return {"data": list(rows)}
    except Exception as e:
        return {"error": str(e)}, 500

# ---- Dashboard (sub-app blueprint) ----
from dashboard_bp import create_dashboard_bp
app.register_blueprint(create_dashboard_bp(engine))

# ---- Run ----
if __name__ == "__main__":
    app.run(debug=True, port=8000)
