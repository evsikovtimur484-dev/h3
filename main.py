import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    Message, LabeledPrice, PreCheckoutQuery, Update,
    InlineKeyboardMarkup, InlineKeyboardButton
)
from fastapi import FastAPI, Request, Header, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy import select
from database import init_db, SessionLocal, User
from admin import router as admin_router, admin_page

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("ultimate-control")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
PUBLIC_URL = os.getenv("PUBLIC_URL", "").rstrip("/")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
SESSION_SECRET = os.getenv("SESSION_SECRET", "change-this-session-secret")
TRIAL_DAYS = int(os.getenv("TRIAL_DAYS", "3"))

# Prices are Telegram Stars (XTR). Set these in Render environment variables.
PRICES = {
    "PREMIUM": int(os.getenv("PRICE_PREMIUM", "100")),
    "SUPER PREMIUM": int(os.getenv("PRICE_SUPER_PREMIUM", "200")),
    "MEGA PREMIUM": int(os.getenv("PRICE_MEGA_PREMIUM", "350")),
    "ULTIMATE": int(os.getenv("PRICE_ULTIMATE", "500")),
}
DAYS = {"PREMIUM": 30, "SUPER PREMIUM": 30, "MEGA PREMIUM": 30, "ULTIMATE": 30}

if not BOT_TOKEN:
    log.warning("BOT_TOKEN is missing. Set it in environment variables.")

bot = Bot(BOT_TOKEN) if BOT_TOKEN else None
dp = Dispatcher()
router = Router()
dp.include_router(router)
dp.include_router(admin_router)

def utcnow():
    return datetime.now(timezone.utc)

def tier_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⭐ Premium — 30 дней", callback_data="buy:PREMIUM")],
        [InlineKeyboardButton(text="🌟 Super Premium — 30 дней", callback_data="buy:SUPER PREMIUM")],
        [InlineKeyboardButton(text="💎 Mega Premium — 30 дней", callback_data="buy:MEGA PREMIUM")],
        [InlineKeyboardButton(text="👑 Ultimate — 30 дней", callback_data="buy:ULTIMATE")],
    ])

async def ensure_user(tg_id: int, username: Optional[str] = None):
    async with SessionLocal() as db:
        user = await db.get(User, tg_id)
        if user is None:
            user = User(
                telegram_id=tg_id,
                username=username,
                tier="FREE",
                trial_until=utcnow() + timedelta(days=TRIAL_DAYS),
                created_at=utcnow(),
                banned=False,
                muted_until=None,
            )
            db.add(user)
            await db.commit()
            await db.refresh(user)
        elif username and user.username != username:
            user.username = username
            await db.commit()
        return user

async def get_user(tg_id: int):
    async with SessionLocal() as db:
        return await db.get(User, tg_id)

def active_tier(user):
    now = utcnow()
    if user.tier != "FREE" and user.expires_at and user.expires_at > now:
        return user.tier
    if user.tier != "FREE" and user.expires_at and user.expires_at <= now:
        return "FREE"
    if user.trial_until and user.trial_until > now:
        return "FREE TRIAL"
    return "FREE"

@router.message(CommandStart())
async def start(message: Message):
    user = await ensure_user(message.from_user.id, message.from_user.username)
    if user.banned:
        await message.answer("⛔ Доступ к этому боту ограничен администратором.")
        return
    await message.answer(
        "👑 <b>ULTIMATE CONTROL</b>\n\n"
        "Привет! Это твой личный кабинет.\n"
        "Здесь можно посмотреть профиль, тарифы и доступные функции.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="👤 Мой профиль", callback_data="profile")],
            [InlineKeyboardButton(text="👑 Тарифы", callback_data="tariffs")],
            [InlineKeyboardButton(text="❓ Помощь", callback_data="help")],
        ]),
        parse_mode="HTML"
    )

