#!/usr/bin/env python3
"""Replace the ramdisk of an OPPO/MTK vendor_boot v3/v4 image.

usage: repack_vendor.py <stock vendor_boot> <new uncompressed cpio> <out.img>

Keeps the header, dtb, ramdisk table and bootconfig; the vendor ramdisk is
written LZ4-compressed, as the stock one is.
"""
import struct
import subprocess
import sys
import tempfile
import os

PAGE = 4096


def align(n, p=PAGE):
    return (n + p - 1) // p * p


def main():
    stock, cpio, out = sys.argv[1], sys.argv[2], sys.argv[3]
    b = open(stock, 'rb').read()
    assert b[:8] == b'VNDRBOOT', 'not a vendor_boot image'
    ver = struct.unpack_from('<I', b, 8)[0]
    page = struct.unpack_from('<I', b, 12)[0]
    vsize = struct.unpack_from('<I', b, 24)[0]
    hsize = struct.unpack_from('<I', b, 2096)[0]
    dtb_size = struct.unpack_from('<I', b, 2100)[0]
    tbl_size, tbl_num, tbl_ent, cfg_size = struct.unpack_from('<4I', b, 2112)
    hdr = bytearray(b[:hsize])

    # the stock parts
    ram_at = align(hsize, page)
    ramdisk = b[ram_at:ram_at + vsize]
    dtb_at = ram_at + align(vsize, page)
    dtb = b[dtb_at:dtb_at + dtb_size]
    tbl_at = dtb_at + align(dtb_size, page)
    table = bytearray(b[tbl_at:tbl_at + tbl_size])
    cfg_at = tbl_at + tbl_size
    cfg = b[cfg_at:cfg_at + cfg_size] if cfg_size else b''

    # compress the new ramdisk the way the stock one is
    with tempfile.NamedTemporaryFile(delete=False, suffix='.cpio') as f:
        tmp = f.name
    subprocess.run(['lz4', '-l', '-12', '-f', cpio, tmp], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    new_ram = open(tmp, 'rb').read()
    os.unlink(tmp)

    # one fragment: it starts at 0 and is as long as the whole ramdisk
    if tbl_num == 1:
        struct.pack_into('<2I', table, 0, len(new_ram), 0)
    struct.pack_into('<I', hdr, 24, len(new_ram))

    body = bytearray()
    body += hdr
    body += b'\0' * (align(len(body), page) - len(body))
    body += new_ram
    body += b'\0' * (align(len(body), page) - len(body))
    body += dtb
    body += b'\0' * (align(len(body), page) - len(body))
    body += table
    body += cfg
    open(out, 'wb').write(body)
    print(f'{out}: {len(body)} bytes, ramdisk {len(new_ram)} (lz4), dtb {len(dtb)}, table {tbl_num}')


if __name__ == '__main__':
    main()
