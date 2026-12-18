from fastapi import Request
from fastapi.responses import HTMLResponse
from aiogram import Router
from sqlalchemy import select, desc
from database import SessionLocal, User

router = Router(name='admin')  # Admin actions are implemented in main.py routes.

async def admin_page(request: Request):
    if not request.session.get("admin"):
        return HTMLResponse("""
        <!doctype html><html lang="ru"><meta name="viewport" content="width=device-width,initial-scale=1">
        <title>Ultimate Control — вход</title>
        <body style="font-family:Arial;max-width:420px;margin:12vh auto;padding:20px;background:#101522;color:white">
        <h2>👑 ULTIMATE CONTROL</h2><p>Вход в панель администратора</p>
        <form method="post" action="/admin/login">
        <input name="password" type="password" placeholder="Пароль администратора" required
        style="box-sizing:border-box;width:100%;padding:14px;border-radius:10px;border:0;margin:10px 0">
        <button style="width:100%;padding:14px;border:0;border-radius:10px;background:#6878ff;color:white">Войти</button>
        </form></body></html>
        """)
    async with SessionLocal() as db:
        result = await db.execute(select(User).order_by(desc(User.created_at)).limit(100))
        users = result.scalars().all()
    rows = "".join(
        f"<tr><td>{u.telegram_id}</td><td>{u.username or '—'}</td><td>{u.tier}</td>"
        f"<td>{'Заблокирован' if u.banned else 'Активен'}</td></tr>" for u in users
    )
    return HTMLResponse(f"""
    <!doctype html><html lang="ru"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Ultimate Control Admin</title>
    <body style="font-family:Arial;max-width:900px;margin:20px auto;padding:16px;background:#101522;color:#f5f6fa">
    <h1>👑 ULTIMATE CONTROL</h1><p>Панель администратора</p>
    <section style="background:#1b2435;padding:16px;border-radius:14px;margin:14px 0">
    <h3>Выдать тариф</h3><form method="post" action="/admin/grant">
    <input name="telegram_id" placeholder="Telegram ID" required style="padding:12px;width:95%;margin:5px 0">
    <select name="tier" style="padding:12px;width:100%;margin:5px 0">
    <option>PREMIUM</option><option>SUPER PREMIUM</option><option>MEGA PREMIUM</option><option>ULTIMATE</option></select>
    <select name="duration" style="padding:12px;width:100%;margin:5px 0">
    <option value="1">1 день</option><option value="7">7 дней</option><option value="30" selected>30 дней</option>
    <option value="90">90 дней</option><option value="365">365 дней</option><option value="forever">Навсегда</option></select>
    <button style="padding:12px;width:100%;background:#6878ff;color:white;border:0;border-radius:9px">Выдать подписку</button></form></section>
    <section style="background:#1b2435;padding:16px;border-radius:14px;margin:14px 0">
    <h3>Блокировка доступа к боту</h3><form method="post" action="/admin/ban">
    <input name="telegram_id" placeholder="Telegram ID" required style="padding:12px;width:95%">
    <button style="padding:12px;margin-top:8px">Заблокировать</button></form>
    <form method="post" action="/admin/unban" style="margin-top:8px">
    <input name="telegram_id" placeholder="Telegram ID" required style="padding:12px;width:95%">
    <button style="padding:12px;margin-top:8px">Разблокировать</button></form></section>
    <h3>Последние пользователи (до 100)</h3><div style="overflow:auto"><table border="1" cellpadding="8" style="border-collapse:collapse;width:100%">
    <tr><th>ID</th><th>Username</th><th>Тариф</th><th>Статус</th></tr>{rows}</table></div>
    <form method="post" action="/admin/logout"><button style="padding:10px;margin-top:16px">Выйти</button></form>
    </body></html>""")
