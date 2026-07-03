import struct
import unittest

from quarry.mindmaze_exe import parse_pe


def _synthetic_pe():
    # Minimal PE: DOS stub with e_lfanew, "PE\0\0", COFF (1 section),
    # a tiny optional header carrying only image_base (at the real PE32
    # ImageBase offset, +28), then one section.
    image_base = 0x400000
    opt = b'\x00' * 28 + struct.pack('<I', image_base)  # our tiny optional header: image_base at +28
    coff = struct.pack('<HHIIIHH', 0x14c, 1, 0, 0, 0, len(opt), 0)  # machine, nsec=1, ..., optsz
    pe_off = 0x40
    sec_va, sec_vsz, sec_raw, sec_rsz = 0x1000, 0x200, 0x200, 0x200
    section = struct.pack('<8sIIIIIIHHI', b'.data', sec_vsz, sec_va, sec_rsz, sec_raw, 0, 0, 0, 0, 0)
    buf = bytearray(sec_raw + sec_rsz)
    buf[0x3c:0x40] = struct.pack('<I', pe_off)
    body = b'PE\x00\x00' + coff + opt + section
    buf[pe_off:pe_off + len(body)] = body
    return bytes(buf)


class ParsePeTests(unittest.TestCase):
    def test_image_base_and_sections(self):
        img = parse_pe(_synthetic_pe())
        self.assertEqual(img.image_base, 0x400000)
        self.assertEqual(len(img.sections), 1)
        self.assertEqual(img.sections[0][0], '.data')

    def test_va_off_roundtrip(self):
        img = parse_pe(_synthetic_pe())
        # section .data: va=0x1000 raw=0x200, so VA imagebase+0x1000 -> off 0x200
        self.assertEqual(img.va_to_off(0x400000 + 0x1000), 0x200)
        self.assertEqual(img.off_to_va(0x200), 0x400000 + 0x1000)
        self.assertIsNone(img.va_to_off(0x400000 + 0x9999))  # outside any section


if __name__ == '__main__':
    unittest.main()
