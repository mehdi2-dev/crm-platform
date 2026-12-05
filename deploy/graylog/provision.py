"""Graylog kurulumu (ADR-0019): GELF UDP girişi ve JSON log alanlarını ayıran pipeline.
Tekrar çalıştırılabilir: var olanı atlar. Yalnızca standart kütüphane. Sonunda sık
kullanılan arama sorgularını yazdırır.

Docker GELF log driver'ı her container satırını `message` alanında gönderir; uygulamalar
tek satır JSON yazdığı için pipeline bu JSON'dan `correlation_id`, `service`, `level` gibi
alanları ayırır ve `message`'ı okunabilir metinle değiştirir. Böylece bir isteğin tüm
servislerdeki izi `correlation_id:<id>` aramasıyla bulunur.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request

URL = os.environ.get("GRAYLOG_URL", "http://graylog:9000").rstrip("/")
AUTH = base64.b64encode(
    f"{os.environ.get('GRAYLOG_USER', 'admin')}:{os.environ['GRAYLOG_PASSWORD']}".encode()
).decode()
DEFAULT_STREAM = "000000000000000000000001"
INPUT_TITLE = "GELF UDP (Docker log driver)"
RULE_TITLE = "JSON log alanları"
PIPELINE_TITLE = "CRM JSON logları"

# Uygulama JSON'undaki alanlar (crm_common.logging). `timestamp` alınmaz: Graylog'un kendi
# zaman damgası Docker'dan gelir ve tip çakışması yaratmasın.
FIELDS = [
    "level",
    "service",
    "logger",
    "correlation_id",
    "user_id",
    "event_type",
    "message_id",
    "consumer",
    "queue",
    "job",
    "error_code",
    "request_id",
    "exception",
    "status",
    "method",
    "path",
    "duration_ms",
    "routing_key",
    "error_type",
]

RULE_SOURCE = (
    f'rule "{RULE_TITLE}"\n'
    "when\n"
    '  has_field("message") && starts_with(to_string($message.message), "{")\n'
    "then\n"
    "  let json = parse_json(to_string($message.message));\n"
    # `message` da haritada: ham JSON satırı okunabilir metinle değiştirilir.
    "  let paths = {" + ", ".join(f'{f}: "$.{f}"' for f in [*FIELDS, "message"]) + "};\n"
    "  set_fields(select_jsonpath(json, paths));\n"
    "end\n"
)

SEARCHES = {
    "Hatalar (tüm servisler)": "level:ERROR OR level:CRITICAL",
    "Bir isteğin izi (correlation_id değerini girin)": 'correlation_id:"<id>"',
    "DLQ'ya düşen mesajlar": "message:DLQ OR error_type:permanent",
}


def call(method: str, path: str, body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        f"{URL}{path}", data=data, method=method,
        headers={"Authorization": f"Basic {AUTH}", "Content-Type": "application/json",
                 "Accept": "application/json", "X-Requested-By": "crm-provision"},
    )  # fmt: skip
    with urllib.request.urlopen(request, timeout=15) as response:
        raw = response.read()
        return json.loads(raw) if raw else None


def wait_ready(timeout: float = 300) -> None:
    """`/api/system/lbstatus` düz metin döner: ALIVE olana kadar bekle."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{URL}/api/system/lbstatus", timeout=5) as response:
                if response.read().strip() == b"ALIVE":
                    return
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            pass
        time.sleep(3)
    sys.exit("Graylog hazır olmadı")


def ensure_input() -> str:
    for item in call("GET", "/api/system/inputs")["inputs"]:
        if item["title"] == INPUT_TITLE:
            print("GELF girişi zaten var")
            return item["id"]
    created = call("POST", "/api/system/inputs", {
        "title": INPUT_TITLE, "type": "org.graylog2.inputs.gelf.udp.GELFUDPInput", "global": True,
        "configuration": {"bind_address": "0.0.0.0", "port": 12201, "recv_buffer_size": 262144,
                          "decompress_size_limit": 8388608},
    })  # fmt: skip
    print("GELF girişi oluşturuldu")
    return created["id"]


def ensure_pipeline() -> None:
    rules = call("GET", "/api/system/pipelines/rule")
    rule = next((r for r in rules if r["title"] == RULE_TITLE), None)
    if rule is None:
        body = {"title": RULE_TITLE, "description": "crm_common JSON log", "source": RULE_SOURCE}
        call("POST", "/api/system/pipelines/rule", body)
        print("Pipeline kuralı oluşturuldu")
    else:
        call("PUT", f"/api/system/pipelines/rule/{rule['id']}",
             {**rule, "source": RULE_SOURCE})  # fmt: skip
        print("Pipeline kuralı güncellendi")

    pipelines = call("GET", "/api/system/pipelines/pipeline")
    pipeline = next((p for p in pipelines if p["title"] == PIPELINE_TITLE), None)
    if pipeline is None:
        source = f'pipeline "{PIPELINE_TITLE}"\nstage 0 match either\nrule "{RULE_TITLE}"\nend\n'
        pipeline = call("POST", "/api/system/pipelines/pipeline",
                        {"title": PIPELINE_TITLE, "description": "", "source": source})  # fmt: skip
        print("Pipeline oluşturuldu")
    connections = call("GET", "/api/system/pipelines/connections")
    connected = next((c for c in connections if c["stream_id"] == DEFAULT_STREAM), None)
    ids = set(connected["pipeline_ids"]) if connected else set()
    if pipeline["id"] not in ids:
        body = {"stream_id": DEFAULT_STREAM, "pipeline_ids": sorted(ids | {pipeline["id"]})}
        call("POST", "/api/system/pipelines/connections/to_stream", body)
        print("Pipeline varsayılan akışa bağlandı")


def ensure_processor_order() -> None:
    """Pipeline, mesaj filtrelerinden sonra çalışmalı (GELF alanları hazır olsun)."""
    config = call("GET", "/api/system/messageprocessors/config")
    order = config["processor_order"]
    names = [p["class_name"] for p in order]
    pipeline = "org.graylog.plugins.pipelineprocessor.processors.PipelineInterpreter"
    chain = "org.graylog2.messageprocessors.MessageFilterChainProcessor"
    if pipeline in names and chain in names and names.index(pipeline) < names.index(chain):
        order.sort(key=lambda p: 1 if p["class_name"] == pipeline else 0)
        call("PUT", "/api/system/messageprocessors/config", config)
        print("İşlemci sırası düzeltildi")


def main() -> None:
    wait_ready()
    ensure_input()
    ensure_pipeline()
    ensure_processor_order()
    print("Graylog hazır: http://logs.localhost:8080  (kullanıcı: admin)")
    print("Kayıtlı arama önerileri:")
    for title, query in SEARCHES.items():
        print(f"  {title}: {query}")


if __name__ == "__main__":
    main()
