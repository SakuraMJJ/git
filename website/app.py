from __future__ import annotations

from flask import Flask, jsonify, redirect, render_template, request, session, url_for

import config
from extensions import db
from services import api_service
from dao.user_dao import get_register, get_login

app = Flask(__name__)
app.config.from_object(config)
app.json.ensure_ascii = False
db.init_app(app)


def json_response(result):
    if isinstance(result, tuple):
        payload, status_code = result
        return jsonify(payload), status_code
    return jsonify(result)


def attach_session_user(data):
    if session.get("user_id"):
        data.setdefault("user_id", session["user_id"])
        data.setdefault("username", session.get("username"))
    return data


@app.context_processor
def inject_current_user():
    if not session.get("user_id"):
        return {"current_user": None}
    return {
        "current_user": {
            "id": session.get("user_id"),
            "username": session.get("username"),
            "role": session.get("role"),
        }
    }


@app.errorhandler(404)
def not_found(error):
    if request.path.startswith("/api/"):
        return json_response(api_service.get_not_found())
    return render_template("index.html"), 404


@app.errorhandler(500)
def internal_error(error):
    db.session.rollback()
    if request.path.startswith("/api/"):
        return json_response(api_service.get_internal_error())
    return "服务器内部错误", 500


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/llm-status")
def llm_status():
    return json_response(api_service.get_llm_status())


@app.route("/api/stats")
def stats():
    return json_response(api_service.get_stats())


@app.route("/api/classes")
def classes():
    return json_response(api_service.get_classes())


@app.route("/api/gee-apis")
def gee_apis():
    return json_response(api_service.get_gee_apis(request.args))


@app.route("/api/oge-apis")
def oge_apis():
    return json_response(api_service.get_oge_apis(request.args))


@app.route("/api/mappings")
def mapping_list():
    return json_response(api_service.get_mapping_list(request.args))


@app.route("/api/mapping/<path:gee_name>")
def mapping_detail(gee_name: str):
    return json_response(api_service.get_mapping_detail(gee_name))


@app.route("/api/native-python")
def native_python_list():
    return json_response(api_service.get_native_python_list(request.args))


@app.route("/api/convert", methods=["POST"])
def convert():
    data = request.get_json(silent=True) or {}
    return json_response(api_service.get_convert(data))


@app.route("/api/convert-llm", methods=["POST"])
def convert_llm():
    data = request.get_json(silent=True) or {}
    attach_session_user(data)
    return json_response(api_service.get_convert_llm(data))


@app.route("/api/history")
def history_list():
    return json_response(
        api_service.get_history_list(
            request.args,
            user_id=session.get("user_id"),
        )
    )


@app.route("/api/history/<int:record_id>")
def history_detail(record_id: int):
    return json_response(
        api_service.get_history_detail(
            record_id,
            user_id=session.get("user_id"),
        )
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html", next=request.args.get("next", ""))

    email = request.form.get("email")
    password = request.form.get("password")
    user = get_login(email=email, password=password)
    if user:
        session["user_id"] = user.id
        session["username"] = user.username
        session["role"] = user.role
        return redirect(request.form.get("next") or url_for("index"))

    return render_template(
        "login.html",
        error="邮箱或密码错误，请重试",
        email=email,
        next=request.form.get("next", ""),
    ), 401


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    email = request.form.get("email")
    password = request.form.get("password")
    username = request.form.get("username")
    success, result = get_register(username=username, password=password, email=email)

    if not success:
        return render_template(
            "register.html",
            error=result,
            email=email,
            username=username,
        ), 400

    return render_template(
        "login.html",
        message="注册成功，请登录",
        email=email,
    )


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run()
