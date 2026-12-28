"""Regression tests for the asyncio disconnect callback."""

import logging
from unittest import TestCase
from unittest.mock import Mock

from rflink.protocol import ProtocolBase


class TestConnectionLost(TestCase):
    """Check the log record and the callback passed to the application."""

    def test_disconnect_outside_exception_handler(self):
        """Keep the original exception and traceback after leaving the handler."""
        callback = Mock()
        protocol = ProtocolBase(loop=Mock(), disconnect_callback=callback)
        error = TimeoutError("operation timed out")
        try:
            raise error
        except TimeoutError:
            pass

        # asyncio can call connection_lost after the exception handler exits.
        with self.assertLogs("rflink.protocol", level="ERROR") as logs:
            protocol.connection_lost(error)

        callback.assert_called_once_with(error)
        self.assertIsNotNone(error.__traceback__)
        self.assertEqual(len(logs.records), 1)
        self.assertEqual(
            logs.records[0].exc_info, (TimeoutError, error, error.__traceback__)
        )

    def test_disconnect_without_exception(self):
        """Keep normal shutdown at INFO and pass None to the callback."""
        callback = Mock()
        protocol = ProtocolBase(loop=Mock(), disconnect_callback=callback)

        with self.assertLogs("rflink.protocol", level="INFO") as logs:
            protocol.connection_lost(None)

        callback.assert_called_once_with(None)
        self.assertEqual(len(logs.records), 1)
        self.assertEqual(logs.records[0].levelno, logging.INFO)
        self.assertIsNone(logs.records[0].exc_info)
