# dashboard_bp.py
from flask import Blueprint, render_template, request, jsonify
from sqlalchemy import text
from datetime import date, timedelta

def create_dashboard_bp(engine):
    bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")

    @bp.get("/")
    def page():
        y = date.today().year
        return render_template("dashboard.html",
                               default_from=f"{y}-01-01",
                               default_to=f"{y}-12-31")

    @bp.get("/api/series")
    def series():
        d = request.args.get("desde")
        h = request.args.get("hasta")
        sql = text("""
            SELECT fecha, ventas_soles, uds, utilidad
            FROM vw_resumen_diario
            WHERE fecha BETWEEN :d AND :h
            ORDER BY fecha
        """)
        with engine.begin() as conn:
            rows = conn.execute(sql, {"d": d, "h": h}).all()
        return jsonify({
            "labels":   [r[0].isoformat() for r in rows],
            "ventas":   [float(r[1] or 0) for r in rows],
            "unidades": [int(r[2] or 0) for r in rows],
            "utilidad": [float(r[3] or 0) for r in rows],
        })

    @bp.get("/api/summary")
    def summary():
        d = request.args.get("desde")
        h = request.args.get("hasta")
        today = date.today()
        last7 = today - timedelta(days=6)
        first_month = today.replace(day=1)

        q = text("""
          SELECT SUM(total_venta), SUM(utilidad_bruta), SUM(cantidad_vendida)
          FROM fact_ventas f JOIN dim_tiempo t ON t.id_fecha=f.id_fecha
          WHERE t.fecha BETWEEN :d AND :h
        """)

        with engine.begin() as conn:
            tot = conn.execute(q, {"d": d, "h": h}).one()
            k_h = conn.execute(q, {"d": today, "h": today}).one()
            k_7 = conn.execute(q, {"d": last7, "h": today}).one()
            k_m = conn.execute(q, {"d": first_month, "h": today}).one()

        def pack(x): v,u,q = x; return {
            "ventas": float(v or 0), "utilidad": float(u or 0), "unidades": int(q or 0)
        }
        return jsonify({"rango": pack(tot), "hoy": pack(k_h), "ult7d": pack(k_7), "mes": pack(k_m)})

    @bp.get("/api/by-method")
    def by_method():
        d = request.args.get("desde")
        h = request.args.get("hasta")
        sql = text("""
          SELECT metodo_pago, SUM(total_venta) ventas
          FROM fact_ventas f JOIN dim_tiempo t ON t.id_fecha=f.id_fecha
          WHERE t.fecha BETWEEN :d AND :h
          GROUP BY metodo_pago ORDER BY ventas DESC
        """)
        with engine.begin() as conn:
            rows = conn.execute(sql, {"d": d, "h": h}).all()
        return jsonify({"labels":[r[0] for r in rows],
                        "ventas":[float(r[1] or 0) for r in rows]})
    return bp
