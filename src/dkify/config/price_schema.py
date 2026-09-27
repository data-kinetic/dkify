"""Typed price table with the legacy runtime's collecting posture. [NOLOG]"""

from datetime import date

from dkify.config.types import FieldError, Mapping


class PriceTable(Mapping):
    """Validate dynamic alias rows without filling absent prices or rewriting dates.

    Unknown row metadata remains user-owned; the cost reader has always ignored it.
    A collecting read drops an unusable row, just as dkd.telemetry.report does.
    """

    def __init__(self):
        super().__init__({}, additional=True)

    def _row(self, name, value, where):
        at = where.with_key(name)
        if not isinstance(value, dict):
            raise FieldError(at, "expected a price mapping")
        if name == "_meta":
            stamp = value.get("last_synced")
            if stamp is not None and not isinstance(stamp, date):
                try:
                    date.fromisoformat(stamp)
                except (TypeError, ValueError):
                    raise FieldError(
                        at, "last_synced must be an ISO date or null"
                    ) from None
            return
        for key in ("prompt_per_mtok", "completion_per_mtok"):
            try:
                float(value[key])
            except (KeyError, ValueError, TypeError):
                raise FieldError(
                    at.with_key(f"{name}.{key}"), "requires a numeric price"
                ) from None
        if "thinking_per_mtok" in value:
            try:
                float(value["thinking_per_mtok"])
            except (ValueError, TypeError):
                raise FieldError(at, "thinking_per_mtok must be numeric") from None
        if "last_verified" not in value:
            raise FieldError(at, "last_verified is required")
        stamp = value["last_verified"]
        if isinstance(stamp, str):
            try:
                date.fromisoformat(stamp)
            except ValueError:
                raise FieldError(at, "last_verified must be an ISO date") from None

    def coerce(self, value, where, ctx):
        result = super().coerce(value, where, ctx)
        for name, row in result.items():
            self._row(name, row, where)
        return result

    def validate(self, value, where, ctx):
        if not isinstance(value, dict):
            return super().validate(value, where, ctx)
        result, problems = {}, []
        for name, row in value.items():
            try:
                self._row(name, row, where)
                result[name] = row
            except FieldError as exc:
                problems.append(exc)
        return result, problems
