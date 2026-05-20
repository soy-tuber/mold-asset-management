"""金型資産管理DB スキーマ定義"""
import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "mold.db")


def create_tables(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS partners (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, contact TEXT, phone TEXT, address TEXT, notes TEXT
        );
        CREATE TABLE IF NOT EXISTS molds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mold_code TEXT UNIQUE NOT NULL, mold_name TEXT NOT NULL, mold_type TEXT,
            product_name TEXT, customer TEXT, department_name TEXT, department_code TEXT,
            ownership_type TEXT DEFAULT '自社所有', partner_id INTEGER,
            acquisition_date TEXT, acquisition_cost REAL, book_value REAL,
            useful_life INTEGER DEFAULT 8, storage_deadline TEXT,
            status TEXT DEFAULT '稼働中', last_inspection TEXT,
            last_shot_count INTEGER DEFAULT 0, max_shot_count INTEGER,
            notes TEXT,
            created_at TEXT DEFAULT (datetime('now','localtime')),
            updated_at TEXT DEFAULT (datetime('now','localtime')),
            FOREIGN KEY(partner_id) REFERENCES partners(id)
        );
        CREATE TABLE IF NOT EXISTS storage_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mold_id INTEGER NOT NULL, from_partner_id INTEGER,
            to_partner_id INTEGER NOT NULL, transfer_date TEXT NOT NULL,
            reason TEXT, notes TEXT, FOREIGN KEY(mold_id) REFERENCES molds(id)
        );
        CREATE TABLE IF NOT EXISTS inspections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mold_id INTEGER NOT NULL, inspection_date TEXT NOT NULL,
            inspector TEXT, condition TEXT, shot_count INTEGER,
            photo_path TEXT, notes TEXT, FOREIGN KEY(mold_id) REFERENCES molds(id)
        );
        CREATE TABLE IF NOT EXISTS mold_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mold_id INTEGER NOT NULL, action TEXT NOT NULL, snapshot TEXT NOT NULL,
            changed_at TEXT DEFAULT (datetime('now','localtime')),
            changed_by TEXT DEFAULT 'user'
        );
        CREATE INDEX IF NOT EXISTS idx_mold_code ON molds(mold_code);
        CREATE INDEX IF NOT EXISTS idx_mold_partner ON molds(partner_id);
        CREATE INDEX IF NOT EXISTS idx_mold_status ON molds(status);
        CREATE INDEX IF NOT EXISTS idx_mold_deadline ON molds(storage_deadline);
        CREATE INDEX IF NOT EXISTS idx_mold_dept ON molds(department_code);
        CREATE INDEX IF NOT EXISTS idx_inspection_mold ON inspections(mold_id);
        CREATE INDEX IF NOT EXISTS idx_history_mold ON mold_history(mold_id);
    """)
    conn.commit()


if __name__ == "__main__":
    conn = sqlite3.connect(DB_PATH)
    create_tables(conn)
    conn.close()
    print(f"Schema ready: {DB_PATH}")
