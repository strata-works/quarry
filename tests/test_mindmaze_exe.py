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


from quarry.mindmaze_exe import read_cstr, walk_ptr_array


def _pe_with_strings():
    # .data section (va 0x1000 / raw 0x200): put two strings and a 2-entry
    # pointer array to them, followed by a zero terminator dword.
    image_base = 0x400000
    opt = b'\x00' * 28 + struct.pack('<I', image_base)  # image_base at opt+28 (real PE32 layout)
    coff = struct.pack('<HHIIIHH', 0x14c, 1, 0, 0, 0, len(opt), 0)
    pe_off = 0x40
    raw = 0x200
    sec = struct.pack('<8sIIIIIIHHI', b'.data', 0x400, 0x1000, 0x400, raw, 0, 0, 0, 0, 0)
    buf = bytearray(raw + 0x400)
    buf[0x3c:0x40] = struct.pack('<I', pe_off)
    body = b'PE\x00\x00' + coff + opt + sec
    buf[pe_off:pe_off + len(body)] = body
    # strings at raw+0x100 and raw+0x110
    s0_off, s1_off = raw + 0x100, raw + 0x110
    buf[s0_off:s0_off + 6] = b'Alpha\x00'
    buf[s1_off:s1_off + 5] = b'Beta\x00'
    va0 = image_base + 0x1000 + (s0_off - raw)
    va1 = image_base + 0x1000 + (s1_off - raw)
    # pointer array at raw+0x000: [va0, va1, 0]
    arr_off = raw
    buf[arr_off:arr_off + 12] = struct.pack('<III', va0, va1, 0)
    return bytes(buf), arr_off, va0


class WalkTests(unittest.TestCase):
    def test_read_cstr(self):
        data, _arr, va0 = _pe_with_strings()
        img = parse_pe(data)
        self.assertEqual(read_cstr(img, va0), 'Alpha')

    def test_walk_ptr_array_stops_at_non_string(self):
        data, arr_off, _va0 = _pe_with_strings()
        img = parse_pe(data)
        entries = walk_ptr_array(img, arr_off)
        self.assertEqual([s for _o, s in entries], ['Alpha', 'Beta'])


if __name__ == '__main__':
    unittest.main()
