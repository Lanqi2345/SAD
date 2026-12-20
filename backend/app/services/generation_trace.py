"""Opt-in, best-effort task traces. Never log HTTP headers or credentials."""
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import wraps
import inspect
import json
import os
from pathlib import Path
import re
import threading
import time
import uuid

_current = ContextVar("generation_trace", default=None)
ROOT = Path(__file__).resolve().parents[3] / "logs" / "generation"
_secret_key = re.compile(r"password|authorization|cookie|token(?!s|_(?:limit|budget|count|usage))|secret|api.?key|security_code", re.I)


class Trace:
    def __init__(self, job_id, root=None):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", str(job_id))
        self.path = (root or ROOT) / f"{stamp}_{safe_id}"
        self.path.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.sequence = 0
        self.private = set()
        self.private_exact = set()
        self.private_points = set()

    def clean(self, value):
        if hasattr(value, "model_dump"):
            value = value.model_dump(mode="json")
        if isinstance(value, dict):
            point = value.get("hotel_coordinates")
            if value.get("place_id") == "accommodation":
                point = (value.get("hit") or {}).get("coordinates")
            if isinstance(point, (list, tuple)) and len(point) == 2 and all(isinstance(x, (int,float)) for x in point):
                self.private_points.add(tuple(point))
                self.private.add(",".join(map(str, point)))
            # Trip titles and lodging are private; POI names remain useful evidence.
            personal_trip = "style" in value and ("first" in value or "dates" in value)
            for key in ("accommodation", "hotel_name", "email", "nickname") + (("name",) if personal_trip else ()):
                item = value.get(key)
                if isinstance(item, str) and item:
                    self.private_exact.add(item)
                    if len(item) >= 4:
                        self.private.add(item)
            return {str(k): "[REDACTED]" if _secret_key.search(str(k)) or k in {"email", "nickname", "user_id", "owner", "accommodation", "hotel_name", "hotel_coordinates"} or (personal_trip and k == "name")
                    else self.clean(v) for k, v in value.items()}
        if isinstance(value, (list, tuple, set)):
            if len(value) == 2 and all(isinstance(x, (int,float)) for x in value) and tuple(value) in self.private_points:
                return "[PRIVATE_LOCATION]"
            return [self.clean(v) for v in value]
        if isinstance(value, str):
            if value in self.private_exact:
                return "[REDACTED]"
            # AI user content is serialized JSON: redact its fields without truncating it.
            if value.lstrip().startswith(("{", "[")):
                try:
                    parsed = json.loads(value)
                    cleaned = self.clean(parsed)
                    return value if cleaned == parsed else json.dumps(cleaned, ensure_ascii=False)
                except (ValueError, TypeError):
                    pass
            for secret in self.private | {v for k, v in os.environ.items() if _secret_key.search(k) and len(v) >= 6}:
                value = value.replace(secret, "[REDACTED]")
            value = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[EMAIL]", value)
            value = re.sub(r"(?<![A-Za-z0-9_-])1[3-9]\d{9}(?![A-Za-z0-9_-])", "[PHONE]", value)
            value = re.sub(r"(?<![A-Za-z0-9_-])\d{17}[\dXx](?![A-Za-z0-9_-])", "[ID]", value)
            value = re.sub(r"(?i)(Bearer\s+)[^\s\"']+", r"\1[REDACTED]", value)
            value = re.sub(r"(?i)((?:api[_-]?key|password|token|secret|key)=)[^&\s\"']+", r"\1[REDACTED]", value)
            return value
        return value

    def emit(self, event, data):
        with self.lock:
            self.sequence += 1
            record = dict(sequence=self.sequence, time=datetime.now(timezone.utc).isoformat(),
                          event=event, data=self.clean(data))
            with (self.path / "events.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def emit(event, **data):
    try:
        if trace := _current.get():
            trace.emit(event, data)
    except Exception:
        pass  # Debugging must never break the trip transaction or provider call.


def input_receipt(trip_id, received, parsed):
    """Actual validated save request, recorded separately from generation tasks."""
    if os.getenv("TRIPWISE_DEBUG_TRACE", "").lower() not in {"1", "true", "yes", "on"}:
        return
    try:
        Trace(trip_id, ROOT.parent / "inputs").emit("requirements.saved", dict(trip_id=trip_id, received=received, parsed=parsed))
    except Exception:
        pass


def traced(event, *fields):
    """Record real function inputs/outputs, preserving async context and thread propagation."""
    def decorate(fn):
        signature = inspect.signature(fn)
        def begin(args, kwargs):
            call_id = uuid.uuid4().hex
            if _current.get() is not None:
                bound = signature.bind(*args, **kwargs)
                emit(event + ".input", call_id=call_id,
                     arguments={k: v for k, v in bound.arguments.items() if k in fields})
            return call_id, time.perf_counter()
        def finish(call_id, result, start, args, kwargs):
            emit(event + ".output", call_id=call_id, result=result, elapsed_ms=round((time.perf_counter()-start)*1000, 2))
            if _current.get() is None:
                return
            try:
                bound = signature.bind(*args, **kwargs).arguments
                before = bound.get("days", bound.get("base"))
                if before is None and "day" in bound:
                    before = [bound["day"]]
                after = result[0] if isinstance(result, tuple) else result
                if hasattr(after, "activities"):
                    after = [after]
                if not isinstance(before, (list, tuple)) or not isinstance(after, (list, tuple)):
                    return
                old = {(str(d.date), a.id): a.model_dump() for d in before for a in d.activities}
                new = {(str(d.date), a.id): a.model_dump() for d in after for a in d.activities}
                if old != new:
                    emit("schedule.diff", call_id=call_id, operation=event,
                         removed=[dict(date=d, activity=old[d, k]) for d, k in old.keys()-new.keys()],
                         added=[dict(date=d, activity=new[d, k]) for d, k in new.keys()-old.keys()],
                         changed=[dict(date=d, before=old[d, k], after=new[d, k]) for d, k in old.keys() & new.keys() if old[d, k] != new[d, k]])
            except Exception:
                pass
        if inspect.iscoroutinefunction(fn):
            @wraps(fn)
            async def async_call(*args, **kwargs):
                call_id, start = begin(args, kwargs)
                try:
                    result = await fn(*args, **kwargs)
                    finish(call_id, result, start, args, kwargs)
                    return result
                except BaseException as error:
                    emit(event + ".error", call_id=call_id, exception=type(error).__name__, message=str(error), elapsed_ms=round((time.perf_counter()-start)*1000, 2))
                    raise
            return async_call
        @wraps(fn)
        def sync_call(*args, **kwargs):
            call_id, start = begin(args, kwargs)
            try:
                result = fn(*args, **kwargs)
                finish(call_id, result, start, args, kwargs)
                return result
            except BaseException as error:
                emit(event + ".error", call_id=call_id, exception=type(error).__name__, message=str(error))
                raise
        return sync_call
    return decorate


def generation_task(fn):
    @wraps(fn)
    async def run(app, owner, trip_id, job_id, data, guide_only):
        token = None
        started = time.perf_counter()
        try:
            if os.getenv("TRIPWISE_DEBUG_TRACE", "").lower() in {"1", "true", "yes", "on"}:
                token = _current.set(Trace(job_id))
        except Exception:
            pass
        try:
            emit("task.start", job_id=job_id, request=data, guide_only=guide_only)
            return await fn(app, owner, trip_id, job_id, data, guide_only)
        finally:
            emit("task.end", job_id=job_id, elapsed_ms=round((time.perf_counter()-started)*1000,2))
            if token is not None:
                _current.reset(token)
    return run


from contextlib import contextmanager
@contextmanager
def trace_operation(purpose):
    token=None;started=time.perf_counter()
    try:
        if os.getenv("TRIPWISE_DEBUG_TRACE", "").lower() in {"1","true","yes","on"}:
            token=_current.set(Trace(purpose+"-"+uuid.uuid4().hex))
    except Exception:pass
    try:
        emit("operation.start",purpose=purpose)
        yield
    finally:
        emit("operation.end",purpose=purpose,elapsed_ms=round((time.perf_counter()-started)*1000,2))
        if token is not None:_current.reset(token)
