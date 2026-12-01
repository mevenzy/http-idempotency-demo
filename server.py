"""Локальный HTTP-сервер для демонстрации повторов заказа"""

import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def open_database(path):
    connection = sqlite3.connect(path, timeout=10)
    connection.execute("PRAGMA busy_timeout = 10000")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cart_json TEXT NOT NULL,
            idempotency_key TEXT UNIQUE,
            request_hash TEXT
        )
    """)
    return connection


def create_order(path, cart, key):
    cart_json = json.dumps(cart, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    request_hash = hashlib.sha256(cart_json.encode("utf-8")).hexdigest()
    with closing(open_database(path)) as connection, connection:
        # Блокировка записи охватывает поиск и вставку. Ограничение UNIQUE защищает ключ и при записи в таблицу другим обработчиком
        connection.execute("BEGIN IMMEDIATE")
        if key is not None:
            existing = connection.execute(
                "SELECT id, request_hash FROM orders WHERE idempotency_key = ?", (key,)
            ).fetchone()
            if existing:
                if existing[1] != request_hash:
                    return 409, {"error": "key already used with a different cart"}
                return 200, {"order_id": existing[0], "replayed": True}

        cursor = connection.execute(
            "INSERT INTO orders (cart_json, idempotency_key, request_hash) VALUES (?, ?, ?)",
            (cart_json, key, request_hash),
        )
        return 201, {"order_id": cursor.lastrowid, "replayed": False}


def make_handler(database_path):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def respond(self, status, data):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != "/orders":
                self.respond(404, {"error": "not found"})
                return
            with closing(open_database(database_path)) as connection:
                rows = connection.execute(
                    "SELECT id, cart_json, idempotency_key FROM orders ORDER BY id"
                ).fetchall()
            self.respond(200, {"orders": [
                {"id": row[0], "cart": json.loads(row[1]), "key": row[2]} for row in rows
            ]})

        def do_POST(self):
            if self.path not in ("/naive/orders", "/orders"):
                self.respond(404, {"error": "not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 1 or length > 10000:
                    raise ValueError("invalid body size")
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict) or not isinstance(data.get("cart"), list):
                    raise ValueError("cart must be a list")
                key = None
                if self.path == "/orders":
                    key = self.headers.get("Idempotency-Key")
                    if not key or len(key) > 200:
                        raise ValueError("Idempotency-Key is required (1-200 characters)")
                status, result = create_order(database_path, data["cart"], key)
            except (ValueError, json.JSONDecodeError) as error:
                self.respond(400, {"error": str(error)})
                return
            except sqlite3.Error:
                self.respond(503, {"error": "database unavailable"})
                return

            # Только для демонстрации: заказ уже сохранён, но ответ не отправляем
            if self.headers.get("X-Demo-Drop-Response") == "yes":
                self.close_connection = True
                return
            self.respond(status, result)

    return Handler


def start_server(database_path, host="127.0.0.1", port=8765):
    return ThreadingHTTPServer((host, port), make_handler(database_path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path(__file__).with_name("orders.sqlite3"))
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = start_server(args.db, port=args.port)
    print(f"Сервер: http://127.0.0.1:{server.server_port}; база: {args.db}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
