"""ConfirmingPublisher'ın confirm eşleştirmesi, sahte bir pika kanalıyla."""

import threading

import pika
from pika import spec

from crm_messaging.publisher import ConfirmingPublisher, OutgoingMessage


class Frame:
    def __init__(self, method):
        self.method = method


class FakeChannel:
    def __init__(self, script):
        self.script = script  # tag → "ack" | "nack" | "return" | "none" | "early"
        self.tag = 0
        self.on_confirm = self.on_return = None
        self.is_open = True

    def add_on_return_callback(self, cb):
        self.on_return = cb

    def confirm_delivery(self, cb):
        self.on_confirm = cb

    def basic_publish(self, exchange, routing_key, body, properties, mandatory, on_publish):
        self.tag += 1
        tag, outcome = self.tag, self.script[self.tag]
        if outcome == "early":  # confirm, tag kaydından önce gelir
            self.on_confirm(Frame(spec.Basic.Ack(delivery_tag=tag)))
            on_publish(tag)
            return
        on_publish(tag)

        def later():
            if outcome == "return":
                self.on_return(self, spec.Basic.Return(312, "NO_ROUTE"), properties, body)
            if outcome in ("ack", "return"):
                self.on_confirm(Frame(spec.Basic.Ack(delivery_tag=tag)))
            elif outcome == "nack":
                self.on_confirm(Frame(spec.Basic.Nack(delivery_tag=tag)))

        threading.Thread(target=later).start()


class FakeConnection:
    def __init__(self, channel):
        self._channel = channel

    def channel(self):
        return self._channel


def msg(key):
    return OutgoingMessage(key, "ex", "rk", b"{}", pika.BasicProperties(message_id=key))


def test_maps_each_confirm_to_its_message():
    ch = FakeChannel({1: "ack", 2: "nack", 3: "return", 4: "early", 5: "none"})
    pub = ConfirmingPublisher(FakeConnection(ch))
    results = pub.publish_many([msg(k) for k in "abcde"], timeout=0.5)
    assert results == {
        "a": None,
        "b": "nack",
        "c": "returned: 312 NO_ROUTE",
        "d": None,
        "e": "confirm_timeout",
    }


def test_multiple_ack_confirms_all_lower_tags():
    ch = FakeChannel({1: "none", 2: "none"})
    pub = ConfirmingPublisher(FakeConnection(ch))
    done = {}

    def run():
        done.update(pub.publish_many([msg("a"), msg("b")], timeout=2))

    t = threading.Thread(target=run)
    t.start()
    while ch.tag < 2:
        pass
    pub._on_confirm(Frame(spec.Basic.Ack(delivery_tag=2, multiple=True)))
    t.join()
    assert done == {"a": None, "b": None}
