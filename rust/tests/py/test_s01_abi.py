# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Acceptance test for step S01 (docs/PLAN.md), written by the kit: FAILS until S01 is done.

Checks the raw C ABI with plain ctypes (no wrapper): version, last error, the panic guard. Then checks that the
wrapper ``kikokernel`` loads the library and refuses a wrong ABI version.
"""

import ctypes
import unittest

import kktest

KK_OK, KK_EINVAL, KK_ESMALL, KK_EPANIC = 0, -1, -8, -99


def last_error(lib: ctypes.CDLL) -> str:
    buf = ctypes.create_string_buffer(512)
    needed = ctypes.c_size_t(0)
    rc = lib.kk_last_error(buf, ctypes.c_size_t(len(buf)), ctypes.byref(needed))
    assert rc == KK_OK, rc
    return buf.raw[: needed.value].decode()


class RawAbi(unittest.TestCase):
    def setUp(self) -> None:
        self.lib = kktest.raw()
        self.lib.kk_abi_version.restype = ctypes.c_uint32
        self.lib.kk_version.restype = ctypes.c_char_p
        self.lib.kk_selftest.argtypes = [ctypes.c_int32]

    def test_versions(self) -> None:
        self.assertEqual(self.lib.kk_abi_version(), 1)
        self.assertRegex(self.lib.kk_version().decode(), r"^\d+\.\d+\.\d+")

    def test_selftest_ok_and_einval(self) -> None:
        self.assertEqual(self.lib.kk_selftest(0), KK_OK)
        self.assertEqual(self.lib.kk_selftest(1), KK_EINVAL)
        self.assertEqual(last_error(self.lib), "selftest: invalid")
        self.assertEqual(self.lib.kk_selftest(42), KK_EINVAL)

    def test_panic_is_caught(self) -> None:
        self.assertEqual(self.lib.kk_selftest(2), KK_EPANIC)  # the process is still alive: no panic crossed
        self.assertIn("panic", last_error(self.lib).lower())
        self.assertEqual(self.lib.kk_selftest(0), KK_OK)

    def test_last_error_small_buffer(self) -> None:
        self.lib.kk_selftest(1)
        buf = ctypes.create_string_buffer(4)
        needed = ctypes.c_size_t(0)
        rc = self.lib.kk_last_error(buf, ctypes.c_size_t(4), ctypes.byref(needed))
        self.assertEqual(rc, KK_ESMALL)
        self.assertEqual(needed.value, len("selftest: invalid"))
        self.assertEqual(buf.raw, b"self")


class Wrapper(unittest.TestCase):
    def test_load_and_version(self) -> None:
        import kikokernel
        k = kikokernel.load(str(kktest.lib_path()))
        self.assertEqual(k.abi_version, 1)
        self.assertRegex(k.version, r"^\d+\.\d+\.\d+")

    def test_error_carries_message(self) -> None:
        import kikokernel
        k = kikokernel.load(str(kktest.lib_path()))
        with self.assertRaises(kikokernel.KernelError) as cm:
            k.selftest(1)
        self.assertEqual(cm.exception.code, KK_EINVAL)
        self.assertIn("selftest: invalid", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
