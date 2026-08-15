"""Gate a .docx before it is delivered.

A control character in the text makes word/document.xml malformed, and the file
then refuses to open in Word and LibreOffice alike. The ZIP is still valid and
the byte count still looks right, so nothing else catches it -- this does.
"""
import sys
import xml.etree.ElementTree as ET
import zipfile

ok = True
for f in sys.argv[1:]:
    z = zipfile.ZipFile(f)
    print(f'\n{f}')
    if z.testzip():
        print('  FAIL corrupt archive'); ok = False; continue
    for part in ('word/document.xml', 'word/numbering.xml', 'word/styles.xml',
                 '[Content_Types].xml'):
        try:
            ET.fromstring(z.read(part))
            print(f'  OK   {part}')
        except Exception as exc:
            print(f'  FAIL {part}: {exc}'); ok = False
    raw = z.read('word/document.xml').decode('utf-8', errors='replace')
    ctrl = {hex(ord(c)) for c in raw if ord(c) < 0x20 and c not in '\t\n\r'}
    print(f'  {"OK  " if not ctrl else "FAIL"} control characters: {sorted(ctrl) or "none"}')
    if ctrl:
        ok = False
    W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    root = ET.fromstring(z.read('word/document.xml'))
    bad = sum(1 for tc in root.iter(W + 'tc')
              if (tc.find(W + 'tcPr/' + W + 'tcW') is None
                  or tc.find(W + 'tcPr/' + W + 'tcW').get(W + 'type') != 'dxa'))
    print(f'  {"OK  " if not bad else "FAIL"} table cells without an explicit width: {bad}')
    if bad:
        ok = False
sys.exit(0 if ok else 1)
