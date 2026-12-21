import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from fcr import settings as S
from fcr.settings_binary import *
from fcr.threef import *

c = S.preset_correction('film_look')
sl = S.new_settings_list(S.new_setting('Film Look', c))
xml = S.settings_to_xml(sl)
sl2 = S.settings_from_xml(xml)
print('xml roundtrip ok', sl2['ImageSettings'][0]['Name'], sl2['ImageSettings'][0]['ImageCorrection']['USMAmount'])
raw_bin = settings_to_binary(sl2, '>')
print('binary len', len(raw_bin), 'padded', binary_tag_size(len(raw_bin)))
sl3 = settings_from_binary(raw_bin, '>')
c3 = sl3['ImageSettings'][0]['ImageCorrection']
print('bin roundtrip', sl3['ImageSettings'][0]['Name'], c3['Gamma'], c3['Highlight'], c3['ColorCorr'][:3], c3['RGBProfile']['Name'])
body = correction_to_binary_body(c)
print('corr body', len(body), 'desc body', len(description_to_binary_body(S.default_description())))
raw_le = settings_to_binary(sl2, '<')
sl4 = settings_from_binary(raw_le, '<')
print('LE ok', sl4['ImageSettings'][0]['ImageCorrection']['Gamma'])
src = SourceInfo.scanner_848(950, 2, 2.5, 'FXSIM000848', 'FlexColor Reborn 1.0')
sb = src.encode('>')
sd = SourceInfo.decode(sb, '>')
print('src', len(sb), sd.scanner, sd.scan_ppi, sd.frame, sd.created)
h, w = 120, 160
y, x = np.mgrid[0:h, 0:w]
raw = np.zeros((h, w, 3), np.uint16)
raw[..., 0] = (x * 100 + 1500) % 16384
raw[..., 1] = (y * 120 + 1500) % 16384
raw[..., 2] = ((x + y) * 60 + 1500) % 16384
sl = S.new_settings_list(S.new_setting('Default', S.preset_correction('positive')),
                         {'DPI': 950, 'FrameName': '6x4.5', 'Take': 4})
out = Path(__file__).resolve().parents[1] / 'out' / '_selftest.fff'
t = time.time()
info = write_3f(out, raw, sl, src)
print('write', round(time.time() - t, 2), 's', info['offsets'], 'ifd0_entries', info['ifd0_entries'], 'thumb', info['thumbnail'])
t = time.time()
doc = ScanFile.open(info['path'])
print('open', round(time.time() - t, 2), 's', doc.width, doc.height, doc.dpi, doc.settings_source, doc.preview1_size, doc.preview2_size, doc.thumbnail['w'] if doc.thumbnail else None, doc.notices)
raw2 = doc.load_raw()
print('raw maxdiff', np.abs(raw2.astype(int) - raw.astype(int)).max(), raw2.dtype)
p1 = doc.load_preview1()
p2 = doc.load_preview2()
print('p1', p1.shape, p1.dtype, p1.mean(), 'p2', p2.shape, p2.dtype, p2.mean())
print('tag_count', doc.info()['tag_count'], [t['tag_hex'] for t in doc.tags_info()])
raw_bin_direct = settings_from_binary(doc.tiff.ifds[0].get(0xB4C5).raw, doc.order)
print('binary in file roundtrip', raw_bin_direct['ImageSettings'][0]['Name'])
doc.close()
out.unlink(missing_ok=True)