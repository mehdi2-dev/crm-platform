"""DLQ inceleme ve yeniden işleme CLI'ı (AC-07, events.md §5.3).

    crm-dlq list <queue> [--limit 20]
    crm-dlq replay <queue> (--message-id ID | --all)
    crm-dlq purge <queue> --message-id ID

`<queue>` ana kuyruk adıdır (ör. `pdf.quote-created`); CLI `<queue>.dlq`'yu okur.
Replay mesajı varsayılan exchange üzerinden yalnızca `<queue>`'ya yayınlar; diğer
tüketicilere tekrar gitmez. Hata başlıkları ve `x-death` temizlenir, deneme sayacı sıfırlanır.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager

import pika

from crm_messaging.connection import connect
from crm_messaging.publisher import ConfirmingPublisher, OutgoingMessage
from crm_messaging.topology import QUEUES_BY_NAME

_STRIP = (
    "x-death",
    "x-first-death-",
    "x-last-death-",
    "x-error-",
    "x-attempts",
    "x-failed-at",
    "x-original-",
    "x-consumer",
    "x-delivery-count",
)


@contextmanager
def _dlq_messages(connection: pika.Connection, queue: str, limit: int | None) -> Iterator[list]:
    """DLQ'dan ack'lemeden mesaj okur; blok sonunda ack'lenmeyenler kuyruğa geri döner."""
    channel = connection.channel()
    messages = []
    try:
        while limit is None or len(messages) < limit:
            method, props, body = channel.basic_get(f"{queue}.dlq", auto_ack=False)
            if method is None:
                break
            messages.append((method, props, body))
        yield channel, messages
    finally:
        channel.close()  # ack'lenmeyen mesajlar kuyruğa geri döner


def _summary(props: pika.BasicProperties) -> dict:
    headers = props.headers or {}
    return {
        "message_id": props.message_id,
        "event_type": props.type,
        "error_type": headers.get("x-error-type"),
        "error_class": headers.get("x-error-class"),
        "error_message": headers.get("x-error-message"),
        "attempts": headers.get("x-attempts"),
        "failed_at": headers.get("x-failed-at"),
    }


def cmd_list(connection, queue: str, limit: int) -> int:
    with _dlq_messages(connection, queue, limit) as (_, messages):
        for _, props, _ in messages:
            print(json.dumps(_summary(props), ensure_ascii=False, default=str))
        print(f"# {len(messages)} mesaj gösterildi", file=sys.stderr)
    return 0


def cmd_replay(connection, queue: str, message_id: str | None) -> int:
    publisher = ConfirmingPublisher(connection)
    replayed = 0
    with _dlq_messages(connection, queue, None) as (channel, messages):
        for method, props, body in messages:
            if message_id and props.message_id != message_id:
                continue
            headers = {k: v for k, v in (props.headers or {}).items() if not k.startswith(_STRIP)}
            clean = pika.BasicProperties(
                message_id=props.message_id,
                type=props.type,
                app_id=props.app_id,
                timestamp=props.timestamp,
                content_type=props.content_type,
                delivery_mode=pika.DeliveryMode.Persistent,
                headers=headers,
            )
            error = publisher.publish(
                OutgoingMessage(props.message_id or "", "", queue, body, clean)
            )
            if error:
                print(f"{props.message_id}: yayınlanamadı ({error})", file=sys.stderr)
                continue
            channel.basic_ack(method.delivery_tag)
            replayed += 1
    publisher.close()
    print(f"# {replayed} mesaj {queue} kuyruğuna yeniden gönderildi", file=sys.stderr)
    return 0 if replayed or not message_id else 1


def cmd_purge(connection, queue: str, message_id: str) -> int:
    with _dlq_messages(connection, queue, None) as (channel, messages):
        for method, props, _ in messages:
            if props.message_id == message_id:
                channel.basic_ack(method.delivery_tag)
                print(f"# {message_id} silindi", file=sys.stderr)
                return 0
    print(f"# {message_id} bulunamadı", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="crm-dlq", description=__doc__.split("\n")[0])
    # Container'larda servis önekli değişken bulunur (ör. crm-consumer'da CRM_AMQP_URL).
    default_url = os.environ.get("AMQP_URL") or os.environ.get("CRM_AMQP_URL") or "amqp://localhost"
    parser.add_argument("--amqp-url", default=default_url)
    sub = parser.add_subparsers(dest="command", required=True)
    p_list = sub.add_parser("list")
    p_list.add_argument("queue")
    p_list.add_argument("--limit", type=int, default=20)
    p_replay = sub.add_parser("replay")
    p_replay.add_argument("queue")
    group = p_replay.add_mutually_exclusive_group(required=True)
    group.add_argument("--message-id")
    group.add_argument("--all", action="store_true")
    p_purge = sub.add_parser("purge")
    p_purge.add_argument("queue")
    p_purge.add_argument("--message-id", required=True)
    args = parser.parse_args(argv)

    if args.queue not in QUEUES_BY_NAME:
        parser.error(f"bilinmeyen kuyruk: {args.queue}")
    connection = connect(args.amqp_url, name="crm-dlq-cli")
    try:
        if args.command == "list":
            return cmd_list(connection, args.queue, args.limit)
        if args.command == "replay":
            return cmd_replay(connection, args.queue, None if args.all else args.message_id)
        return cmd_purge(connection, args.queue, args.message_id)
    finally:
        connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
