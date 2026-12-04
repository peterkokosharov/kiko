# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
"""Acceptance test for step S02 (events/log queue)."""

import logging
import unittest

import kktest

# Canary key must never appear in kernel events.
CANARY = kktest.KEY


class Events(unittest.TestCase):
    def setUp(self) -> None:
        from kikokernel import load

        self.k = load(str(kktest.lib_path()))

    def drain(self) -> None:
        while self.k.next_event(timeout_ms=0) is not None:
            pass

    def test_selftest_emits_warn_event(self) -> None:
        self.drain()
        with self.assertRaises(Exception) as ctx:
            self.k.selftest(1)
        # selftest(1) is KK_EINVAL
        self.assertEqual(ctx.exception.code, -1)
        ev = self.k.next_event(timeout_ms=200)
        self.assertIsNotNone(ev)
        assert ev is not None
        self.assertEqual(ev.level, 2)  # WARN
        self.assertEqual(ev.msg, "selftest: invalid")
        self.assertNotIn(CANARY, ev.msg)
        self.assertNotIn(CANARY, ev.target)

    def test_level_filter(self) -> None:
        self.drain()
        self.k.set_log_level("warn")
        # emit debug via selftest path is not exposed; use selftest(1) which emits WARN
        with self.assertRaises(Exception):
            self.k.selftest(1)
        ev = self.k.next_event(timeout_ms=200)
        self.assertIsNotNone(ev)
        assert ev is not None
        self.assertEqual(ev.level, 2)
        # now set error only, warn should be filtered
        self.drain()
        self.k.set_log_level("error")
        with self.assertRaises(Exception):
            self.k.selftest(1)
        ev2 = self.k.next_event(timeout_ms=50)
        self.assertIsNone(ev2)
        self.k.set_log_level("info")

    def test_pump_forwards_to_logging(self) -> None:
        self.drain()
        records: list[logging.LogRecord] = []

        class H(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                records.append(record)

        logger = logging.getLogger("kiko_kernel_test")
        logger.setLevel(logging.DEBUG)
        h = H()
        logger.addHandler(h)
        try:
            self.k.start_log_pump(logger)
            self.k.set_log_level("info")
            with self.assertRaises(Exception):
                self.k.selftest(1)  # emits WARN
            # wait for pump
            for _ in range(50):
                if records:
                    break
                import time

                time.sleep(0.02)
            self.assertTrue(records, "pump did not forward event")
            msg = records[0].getMessage()
            self.assertIn("selftest: invalid", msg)
            self.assertNotIn(CANARY, msg)
        finally:
            self.k.stop_log_pump()
            logger.removeHandler(h)
            self.k.set_log_level("info")


if __name__ == "__main__":
    unittest.main()
