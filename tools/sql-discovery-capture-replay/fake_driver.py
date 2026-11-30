"""Small in-memory driver used by the CLI and original tests."""

from datetime import datetime

import capture_core as runtime
import compare_fixture as helper
import discovery_fixture as discovery

CANDIDATE = datetime(2025, 2, 28, 11, 22, 33, 123000)


def row(*, entered=datetime(2025, 2, 28, 10, 20, 30, 123000), notes='Synthetic comment\nwith a comma, and "quotes"'):
    return ("001-synthetic-material", "Synthetic service", datetime(2025, 2, 28, 12, 30, 40, 456000),
            entered, "Demo step", notes, "Synthetic product", "synthetic-user")


def metadata():
    return [(i + 1, name, "datetime" if i in helper.DATE_INDICES else "nvarchar(255)",
             8 if i in helper.DATE_INDICES else 510, 23 if i in helper.DATE_INDICES else 0,
             3 if i in helper.DATE_INDICES else 0, True, None if i in helper.DATE_INDICES else "Synthetic_CI_AS", None, None)
            for i, name in enumerate(helper.COLUMNS)]


class Cursor:
    def __init__(self, rows=(), columns=None, identity=None):
        self.rows, self.identity, self.calls = list(rows), identity, []
        self.description = [(name,) for name in columns] if columns else None

    def execute(self, *args):
        self.calls.append(args)
        return self

    def fetchone(self):
        return self.identity

    def fetchmany(self, count):
        batch, self.rows = self.rows[:count], self.rows[count:]
        return batch


class Connection:
    def __init__(self, rows, *, identity=None, meta=None, columns=None):
        self.timeout, self.closed, self.index = None, False, 0
        self.cursors = [Cursor(identity=identity or (runtime.EXPECTED_SERVER_INSTANCE, runtime.EXPECTED_DATABASE, 'SQL', '192.0.2.10', 3433)),
                        Cursor(rows=metadata() if meta is None else meta),
                        Cursor(rows=rows, columns=helper.COLUMNS if columns is None else columns)]

    def cursor(self):
        result = self.cursors[self.index]
        self.index += 1
        return result

    def close(self):
        self.closed = True


def candidate_metadata():
    return [(1, discovery.COLUMNS[0], 'datetime', 8, 23, 3, True, None, None, None)]


def candidate_connection(rows, **kwargs):
    return Connection(rows, columns=discovery.COLUMNS, meta=candidate_metadata(), **kwargs)
