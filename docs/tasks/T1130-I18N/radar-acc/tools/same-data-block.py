# Orchestrator: are the embedded data blocks of two pages byte for byte the same?  (the publish workflow's baseline is an
# older shell with the release data block, so an older page can stand in for that baseline only if its data block is the same)
# usage: E:/Python/python.exe same-data-block.py <older page> <release page>
import sys

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
START, END = b'/*__THORADAR_DATA_START__*/', b'/*__THORADAR_DATA_END__*/'


def block(path):
    raw = open(path, 'rb').read()
    a = raw.index(START) + len(START)
    b = raw.index(END, a)
    return raw[a:b]


a, b = block(sys.argv[1]), block(sys.argv[2])
# a checked-out working copy may carry CRLF where the committed file carries LF; compare with line endings normalised
na, nb = a.replace(b'\r\n', b'\n'), b.replace(b'\r\n', b'\n')
print(f'data blocks: {len(a)} bytes (CR {a.count(bytes([13]))}) and {len(b)} bytes (CR {b.count(bytes([13]))}) | '
      f'same with line endings normalised: {na == nb} | byte for byte the same: {a == b}')
sys.exit(0 if na == nb and len(na) > 1000 else 1)
