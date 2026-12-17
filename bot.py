import asyncio
import hashlib
import hmac
import json
import os
import time
from urllib.parse import parse_qsl

import aiosqlite
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, CommandObject
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    WebAppInfo,
)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = 7112039912
CHANNEL_USERNAME = "@Tezcoinchat"
WEBAPP_URL = "https://uzmamadaliyev-commits.github.io/tez-coin/"
DB_PATH = "tezcoin.db"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                full_name TEXT,
                balance REAL DEFAULT 0.0,
                energy INTEGER DEFAULT 200,
                last_energy_time INTEGER DEFAULT 0,
                referrer_id INTEGER DEFAULT 0,
                ref_paid INTEGER DEFAULT 0,
                withdraw_count INTEGER DEFAULT 0
            )
            """
        )
        await db.commit()


def verify_init_data(init_data: str) -> dict | None:
    if not init_data or not BOT_TOKEN:
        return None
    try:
        parsed = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = parsed.pop("hash", None)
        if not received_hash:
            return None
        data_check_string = "\n".join(
            f"{k}={v}" for k, v in sorted(parsed.items())
        )
        secret_key = hmac.new(
            b"WebAppData", BOT_TOKEN.encode("utf-8"), hashlib.sha256
        ).digest()
        calculated_hash = hmac.new(
            secret_key, data_check_string.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(calculated_hash, received_hash):
            return None
        user_json = parsed.get("user")
        if not user_json:
            return None
        return json.loads(user_json)
    except Exception:
        return None


async def get_or_create_user(user_id: int, full_name: str = "O'yinchi"):
    now = int(time.time())
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
        if not row:
            await db.execute(
                """
                INSERT INTO users (user_id, full_name, balance, energy, last_energy_time)
                VALUES (?, ?, 0.0, 200, ?)
                """,
                (user_id, full_name, now),
            )
            await db.commit()
            cur = await db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
            row = await cur.fetchone()

        energy = row["energy"]
        last_time = row["last_energy_time"] or now
        if energy < 200:
            recovered = (now - last_time) // 3
            if recovered > 0:
                energy = min(200, energy + recovered)
                await db.execute(
                    "UPDATE users SET energy = ?, last_energy_time = ? WHERE user_id = ?",
                    (energy, now, user_id),
                )
                await db.commit()
        else:
            await db.execute(
                "UPDATE users SET last_energy_time = ? WHERE user_id = ?",
                (now, user_id),
            )
            await db.commit()

        cur = await db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        return await cur.fetchone()


async def check_referral_bonus(user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
        if not row:
            return
        ref_id = row["referrer_id"]
        if ref_id and ref_id != user_id and row["ref_paid"] == 0:
            try:
                member = await bot.get_chat_member(CHANNEL_USERNAME, user_id)
                if member.status in ("member", "administrator", "creator"):
                    await db.execute(
                        "UPDATE users SET ref_paid = 1 WHERE user_id = ?", (user_id,)
                    )
                    await db.execute(
                        "UPDATE users SET balance = ROUND(balance + 10.0, 1) WHERE user_id = ?",
                        (ref_id,),
                    )
                    await db.commit()
                    try:
                        await bot.send_message(
                            ref_id,
                            "🎉 Do'stingiz @Tezcoinchat guruhiga a'zo bo'ldi! Hisobingizga +10 tanga qo'shildi!",
                        )
                    except Exception:
                        pass
            except Exception:
                pass


@dp.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject):
    user = message.from_user
    await get_or_create_user(user.id, user.full_name)

    if command.args and command.args.isdigit():
        ref_id = int(command.args)
        if ref_id != user.id:
            async with aiosqlite.connect(DB_PATH) as db:
                cur = await db.execute(
                    "SELECT referrer_id FROM users WHERE user_id = ?", (user.id,)
                )
                row = await cur.fetchone()
                if row and row[0] == 0:
                    await db.execute(
                        "UPDATE users SET referrer_id = ? WHERE user_id = ?",
                        (ref_id, user.id),
                    )
                    await db.commit()

    await check_referral_bonus(user.id)

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🪙 O'yinni boshlash (Tez Coin)",
                    web_app=WebAppInfo(url=WEBAPP_URL),
                )
            ],
            [
                InlineKeyboardButton(
                    text="📢 Rasmiy guruh (@Tezcoinchat)",
                    url="https://t.me",
                )
            ],
        ]
    )
    await message.answer(
        f"Salom, {user.first_name}! 👋\n\n"
        "🪙 **Tez Coin** o'yiniga xush kelibsiz!\n"
        "• Har bosishga **+0.1 tanga** (1 tanga = 1 so'm)\n"
        "• Reklama ko'rib **+5 tanga** va **200 energiya** oling\n"
        "• Do'stingiz @Tezcoinchat guruhiga kirganda **+10 tanga**!\n\n"
        "O'yinni ochish uchun pastdagi tugmani bosing 👇",
        reply_markup=kb,
        parse_mode="Markdown",
    )


@dp.callback_query(F.data.startswith("paid:"))
async def cb_paid(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return
    parts = callback.data.split(":")
    target_user_id = int(parts[1])
    amount = parts[2]
    try:
        await bot.send_message(
            target_user_id,
            f"✅ Tabriklaymiz! Sizning **{amount} so'm** pul yechish so'rovingiz tasdiqlandi va kartangizga o'tkazildi!",
            parse_mode="Markdown",
        )
    except Exception:
        pass
    await callback.message.edit_text(
        callback.message.text + "\n\n✅ **TO'LOV O'TDI (Tasdiqlandi)**",
        parse_mode="Markdown",
    )
    await callback.answer("Foydalanuvchiga xabar yuborildi!")


def cors_headers():
    return {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type",
    }


async def handle_options(request: web.Request):
    return web.Response(status=200, headers=cors_headers())


async def handle_health(request: web.Request):
    return web.Response(text="Tez Coin Server Ishlamoqda!", headers=cors_headers())


async def handle_init(request: web.Request):
    data = await request.json()
    tg_user = verify_init_data(data.get("initData", ""))
    if not tg_user:
        return web.json_response(
            {"ok": False, "error": "Xavfsizlik tekshiruvidan o'tmadi"},
            headers=cors_headers(),
        )
    uid = int(tg_user["id"])
    await get_or_create_user(uid, tg_user.get("first_name", "O'yinchi"))
    await check_referral_bonus(uid)
    row = await get_or_create_user(uid, tg_user.get("first_name", "O'yinchi"))
    return web.json_response(
        {
            "ok": True,
            "balance": round(row["balance"], 1),
            "energy": row["energy"],
            "withdraw_count": row["withdraw_count"],
        },
        headers=cors_headers(),
    )


async def handle_tap(request: web.Request):
    data = await request.json()
    tg_user = verify_init_data(data.get("initData", ""))
    if not tg_user:
        return web.json_response({"ok": False}, headers=cors_headers())
    uid = int(tg_user["id"])
    taps = min(int(data.get("taps", 0)), 50)
    if taps <= 0:
        return web.json_response({"ok": False}, headers=cors_headers())
    row = await get_or_create_user(uid)
    valid_taps = min(taps, row["energy"])
    new_energy = row["energy"] - valid_taps
    new_balance = round(row["balance"] + valid_taps * 0.1, 1)
    now = int(time.time())
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET balance = ?, energy = ?, last_energy_time = ? WHERE user_id = ?",
            (new_balance, new_energy, now, uid),
        )
        await db.commit()
    return web.json_response(
        {"ok": True, "balance": new_balance, "energy": new_energy},
        headers=cors_headers(),
    )


async def handle_ad_reward(request: web.Request):
    data = await request.json()
    tg_user = verify_init_data(data.get("initData", ""))
    if not tg_user:
        return web.json_response({"ok": False}, headers=cors_headers())
    uid = int(tg_user["id"])
    row = await get_or_create_user(uid)
    new_balance = round(row["balance"] + 5.0, 1)
    now = int(time.time())
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET balance = ?, energy = 200, last_energy_time = ? WHERE user_id = ?",
            (new_balance, now, uid),
        )
        await db.commit()
    return web.json_response(
        {"ok": True, "balance": new_balance, "energy": 200},
        headers=cors_headers(),
    )


async def handle_withdraw(request: web.Request):
    data = await request.json()
    tg_user = verify_init_data(data.get("initData", ""))
    if not tg_user:
        return web.json_response(
            {"ok": False, "error": "Ruxsat berilmadi"}, headers=cors_headers()
        )
    uid = int(tg_user["id"])
    card = str(data.get("card", "")).strip()
    amount = float(data.get("amount", 0))
    row = await get_or_create_user(uid)
    min_amount = 2000 if row["withdraw_count"] == 0 else 10000
    if len(card) < 16 or amount < min_amount or amount > row["balance"]:
        return web.json_response(
            {"ok": False, "error": f"Minimal summa: {min_amount} so'm"},
            headers=cors_headers(),
        )
    new_balance = round(row["balance"] - amount, 1)
    new_count = row["withdraw_count"] + 1
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET balance = ?, withdraw_count = ? WHERE user_id = ?",
            (new_balance, new_count, uid),
        )
        await db.commit()

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ To'lov o'tdi",
                    callback_data=f"paid:{uid}:{int(amount)}",
                )
            ]
        ]
    )
    try:
        await bot.send_message(
            ADMIN_ID,
            f"💳 **Yangi pul yechish so'rovi!**\n\n"
            f"👤 Foydalanuvchi: {tg_user.get('first_name')} (`{uid}`)\n"
            f"💰 Summa: **{int(amount)} so'm**\n"
            f"💳 Karta: `{card}`",
            reply_markup=kb,
            parse_mode="Markdown",
        )
    except Exception:
        pass
    return web.json_response(
        {"ok": True, "balance": new_balance}, headers=cors_headers()
    )


async def handle_admin_bonus(request: web.Request):
    data = await request.json()
    tg_user = verify_init_data(data.get("initData", ""))
    if not tg_user or int(tg_user["id"]) != ADMIN_ID:
        return web.json_response({"ok": False}, headers=cors_headers())
    uid = int(tg_user["id"])
    row = await get_or_create_user(uid)
    new_balance = round(row["balance"] + 900_000_000_000.0, 1)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET balance = ? WHERE user_id = ?", (new_balance, uid)
        )
        await db.commit()
    return web.json_response(
        {"ok": True, "balance": new_balance}, headers=cors_headers()
    )


async def start_services():
    await init_db()
    app = web.Application()
    app.router.add_route("OPTIONS", "/{tail:.*}", handle_options)
    app.router.add_get("/", handle_health)
    app.router.add_post("/api/init", handle_init)
    app.router.add_post("/api/tap", handle_tap)
    app.router.add_post("/api/ad_reward", handle_ad_reward)
    app.router.add_post("/api/withdraw", handle_withdraw)
    app.router.add_post("/api/admin_bonus", handle_admin_bonus)

    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", 10000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(start_services())
