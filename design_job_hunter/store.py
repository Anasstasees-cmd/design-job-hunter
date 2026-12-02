"""Persistent outbox: no lost pending items on ordinary restart."""
import sqlite3
import time
from .classify import fingerprint


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute('''CREATE TABLE IF NOT EXISTS outbox (
            id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL,
            message_id INTEGER NOT NULL, digest TEXT NOT NULL UNIQUE,
            body TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0,
            created REAL NOT NULL, UNIQUE(chat_id, message_id))''')
        columns = {row[1] for row in self.db.execute('PRAGMA table_info(outbox)')}
        if 'original' not in columns:
            self.db.execute("ALTER TABLE outbox ADD COLUMN original TEXT NOT NULL DEFAULT ''")
        self.db.commit()

    def original(self, item_id):
        row = self.db.execute('SELECT original FROM outbox WHERE id=?', (item_id,)).fetchone()
        return row[0] if row else ''

    def enqueue(self, chat_id, message_id, text, body):
        cursor = self.db.execute('''INSERT OR IGNORE INTO outbox
            (chat_id, message_id, digest, body, created, original) VALUES (?, ?, ?, ?, ?, ?)''',
            (chat_id, message_id, fingerprint(text), body, time.time(), text))
        self.db.commit()
        return cursor.rowcount == 1

    def pending(self):
        return self.db.execute('SELECT id, chat_id, body FROM outbox WHERE sent=0 ORDER BY id LIMIT 1').fetchone()

    def delivered(self, item_id):
        self.db.execute("UPDATE outbox SET sent=1, body='', original='' WHERE id=?", (item_id,))
        self.db.commit()

    def discard(self, item_id):
        self.db.execute('DELETE FROM outbox WHERE id=? AND sent=0', (item_id,))
        self.db.commit()

    def count(self):
        return self.db.execute('SELECT count(*) FROM outbox WHERE sent=0').fetchone()[0]

    def close(self):
        self.db.close()
