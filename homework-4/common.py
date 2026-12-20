import json
import sqlite3
import time
from contextlib import closing, contextmanager
from threading import Thread

import pika
from fastapi import FastAPI

@contextmanager
def database():
    with closing(sqlite3.connect("/data/market.db", timeout=10)) as db:
        db.row_factory = sqlite3.Row
        with db:
            yield db


def enqueue(db, event):
    db.execute("INSERT INTO outbox (body) VALUES (?)", (json.dumps(event),))


def send_next(channel, queue):
    with database() as db:
        event = db.execute("SELECT * FROM outbox ORDER BY id LIMIT 1").fetchone()
    if not event:
        return False

    channel.basic_publish(
        exchange="", routing_key=queue, body=event["body"],
        properties=pika.BasicProperties(delivery_mode=2), mandatory=True
    )
    # Удаляем событие только после подтверждения RabbitMQ.
    with database() as db:
        db.execute("DELETE FROM outbox WHERE id = ?", (event["id"],))
    return True


def exchange(incoming, outgoing, handle):
    credentials = pika.PlainCredentials("market", "local-demo")
    params = pika.ConnectionParameters("rabbit", credentials=credentials, blocked_connection_timeout=10)
    with pika.BlockingConnection(params) as connection:
        channel = connection.channel()
        channel.queue_declare(incoming, durable=True)
        channel.queue_declare(outgoing, durable=True)
        channel.confirm_delivery()

        while True:
            sent = send_next(channel, outgoing)
            message, _, body = channel.basic_get(incoming)
            if message:
                handle(json.loads(body))
                channel.basic_ack(message.delivery_tag)
            elif not sent:
                connection.sleep(0.25)


def worker(incoming, outgoing, handle):
    while True:
        try:
            exchange(incoming, outgoing, handle)
        except (pika.exceptions.AMQPError, OSError, sqlite3.Error) as error:
            print("Retry in 2 seconds:", repr(error))
            time.sleep(2)


def create_app(name, schema, incoming, outgoing, handle):
    with database() as db:
        db.execute("CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT)")
        db.executescript(schema)
    Thread(target=worker, args=(incoming, outgoing, handle), daemon=True).start()
    return FastAPI(title=name, docs_url=f"/{name}/docs",
                   openapi_url=f"/{name}/openapi.json", redoc_url=None)
