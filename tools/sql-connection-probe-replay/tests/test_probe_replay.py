"""Four original metadata and connection-cleanup tests."""

import json
import types
import unittest
from unittest.mock import Mock

from sql_connection_probe_replay import METADATA_SQL, probe


class DriverError(Exception):
    pass


class ProbeReplayTests(unittest.TestCase):
    def test_probe_only_reads_fixed_metadata_and_closes_connection(self) -> None:
        cursor = Mock()
        cursor.execute.return_value.fetchone.return_value = ("TESTSERVER", "ExampleDB", "SQL", "192.0.2.10", 3433)
        connection = Mock()
        connection.cursor.return_value = cursor
        driver = types.SimpleNamespace(Error=DriverError, connect=Mock(return_value=connection))
        result = probe(driver, "tcp:example.invalid,3433", "ExampleDB", auth="sql", username="local-login", password="local-password")
        self.assertEqual(result["status"], "connected")
        cursor.execute.assert_called_once_with(METADATA_SQL)
        connection.close.assert_called_once()
        self.assertEqual(connection.timeout, 10)
        self.assertEqual(driver.connect.call_args.kwargs, {"timeout": 10, "readonly": True, "autocommit": True})
        self.assertNotIn("local-login", json.dumps(result))
        self.assertNotIn("local-password", json.dumps(result))

    def test_cleanup_driver_error_is_sanitized(self) -> None:
        connection = Mock()
        connection.cursor.return_value.execute.return_value.fetchone.return_value = ("TESTSERVER", "ExampleDB", "SQL", "192.0.2.10", 3433)
        connection.close.side_effect = DriverError("08003", "connection closed for secret-login")
        driver = types.SimpleNamespace(Error=DriverError, connect=Mock(return_value=connection))
        result = probe(driver, "example.invalid", "ExampleDB")
        self.assertEqual(result["status"], "close_failed")
        self.assertNotIn("secret-login", json.dumps(result))

    def test_cleanup_preserves_primary_failure(self) -> None:
        connection = Mock()
        connection.cursor.side_effect = DriverError("28000", "secret-login failed")
        connection.close.side_effect = DriverError("08003", "secret-login closed")
        driver = types.SimpleNamespace(Error=DriverError, connect=Mock(return_value=connection))
        result = probe(driver, "example.invalid", "ExampleDB")
        self.assertEqual(result["status"], "connection_failed")
        self.assertEqual(result["sqlstate"], "28000")
        self.assertEqual(result["cleanup_error"]["sqlstate"], "08003")
        self.assertNotIn("secret-login", json.dumps(result))

    def test_missing_metadata_is_structured(self) -> None:
        connection = Mock()
        connection.cursor.return_value.execute.return_value.fetchone.return_value = None
        driver = types.SimpleNamespace(Error=DriverError, connect=Mock(return_value=connection))
        result = probe(driver, "example.invalid", "ExampleDB")
        self.assertEqual(result["status"], "metadata_missing")
        connection.close.assert_called_once()
