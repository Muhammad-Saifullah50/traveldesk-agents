from __future__ import annotations

import json
import logging
import time
import uuid
from collections import defaultdict
from contextvars import ContextVar
from typing import Any, ClassVar

from fastapi import FastAPI, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get("-")
        return True


class JsonFormatter(logging.Formatter):
    _RESERVED: ClassVar[set[str]] = {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "message",
        "request_id",
    }

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        for key, value in record.__dict__.items():
            if key not in self._RESERVED and not key.startswith("_"):
                payload[key] = _safe_value(value)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def _safe_value(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(k): _safe_value(v) for k, v in list(value.items())[:20]}
    if isinstance(value, (list, tuple)):
        return [_safe_value(v) for v in value[:20]]
    return str(value)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RequestIdFilter())
    root.addHandler(handler)
    root.setLevel(level)
    for noisy in ("httpx", "httpcore", "openai", "LiteLLM"):
        logging.getLogger(noisy).setLevel(
            max(logging.WARNING, getattr(logging, level, logging.INFO))
        )


class Metrics:
    def __init__(self) -> None:
        self.requests_total: dict[tuple[str, str, str], int] = defaultdict(int)
        self.request_latency_ms_sum: dict[tuple[str, str], float] = defaultdict(float)
        self.request_latency_ms_count: dict[tuple[str, str], int] = defaultdict(int)
        self.plan_jobs_total: dict[str, int] = defaultdict(int)
        self.plan_failures_total: dict[str, int] = defaultdict(int)
        self.provider_calls_total: dict[tuple[str, str], int] = defaultdict(int)
        self.llm_calls_total: dict[tuple[str, str], int] = defaultdict(int)
        self.llm_cost_usd_total: float = 0.0
        self.llm_tokens_total: int = 0

    def observe_request(
        self, method: str, path: str, status: int, duration_ms: float
    ) -> None:
        key = (method, path, str(status))
        self.requests_total[key] += 1
        lkey = (method, path)
        self.request_latency_ms_sum[lkey] += duration_ms
        self.request_latency_ms_count[lkey] += 1

    def render_prometheus(self) -> str:
        lines: list[str] = []
        lines.append("# HELP traveldesk_http_requests_total Total HTTP requests.")
        lines.append("# TYPE traveldesk_http_requests_total counter")
        for (method, path, status), value in sorted(self.requests_total.items()):
            lines.append(
                f'traveldesk_http_requests_total{{method="{method}",path="{path}",status="{status}"}} {value}'
            )
        lines.append(
            "# HELP traveldesk_http_request_latency_ms_sum Total HTTP request latency in ms."
        )
        lines.append("# TYPE traveldesk_http_request_latency_ms_sum counter")
        for (method, path), value in sorted(self.request_latency_ms_sum.items()):
            lines.append(
                f'traveldesk_http_request_latency_ms_sum{{method="{method}",path="{path}"}} {value:.3f}'
            )
        lines.append(
            "# HELP traveldesk_http_request_latency_ms_count HTTP request latency count."
        )
        lines.append("# TYPE traveldesk_http_request_latency_ms_count counter")
        for (method, path), value in sorted(self.request_latency_ms_count.items()):
            lines.append(
                f'traveldesk_http_request_latency_ms_count{{method="{method}",path="{path}"}} {value}'
            )
        lines.append("# HELP traveldesk_plan_jobs_total Planning jobs by outcome.")
        lines.append("# TYPE traveldesk_plan_jobs_total counter")
        for status, value in sorted(self.plan_jobs_total.items()):
            lines.append(f'traveldesk_plan_jobs_total{{status="{status}"}} {value}')
        lines.append(
            "# HELP traveldesk_plan_failures_total Planning failures by category."
        )
        lines.append("# TYPE traveldesk_plan_failures_total counter")
        for kind, value in sorted(self.plan_failures_total.items()):
            lines.append(f'traveldesk_plan_failures_total{{kind="{kind}"}} {value}')
        lines.append(
            "# HELP traveldesk_llm_cost_usd_total Total provider-reported LLM cost USD."
        )
        lines.append("# TYPE traveldesk_llm_cost_usd_total counter")
        lines.append(f"traveldesk_llm_cost_usd_total {self.llm_cost_usd_total:.6f}")
        lines.append("# HELP traveldesk_llm_tokens_total Total LLM tokens.")
        lines.append("# TYPE traveldesk_llm_tokens_total counter")
        lines.append(f"traveldesk_llm_tokens_total {self.llm_tokens_total}")
        return "\n".join(lines) + "\n"


metrics = Metrics()


class RequestContextMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: FastAPI, *, max_body_bytes: int = 32768) -> None:
        super().__init__(app)
        self.max_body_bytes = max_body_bytes

    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        request_id_ctx.set(request_id)
        start = time.perf_counter()

        content_length = request.headers.get("content-length")
        if (
            content_length
            and content_length.isdigit()
            and int(content_length) > self.max_body_bytes
        ):
            return Response(
                content=json.dumps({"detail": "Request body too large."}),
                status_code=413,
                media_type="application/json",
                headers={"X-Request-ID": request_id},
            )

        try:
            response = await call_next(request)
        except Exception:
            logging.getLogger(__name__).exception(
                "unhandled_request_error", extra={"path": request.url.path}
            )
            response = Response(
                content=json.dumps({"detail": "Internal server error."}),
                status_code=500,
                media_type="application/json",
            )
        duration_ms = (time.perf_counter() - start) * 1000
        path = request.url.path
        # Avoid high-cardinality labels for dynamic IDs.
        route = request.scope.get("route")
        template = getattr(route, "path", path)
        metrics.observe_request(
            request.method, template, response.status_code, duration_ms
        )
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        logging.getLogger("app.http").info(
            "request",
            extra={
                "method": request.method,
                "path": template,
                "status": response.status_code,
                "duration_ms": round(duration_ms, 2),
                "client": request.client.host if request.client else None,
            },
        )
        return response


def configure_tracing(
    app: FastAPI, *, enabled: bool, endpoint: str | None, service_name: str
) -> None:
    if not enabled:
        return
    try:
        from opentelemetry import trace  # type: ignore
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
            OTLPSpanExporter,  # type: ignore
        )
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor  # type: ignore
        from opentelemetry.sdk.resources import Resource  # type: ignore
        from opentelemetry.sdk.trace import TracerProvider  # type: ignore
        from opentelemetry.sdk.trace.export import BatchSpanProcessor  # type: ignore
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).warning("otel_not_installed")
        return

    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)
    if endpoint:
        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint))
        )
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app, tracer_provider=provider)
