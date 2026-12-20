import json
import random
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, urlopen

import pika

user = random.randint(1, 10**10)


def call(path, post=False):
    method = "POST" if post else "GET"
    with urlopen(Request("http://gateway" + path, method=method), timeout=5) as response:
        return json.load(response)


def order(amount):
    return call(f"/orders?user_id={user}&amount={amount}&description=test", True)["id"]


def wait_result(order_id):
    for _ in range(100):
        result = call(f"/orders/{order_id}?user_id={user}")
        if result["status"] != "NEW":
            return result["status"]
        time.sleep(0.2)
    raise RuntimeError("Order is still NEW")


def balance():
    return call(f"/payments/balance?user_id={user}")["balance"]


for service in ["payments", "orders"]:
    print(service, list(call(f"/{service}/openapi.json")["paths"]))

assert wait_result(order(10)) == "CANCELLED"
call(f"/payments/accounts?user_id={user}", True)
call(f"/payments/top-up?user_id={user}&amount=100", True)
first = order(30)
assert wait_result(first) == "FINISHED"
assert balance() == 70

# снова отправляем уже оплаченный заказ
credentials = pika.PlainCredentials("market", "local-demo")
with pika.BlockingConnection(pika.ConnectionParameters("rabbit", credentials=credentials)) as conn:
    channel = conn.channel()
    channel.confirm_delivery()
    event = {"order_id": first, "user_id": user, "amount": 30}
    channel.basic_publish("", "payment_requests", json.dumps(event), mandatory=True)

with ThreadPoolExecutor(4) as pool:
    ids = list(pool.map(order, [50, 50, 50, 50]))
statuses = [wait_result(i) for i in ids]
assert statuses.count("FINISHED") == 1
assert statuses.count("CANCELLED") == 3
assert balance() == 20
assert len(call(f"/orders?user_id={user}")) == 6

def deposit(_):
    call(f"/payments/top-up?user_id={user}&amount=1", True)


with ThreadPoolExecutor(4) as pool:
    list(pool.map(deposit, range(10)))
assert balance() == 30

print("все тесты пройдены!!!")
