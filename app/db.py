import os
import aiosqlite
import asyncpg

DB_PATH = "data.sqlite3"


def _db_url() -> str:
    # Railway даст DATABASE_URL для Postgres
    return (os.getenv("DATABASE_URL") or "").strip()


def _is_postgres(url: str) -> bool:
    return url.startswith("postgres://") or url.startswith("postgresql://")


async def init_db():
    url = _db_url()
    if _is_postgres(url):
        conn = await asyncpg.connect(url)
        try:
            await conn.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                created_at TIMESTAMP NOT NULL,
                ttype TEXT NOT NULL,
                amount DOUBLE PRECISION NOT NULL,
                category TEXT NOT NULL,
                account TEXT NOT NULL,
                project TEXT NOT NULL,
                comment TEXT NOT NULL
            );
            """)
        finally:
            await conn.close()
        return

    # Локально (без DATABASE_URL) — SQLite
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,   -- 'YYYY-MM-DD HH:MM:SS'
            ttype TEXT NOT NULL,
            amount REAL NOT NULL,
            category TEXT NOT NULL,
            account TEXT NOT NULL,
            project TEXT NOT NULL,
            comment TEXT NOT NULL
        );
        """)
        await db.commit()


async def add_tx(user_id: int, created_at: str, ttype: str, amount: float,
                 category: str, account: str, project: str, comment: str):
    url = _db_url()
    if _is_postgres(url):
        conn = await asyncpg.connect(url)
        try:
            await conn.execute(
                "INSERT INTO transactions (user_id, created_at, ttype, amount, category, account, project, comment) "
                "VALUES ($1, $2, $3, $4, $5, $6, $7, $8)",
                user_id, created_at, ttype, amount, category, account, project, comment
            )
        finally:
            await conn.close()
        return

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO transactions (user_id, created_at, ttype, amount, category, account, project, comment) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, created_at, ttype, amount, category, account, project, comment)
        )
        await db.commit()


async def sum_by_day(user_id: int, day_prefix: str):
    # day_prefix: 'YYYY-MM-DD'
    url = _db_url()
    if _is_postgres(url):
        conn = await asyncpg.connect(url)
        try:
            rows = await conn.fetch(
                """
                SELECT ttype, COALESCE(SUM(amount),0) AS total
                FROM transactions
                WHERE user_id=$1 AND to_char(created_at, 'YYYY-MM-DD') = $2
                GROUP BY ttype
                """,
                user_id, day_prefix
            )
        finally:
            await conn.close()

        inc = 0.0
        exp = 0.0
        for r in rows:
            if r["ttype"] == "income":
                inc = float(r["total"] or 0)
            elif r["ttype"] == "expense":
                exp = float(r["total"] or 0)
        return inc, exp

    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT ttype, COALESCE(SUM(amount),0) "
            "FROM transactions WHERE user_id=? AND created_at LIKE ? GROUP BY ttype",
            (user_id, f"{day_prefix}%")
        )
        rows = await cur.fetchall()

    inc = 0.0
    exp = 0.0
    for ttype, total in rows:
        if ttype == "income":
            inc = float(total or 0)
        elif ttype == "expense":
            exp = float(total or 0)
    return inc, exp


async def sum_by_range(user_id: int, date_from: str, date_to: str):
    # date_from/date_to: 'YYYY-MM-DD' (включительно)
    url = _db_url()
    if _is_postgres(url):
        conn = await asyncpg.connect(url)
        try:
            row = await conn.fetchrow(
                """
                SELECT
                  COALESCE(SUM(CASE WHEN ttype='income' THEN amount END), 0) AS inc,
                  COALESCE(SUM(CASE WHEN ttype='expense' THEN amount END), 0) AS exp
                FROM transactions
                WHERE user_id=$1
                  AND created_at::date BETWEEN $2::date AND $3::date
                """,
                user_id, date_from, date_to
            )
        finally:
            await conn.close()
        return float(row["inc"] or 0), float(row["exp"] or 0)

    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            """
            SELECT
              COALESCE(SUM(CASE WHEN ttype='income' THEN amount END), 0) AS inc,
              COALESCE(SUM(CASE WHEN ttype='expense' THEN amount END), 0) AS exp
            FROM transactions
            WHERE user_id=?
              AND DATE(created_at) BETWEEN DATE(?) AND DATE(?)
            """,
            (user_id, date_from, date_to)
        )
        row = await cur.fetchone()
    return float(row[0] or 0), float(row[1] or 0)


async def top_categories(user_id: int, date_from: str, date_to: str, ttype: str, limit: int = 5):
    url = _db_url()
    if _is_postgres(url):
        conn = await asyncpg.connect(url)
        try:
            rows = await conn.fetch(
                """
                SELECT category, COALESCE(SUM(amount), 0) AS total
                FROM transactions
                WHERE user_id=$1
                  AND ttype=$2
                  AND created_at::date BETWEEN $3::date AND $4::date
                GROUP BY category
                ORDER BY total DESC
                LIMIT $5
                """,
                user_id, ttype, date_from, date_to, limit
            )
        finally:
            await conn.close()
        return [(r["category"], float(r["total"] or 0)) for r in rows]

    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            """
            SELECT category, COALESCE(SUM(amount), 0) AS total
            FROM transactions
            WHERE user_id=?
              AND ttype=?
              AND DATE(created_at) BETWEEN DATE(?) AND DATE(?)
            GROUP BY category
            ORDER BY total DESC
            LIMIT ?
            """,
            (user_id, ttype, date_from, date_to, limit)
        )
        rows = await cur.fetchall()
    return [(r[0], float(r[1] or 0)) for r in rows]
