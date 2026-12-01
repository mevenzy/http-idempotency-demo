"""Запуск четырёх сценариев повтора заказа с временной базой."""

import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from http.client import RemoteDisconnected
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from server import start_server


def request(base, path, cart=None, key=None, drop=False):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Idempotency-Key"] = key
    if drop:
        headers["X-Demo-Drop-Response"] = "yes"
    body = None if cart is None else json.dumps({"cart": cart}).encode("utf-8")
    req = Request(base + path, data=body, headers=headers,
                  method="POST" if cart is not None else "GET")
    try:
        with urlopen(req, timeout=5) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)
    except RemoteDisconnected:
        return "нет ответа", None


def show(label, base):
    _, state = request(base, "/orders")
    print(f"{label}: {state['orders']}")
    return state["orders"]


with tempfile.TemporaryDirectory() as directory:
    server = start_server(Path(directory) / "orders.sqlite3", port=0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        print("1. Ответ потерялся после сохранения заказа")
        first = request(base, "/naive/orders", ["book"], drop=True)
        second = request(base, "/naive/orders", ["book"])
        orders = show("После повтора без ключа", base)
        assert first[0] == "нет ответа" and second[0] == 201 and len(orders) == 2

        print("\n2. Повтор с тем же ключом идемпотентности")
        first = request(base, "/orders", ["pen"], key="purchase-1", drop=True)
        second = request(base, "/orders", ["pen"], key="purchase-1")
        orders = show("После повтора с ключом", base)
        assert first[0] == "нет ответа" and second[0] == 200
        assert second[1]["replayed"] is True and len(orders) == 3

        print("\n3. Два одновременных запроса с одним ключом")
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda _: request(base, "/orders", ["lamp"], key="purchase-2"), range(2)))
        orders = show("После одновременных запросов", base)
        assert sorted(status for status, _ in replies) == [200, 201] and len(orders) == 4

        print("\n4. Тот же ключ с другой корзиной")
        conflict = request(base, "/orders", ["chair"], key="purchase-1")
        orders = show("После запроса с изменённой корзиной", base)
        assert conflict[0] == 409 and len(orders) == 4
        print("\nВсе четыре сценария прошли. Временная база удалена.")
    finally:
        server.shutdown()
        server.server_close()
        thread.join()