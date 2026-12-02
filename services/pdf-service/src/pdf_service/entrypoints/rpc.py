"""pdf-rpc: teklif önizleme RPC sunucusu (DB'siz). `python -m pdf_service.entrypoints.rpc`"""

from __future__ import annotations

from crm_common.logging import configure_logging
from crm_common.runtime import install_stop_signals, start_heartbeat
from pdf_service.adapters.outbound.rendering import WeasyRenderer
from pdf_service.adapters.outbound.rpc_server import PreviewRpcServer
from pdf_service.application.use_cases import render_preview
from pdf_service.config import get_settings


def main() -> None:
    settings = get_settings()
    configure_logging("pdf-rpc", settings.log_level)
    stop = install_stop_signals()
    start_heartbeat(settings.heartbeat_file, stop)
    renderer = WeasyRenderer()
    PreviewRpcServer(settings.amqp_url, lambda quote: render_preview(renderer, quote)).run(stop)


if __name__ == "__main__":
    main()