@router.callback_query(F.data == "profile")
async def profile(call):
    user = await ensure_user(call.from_user.id, call.from_user.username)
    tier = active_tier(user)
    expiry = user.expires_at.strftime("%d.%m.%Y %H:%M UTC") if user.expires_at else "—"
    trial = user.trial_until.strftime("%d.%m.%Y %H:%M UTC") if user.trial_until else "—"
    await call.message.edit_text(
        f"👤 <b>Профиль</b>\nID: <code>{user.telegram_id}</code>\n"
        f"Тариф: <b>{tier}</b>\nПодписка до: {expiry}\nПробный период до: {trial}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="👑 Тарифы", callback_data="tariffs")],
            [InlineKeyboardButton(text="⬅️ Главное меню", callback_data="home")],
        ])
    )
    await call.answer()

@router.callback_query(F.data == "home")
async def home(call):
    await call.message.edit_text(
        "👑 <b>ULTIMATE CONTROL</b>\nВыбери раздел:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="👤 Мой профиль", callback_data="profile")],
            [InlineKeyboardButton(text="👑 Тарифы", callback_data="tariffs")],
            [InlineKeyboardButton(text="❓ Помощь", callback_data="help")],
        ])
    )
    await call.answer()

@router.callback_query(F.data == "tariffs")
async def tariffs(call):
    await call.message.edit_text(
        "👑 <b>Тарифы</b>\n\n"
        "FREE — базовый доступ.\n"
        "FREE TRIAL — 3 дня после первого /start.\n"
        "PREMIUM / SUPER / MEGA / ULTIMATE — платные планы.\n\n"
        "Цены указаны в Telegram Stars. Срок платной подписки — 30 дней.",
        parse_mode="HTML",
        reply_markup=tier_keyboard()
    )
    await call.answer()

@router.callback_query(F.data.startswith("buy:"))
async def buy(call):
    tier = call.data.split(":", 1)[1]
    if tier not in PRICES or not bot:
        await call.answer("Покупка пока недоступна.", show_alert=True)
        return
    price = PRICES[tier]
    await bot.send_invoice(
        chat_id=call.from_user.id,
        title=f"{tier} — 30 дней",
        description=f"Подписка Ultimate Control: {tier} на 30 дней.",
        payload=f"subscription:{tier}:30",
        currency="XTR",
        prices=[LabeledPrice(label=f"{tier} (30 дней)", amount=price)],
        provider_token=""
    )
    await call.answer()

@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery):
    await query.answer(ok=True)

@router.message(F.successful_payment)
async def successful_payment(message: Message):
    payment = message.successful_payment
    payload = payment.invoice_payload
    try:
        _, tier, days_s = payload.split(":")
        days = int(days_s)
    except Exception:
        await message.answer("Платёж получен, но не удалось определить тариф. Напиши администратору.")
        return
    async with SessionLocal() as db:
        user = await db.get(User, message.from_user.id)
        if user is None:
            user = User(telegram_id=message.from_user.id, tier="FREE", created_at=utcnow())
            db.add(user)
        now = utcnow()
        start_from = user.expires_at if user.expires_at and user.expires_at > now else now
        user.tier = tier
        user.expires_at = start_from + timedelta(days=days)
        user.banned = False
        await db.commit()
    await message.answer(f"✅ Оплата получена! Тариф {tier} активирован на {days} дней.")

@router.callback_query(F.data == "help")
async def help_callback(call):
    await call.message.edit_text(
        "ℹ️ <b>Помощь</b>\n\n"
        "Этот бот управляет только собственными функциями и доступом к Ultimate Control.\n"
        "Он не может снимать ограничения в чужих чатах или управлять аккаунтами Telegram/ChatGPT.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ Главное меню", callback_data="home")]
        ])
    )
    await call.answer()

@router.message(Command("profile"))
async def profile_command(message: Message):
    user = await ensure_user(message.from_user.id, message.from_user.username)
    await message.answer(
        f"ID: {user.telegram_id}\nТариф: {active_tier(user)}"
    )

@router.message()
async def fallback(message: Message):
    user = await ensure_user(message.from_user.id, message.from_user.username)
    if user.banned:
        return
    if user.muted_until and user.muted_until > utcnow():
        return
    words = (message.text or "").split()
    if active_tier(user) == "FREE" and len(words) > 5:
        await message.answer("На FREE можно отправлять боту сообщения максимум из 5 слов.")
        return
    await message.answer("Я получил сообщение. Используй /start, чтобы открыть меню.")

