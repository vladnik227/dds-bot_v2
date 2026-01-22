from datetime import datetime, timedelta, date
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message

from app.db import add_tx, sum_by_day, sum_by_range, top_categories

router = Router()


# --- Синонимы для счета и проекта (можешь дополнять) ---
ACCOUNT_ALIASES = {
    "нал": "нал",
    "наличка": "нал",
    "кэш": "нал",
    "карта": "карта",
    "карточка": "карта",
    "рс": "р/с",
    "р/с": "р/с",
    "расчетный": "р/с",
    "расчётный": "р/с",
}

PROJECT_ALIASES = {
    "медведь": "Медведь и Рыба",
    "мир": "Медведь и Рыба",
    "рыба": "Медведь и Рыба",
    "левел": "ЛЕВЕЛ",
    "level": "ЛЕВЕЛ",
    "личное": "личное",
}


def _today() -> date:
    return datetime.now().date()


def _fmt(x: float) -> str:
    return f"{x:,.2f}".replace(",", " ")


def parse_line_human(text: str) -> dict:
    """
    Твой формат:
      + 1500 доставка нал Медведь комментарий...
      - 700 упаковка карта ЛЕВЕЛ
    Правило:
      знак  сумма  категория  счёт  проект  (комментарий...)
    """
    t = (text or "").strip()
    if not t:
        raise ValueError("пустое сообщение")

    # 1) знак
    if t[0] not in "+-":
        raise ValueError("сообщение должно начинаться с + или -")

    sign = t[0]
    ttype = "income" if sign == "+" else "expense"

    # 2) убираем знак и лишние пробелы
    rest = t[1:].strip()

    # 3) разрешаем "+ 1500" и "+1500"
    parts = rest.split()
    if len(parts) < 4:
        raise ValueError("нужен формат: + сумма категория счёт проект (комментарий)")

    # 4) сумма
    amount_str = parts[0].replace(",", ".")
    try:
        amount = float(amount_str)
    except:
        raise ValueError("сумма должна быть числом, пример: + 1500 доставка нал Медведь")

    # 5) категория / счёт / проект
    category = parts[1]

    account_raw = parts[2].lower()
    project_raw = parts[3].lower()

    account = ACCOUNT_ALIASES.get(account_raw)
    if not account:
        raise ValueError("счёт должен быть: нал / карта / рс")

    project = PROJECT_ALIASES.get(project_raw)
    if not project:
        raise ValueError("проект должен быть: Медведь / ЛЕВЕЛ / личное")

    # 6) комментарий
    comment = " ".join(parts[4:]).strip() if len(parts) > 4 else ""

    return {
        "ttype": ttype,
        "amount": amount,
        "category": category,
        "account": account,
        "project": project,
        "comment": comment,
    }


def build_report(title: str, date_from: str, date_to: str, inc: float, exp: float, top_exp: list[tuple[str, float]]) -> str:
    net = inc - exp
    if top_exp:
        lines = "\n".join([f"• {c}: {_fmt(a)}" for c, a in top_exp])
    else:
        lines = "—"
    return (
        f"{title}\n"
        f"Период: {date_from} — {date_to}\n\n"
        f"✅ Доход: {_fmt(inc)}\n"
        f"❌ Расход: {_fmt(exp)}\n"
        f"📌 Итог: {_fmt(net)}\n\n"
        f"🔥 Топ расходов:\n{lines}"
    )


@router.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "👋 Привет! Это бот учёта ДДС.\n\n"
        "Как добавлять:\n"
        "• Доход:  + 1500 доставка нал Медведь\n"
        "• Расход: - 700 упаковка карта ЛЕВЕЛ\n\n"
        "Формат:\n"
        "+ сумма [категория] [счёт] [проект] (комментарий)\n"
        "- сумма [категория] [счёт] [проект] (комментарий)\n\n"
        "Счёт: нал / карта / рс\n"
        "Проект: Медведь / ЛЕВЕЛ / личное\n\n"
        "Отчёты: /day /week /month"
    )


@router.message(Command("day"))
async def cmd_day(message: Message):
    user_id = message.from_user.id
    d = _today().strftime("%Y-%m-%d")
    inc, exp = await sum_by_day(user_id, d)
    top_exp = await top_categories(user_id, d, d, "expense", limit=5)
    await message.answer(build_report("📍 Отчёт за день", d, d, inc, exp, top_exp))


@router.message(Command("week"))
async def cmd_week(message: Message):
    user_id = message.from_user.id
    today = _today()
    date_to = today.strftime("%Y-%m-%d")
    date_from = (today - timedelta(days=6)).strftime("%Y-%m-%d")
    inc, exp = await sum_by_range(user_id, date_from, date_to)
    top_exp = await top_categories(user_id, date_from, date_to, "expense", limit=5)
    await message.answer(build_report("🗓️ Отчёт за неделю", date_from, date_to, inc, exp, top_exp))


@router.message(Command("month"))
async def cmd_month(message: Message):
    user_id = message.from_user.id
    today = _today()
    date_to = today.strftime("%Y-%m-%d")
    date_from = today.replace(day=1).strftime("%Y-%m-%d")
    inc, exp = await sum_by_range(user_id, date_from, date_to)
    top_exp = await top_categories(user_id, date_from, date_to, "expense", limit=5)
    await message.answer(build_report("📅 Отчёт за месяц", date_from, date_to, inc, exp, top_exp))


@router.message(F.text)
async def on_text(message: Message):
    text = (message.text or "").strip()

    # команды не трогаем
    if text.startswith("/"):
        return

    try:
        p = parse_line_human(text)
    except ValueError as e:
        await message.answer(
            f"❗ Не понял. {e}\n\n"
            "Примеры:\n"
            "+ 1500 доставка нал Медведь\n"
            "- 700 упаковка карта ЛЕВЕЛ\n"
            "- 700 упаковка карта ЛЕВЕЛ пакеты для вакуума"
        )
        return

    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    await add_tx(
        user_id=message.from_user.id,
        created_at=created_at,
        ttype=p["ttype"],
        amount=p["amount"],
        category=p["category"],
        account=p["account"],
        project=p["project"],
        comment=p["comment"],
    )

    await message.answer(
        "✅ Записано\n"
        f"{'Доход' if p['ttype']=='income' else 'Расход'}: {_fmt(p['amount'])}\n"
        f"Категория: {p['category']}\n"
        f"Счёт: {p['account']}\n"
        f"Проект: {p['project']}\n"
        f"Комментарий: {p['comment'] or '—'}"
    )
