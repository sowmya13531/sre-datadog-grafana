"""OpenTelemetry setup: traces, metrics and logs -> Grafana Cloud's OTLP gateway (HTTPS, Basic auth with the instance id + token).
Security: the exporters only ever get the validated endpoint; redirects are NEVER followed (a redirect would carry your token elsewhere)."""
import requests
from opentelemetry import trace
from opentelemetry._logs import LogRecord, SeverityNumber
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
RESOURCE = {"service.name": "fake-shop", "service.namespace": "lab", "deployment.environment": "lab"}
SEVERITY = {"info": (SeverityNumber.INFO, "INFO"), "warn": (SeverityNumber.WARN, "WARN"), "error": (SeverityNumber.ERROR, "ERROR")}

class NoRedirectSession(requests.Session):      # belt and braces: the pinned exporter already refuses redirects, this keeps it true on other versions
    def get_redirect_target(self, resp): return None

class Telemetry:
    """cfg=None builds the same providers with NO exporters (dry run: nothing is sent)."""
    def __init__(self, cfg=None, metric_interval_ms=10000):
        res = Resource.create(RESOURCE); self.tp, self.lp = TracerProvider(resource=res), LoggerProvider(resource=res); readers = []
        if cfg is not None:
            kw = lambda: {"headers": {"Authorization": cfg.auth_header}, "timeout": 10, "session": NoRedirectSession()}
            self.tp.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=cfg.endpoint + "/v1/traces", **kw())))
            self.lp.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter(endpoint=cfg.endpoint + "/v1/logs", **kw())))
            readers = [PeriodicExportingMetricReader(OTLPMetricExporter(endpoint=cfg.endpoint + "/v1/metrics", **kw()), export_interval_millis=metric_interval_ms)]
        self.mp = MeterProvider(resource=res, metric_readers=readers); self.tracer, self.logger = self.tp.get_tracer("fake-shop"), self.lp.get_logger("fake-shop")
        meter = self.mp.get_meter("fake-shop")
        self.requests = meter.create_counter("shop.requests", unit="{request}", description="Fake shop requests")
        self.duration = meter.create_histogram("shop.request.duration", unit="ms", description="Fake shop request duration")

    def log(self, level, body, attributes, timestamp_ns, span=None):
        number, text = SEVERITY[level]
        self.logger.emit(LogRecord(timestamp=timestamp_ns, severity_text=text, severity_number=number, body=body, attributes=attributes,
                                   context=trace.set_span_in_context(span) if span is not None else None))

    def flush(self):
        for p in (self.tp, self.lp, self.mp): p.force_flush()

    def shutdown(self):
        for p in (self.tp, self.lp, self.mp): p.shutdown()