@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    if bot and PUBLIC_URL and WEBHOOK_SECRET:
        await bot.set_webhook(
            url=f"{PUBLIC_URL}/telegram/webhook",
            secret_token=WEBHOOK_SECRET,
            drop_pending_updates=False
        )
        log.info("Webhook configured.")
    yield
    if bot:
        await bot.session.close()

app = FastAPI(title="Ultimate Control")
app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET, https_only=True)
app.router.lifespan_context = lifespan

@app.get("/", response_class=HTMLResponse)
async def index():
    return HTMLResponse(
        "<h1>ULTIMATE CONTROL</h1><p>Server is running.</p>"
        "<p><a href='/admin'>Open admin panel</a></p>"
    )

@app.post("/telegram/webhook")
async def telegram_webhook(request: Request, x_telegram_bot_api_secret_token: str = Header(default="")):
    if not WEBHOOK_SECRET or x_telegram_bot_api_secret_token != WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="Invalid webhook secret")
    if not bot:
        raise HTTPException(status_code=503, detail="Bot token is not configured")
    data = await request.json()
    update = Update.model_validate(data, context={"bot": bot})
    await dp.feed_update(bot, update)
    return {"ok": True}

@app.get("/health")
async def health():
    return {"status": "ok"}

@app.get("/admin", response_class=HTMLResponse)
async def admin(request: Request):
    return await admin_page(request)

@app.post("/admin/login")
async def admin_login(request: Request):
    form = await request.form()
    password = str(form.get("password", ""))
    if not ADMIN_PASSWORD or password != ADMIN_PASSWORD:
        return HTMLResponse("Неверный пароль. <a href='/admin'>Назад</a>", status_code=401)
    request.session["admin"] = True
    return RedirectResponse("/admin", status_code=303)

@app.post("/admin/logout")
async def admin_logout(request: Request):
    request.session.clear()
    return RedirectResponse("/admin", status_code=303)

@app.post("/admin/grant")
async def grant(request: Request):
    if not request.session.get("admin"):
        raise HTTPException(status_code=401)
    form = await request.form()
    try:
        tg_id = int(str(form.get("telegram_id", "")))
        tier = str(form.get("tier", "ULTIMATE"))
        duration = str(form.get("duration", "30"))
        if tier not in {"PREMIUM", "SUPER PREMIUM", "MEGA PREMIUM", "ULTIMATE"}:
            raise ValueError()
        expires = None if duration == "forever" else utcnow() + timedelta(days=int(duration))
    except Exception:
        raise HTTPException(status_code=400, detail="Проверь ID, тариф и срок")
    async with SessionLocal() as db:
        user = await db.get(User, tg_id)
        if user is None:
            user = User(telegram_id=tg_id, tier=tier, created_at=utcnow())
            db.add(user)
        user.tier = tier
        user.expires_at = expires
        user.banned = False
        await db.commit()
    return RedirectResponse("/admin?result=granted", status_code=303)

@app.post("/admin/ban")
async def ban(request: Request):
    if not request.session.get("admin"):
        raise HTTPException(status_code=401)
    form = await request.form()
    try:
        tg_id = int(str(form.get("telegram_id", "")))
    except Exception:
        raise HTTPException(status_code=400)
    async with SessionLocal() as db:
        user = await db.get(User, tg_id)
        if user is None:
            user = User(telegram_id=tg_id, tier="FREE", created_at=utcnow())
            db.add(user)
        user.banned = True
        await db.commit()
    return RedirectResponse("/admin?result=banned", status_code=303)

@app.post("/admin/unban")
async def unban(request: Request):
    if not request.session.get("admin"):
        raise HTTPException(status_code=401)
    form = await request.form()
    tg_id = int(str(form.get("telegram_id", "")))
    async with SessionLocal() as db:
        user = await db.get(User, tg_id)
        if user:
            user.banned = False
            await db.commit()
    return RedirectResponse("/admin?result=unbanned", status_code=303)
