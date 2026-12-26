# bot.py — Star Arcade, всё в одном файле. Python 3.11, aiogram 3.13, aiosqlite.
import asyncio, logging, os, secrets, time
import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery, LabeledPrice, PreCheckoutQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
DB_PATH = os.environ.get("DB_PATH", "casino.db")
STAR_PACKS = [10, 25, 50, 100, 250, 500]
RED = {1,3,5,7,9,12,14,16,18,19,21,23,25,27,30,32,34,36}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY, username TEXT,
    balance INTEGER NOT NULL DEFAULT 0, deposited INTEGER NOT NULL DEFAULT 0,
    wagered INTEGER NOT NULL DEFAULT 0, won INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS bets (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
    game TEXT NOT NULL, stake INTEGER NOT NULL, payout INTEGER NOT NULL,
    payload TEXT, created_at INTEGER NOT NULL);
"""

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(SCHEMA)
        await db.commit()

async def ensure_user(uid, uname):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT OR IGNORE INTO users(user_id, username, created_at) VALUES (?,?,?)",
                         (uid, uname, int(time.time())))
        await db.commit()

async def get_user(uid):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users WHERE user_id=?", (uid,))
        row = await cur.fetchone()
        return dict(row) if row else None

async def add_balance(uid, amount, deposit=False):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET balance=balance+?, deposited=deposited+? WHERE user_id=?",
                         (amount, amount if deposit else 0, uid))
        await db.commit()
        cur = await db.execute("SELECT balance FROM users WHERE user_id=?", (uid,))
        row = await cur.fetchone()
        return int(row[0]) if row else 0

async def place_bet(uid, stake, payout, game, payload):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("BEGIN IMMEDIATE")
        cur = await db.execute("SELECT balance FROM users WHERE user_id=?", (uid,))
        row = await cur.fetchone()
        if not row or row[0] < stake:
            await db.execute("ROLLBACK")
            raise ValueError("insufficient_balance")
        nb = row[0] - stake + payout
        await db.execute("UPDATE users SET balance=?, wagered=wagered+?, won=won+? WHERE user_id=?",
                         (nb, stake, payout, uid))
        await db.execute("INSERT INTO bets(user_id,game,stake,payout,payload,created_at) VALUES (?,?,?,?,?,?)",
                         (uid, game, stake, payout, payload, int(time.time())))
        await db.execute("COMMIT")
        return int(nb)

def spin_roulette(): return secrets.randbelow(37)

def roulette_payout(n, bet, stake):
    if bet == "red": return stake * 2 if n in RED else 0
    if bet == "black": return stake * 2 if n != 0 and n not in RED else 0
    if bet == "even": return stake * 2 if n != 0 and n % 2 == 0 else 0
    if bet == "odd": return stake * 2 if n % 2 == 1 else 0
    return 0

def flip_coin(choice):
    res = "heads" if secrets.randbelow(2) == 0 else "tails"
    return (res == choice), (2 if res == choice else 0)

logging.basicConfig(level=logging.INFO)
bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

def main_menu(bal):
    kb = InlineKeyboardBuilder()
    kb.button(text="🎰 Рулетка", callback_data="game:roulette")
    kb.button(text="🪙 Монетка", callback_data="game:coin")
    kb.button(text="💫 Пополнить Stars", callback_data="pay:menu")
    kb.adjust(2, 1)
    return kb.as_markup()

def stake_kb(game):
    kb = InlineKeyboardBuilder()
    for s in (1, 5, 10, 25, 50):
        kb.button(text=f"{s} ⭐", callback_data=f"stake:{game}:{s}")
    kb.button(text="◀️ Назад", callback_data="menu")
    kb.adjust(5, 1)
    return kb.as_markup()

@dp.message(CommandStart())
async def cmd_start(m: Message):
    await ensure_user(m.from_user.id, m.from_user.username)
    u = await get_user(m.from_user.id)
    await m.answer(f"<b>🎲 Star Arcade</b>\n\nБаланс: <b>{u['balance']} ⭐</b>\nВывода нет — Stars заходят и тратятся на игры.",
                   reply_markup=main_menu(u["balance"]))

@dp.callback_query(F.data == "menu")
async def cb_menu(c: CallbackQuery):
    u = await get_user(c.from_user.id)
    await c.message.edit_text(f"<b>🎲 Star Arcade</b>\n\nБаланс: <b>{u['balance']} ⭐</b>", reply_markup=main_menu(u["balance"]))
    await c.answer()

@dp.callback_query(F.data == "pay:menu")
async def cb_pay(c: CallbackQuery):
    kb = InlineKeyboardBuilder()
    for p in STAR_PACKS:
        kb.button(text=f"{p} ⭐", callback_data=f"pay:buy:{p}")
    kb.button(text="◀️ Назад", callback_data="menu")
    kb.adjust(3, 3, 1)
    await c.message.edit_text("💫 <b>Пополнить Stars</b>\n\nВыбери пакет:", reply_markup=kb.as_markup())
    await c.answer()

@dp.callback_query(F.data.startswith("pay:buy:"))
async def cb_buy(c: CallbackQuery):
    pack = int(c.data.split(":")[2])
    await ensure_user(c.from_user.id, c.from_user.username)
    await c.message.answer_invoice(
        title=f"Star Arcade — {pack} ⭐", description=f"Пополнение баланса на {pack} Stars. Вывода нет.",
        payload=f"deposit:{c.from_user.id}:{pack}", provider_token="", currency="XTR",
        prices=[LabeledPrice(label=f"{pack} Stars", amount=pack)])
    await c.answer()

@dp.pre_checkout_query()
async def pre_checkout(q: PreCheckoutQuery):
    try:
        kind, uid, amount = q.invoice_payload.split(":")
        if kind != "deposit" or int(uid) != q.from_user.id:
            await q.answer(ok=False, error_message="Ошибка"); return
    except Exception:
        await q.answer(ok=False, error_message="Ошибка"); return
    await q.answer(ok=True)

@dp.message(F.successful_payment)
async def on_payment(m: Message):
    kind, uid, amount = m.successful_payment.invoice_payload.split(":")
    amount = int(amount)
    if int(uid) != m.from_user.id: return
    bal = await add_balance(m.from_user.id, amount, deposit=True)
    await m.answer(f"✅ Зачислено <b>{amount} ⭐</b>\nБаланс: <b>{bal} ⭐</b>", reply_markup=main_menu(bal))

@dp.callback_query(F.data.startswith("game:"))
async def cb_game(c: CallbackQuery):
    game = c.data.split(":")[1]
    title = "🎰 Рулетка" if game == "roulette" else "🪙 Монетка"
    await c.message.edit_text(f"<b>{title}</b>\n\nВыбери ставку:", reply_markup=stake_kb(game))
    await c.answer()

@dp.callback_query(F.data.startswith("stake:"))
async def cb_stake(c: CallbackQuery):
    _, game, s = c.data.split(":")
    stake = int(s)
    u = await get_user(c.from_user.id)
    if not u or u["balance"] < stake:
        await c.answer(f"Недостаточно Stars. Баланс: {u['balance'] if u else 0}", show_alert=True); return
    if game == "roulette":
        n = spin_roulette(); bet = "red"; payout = roulette_payout(n, bet, stake)
        try: bal = await place_bet(c.from_user.id, stake, payout, "roulette", f"{bet}:{n}")
        except ValueError: await c.answer("Недостаточно Stars", show_alert=True); return
        color = "🔴" if n in RED else ("⚫" if n != 0 else "🟢")
        txt = f"🎰 Выпало: {color} <b>{n}</b>\nСтавка: {stake} ⭐\n" + (f"Выигрыш: <b>+{payout} ⭐</b>" if payout else "Проигрыш.") + f"\nБаланс: <b>{bal} ⭐</b>"
        await c.message.edit_text(txt, reply_markup=main_menu(bal))
    else:
        won, mult = flip_coin("heads"); payout = stake * mult if won else 0
        try: bal = await place_bet(c.from_user.id, stake, payout, "coin", "heads")
        except ValueError: await c.answer("Недостаточно Stars", show_alert=True); return
        txt = f"🪙 Результат: <b>Орел</b>\nСтавка: {stake} ⭐\n" + (f"Выигрыш: <b>+{payout} ⭐</b>" if payout else "Проигрыш.") + f"\nБаланс: <b>{bal} ⭐</b>"
        await c.message.edit_text(txt, reply_markup=main_menu(bal))
    await c.answer()

async def main():
    await init_db()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
