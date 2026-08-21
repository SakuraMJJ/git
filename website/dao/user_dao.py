from __future__ import annotations

from sqlalchemy.exc import IntegrityError

from extensions import db
from model import User


def get_register(username, email, password):
    username = (username or "").strip()
    email = (email or "").strip().lower()
    password = password or ""

    if not username:
        return False, "请输入用户名"
    if not email:
        return False, "请输入邮箱"
    if not password:
        return False, "请输入密码"
    if len(password) < 6:
        return False, "密码至少需要 6 位"
    if User.query.filter_by(email=email).first():
        return False, "已存在该邮箱，请重新输入"

    user = User(username=username, email=email, password=password)
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return False, "已存在该邮箱，请重新输入"

    return True, user


def get_login(email, password):
    email = (email or "").strip().lower()
    password = password or ""

    if not email or not password:
        return None

    user = User.query.filter_by(email=email).first()
    if user and user.check_password(password):
        return user
    return None
