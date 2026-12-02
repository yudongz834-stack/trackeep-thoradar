from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import re
import subprocess
import sys

out = Path(sys.argv[1]).resolve()


def git(*args):
    return subprocess.check_output(['git', *args])


def section(page, start, end):
    assert page.count(start) == 1 and page.count(end) == 1, (start, end)
    lo = page.index(start)
    hi = page.index(end, lo) + len(end)
    return page[lo:hi]


def blip_rules(page):
    styles = re.findall(rb'<style(?:\s[^>]*)?>(.*?)</style>', page, re.S)
    assert styles
    rules = Counter()
    for style in styles:
        stripped = re.sub(rb'/\*.*?\*/', b'', style, flags=re.S)
        rules.update(re.findall(rb'(?:^|(?<=[{}]))\s*(\.blip[^{}]*\{[^{}]*\})', stripped))
    return rules


head = git('show', 'HEAD:index.html')
ref = git('show', '73dd34e:index.html')
old = git('show', '7b2cf8e:index.html')
parent = git('show', 'HEAD^1:index.html')
data_start = b'/*__THORADAR_DATA_START__*/'
data_end = b'/*__THORADAR_DATA_END__*/'
span = {
    'SITE_DATA': (data_start, data_end),
    'injected-papers': (b'const INJECTED_PAPERS=', b'let PAPERS=INJECTED_PAPERS.slice();'),
    'window-merge': (b'function inWindow(p){', b'const windowPapers=()=>PAPERS.filter(inWindow);'),
}
for name, page in [('HEAD', head), ('73dd34e', ref), ('7b2cf8e', old), ('HEAD^1', parent)]:
    raw = section(page, data_start, data_end)[len(data_start):-len(data_end)].strip()
    data = json.loads(raw.removeprefix(b'const SITE_DATA = ').removesuffix(b';'))
    print(f'{name}: briefing_date={data["briefing_date"]}, paper_count={len(data["papers"])}')

checks = []
for label, markers in span.items():
    actual = section(head, *markers)
    for name, page in [('73dd34e', ref)] + ([('7b2cf8e', old), ('HEAD^1', parent)] if label == 'SITE_DATA' else []):
        other = section(page, *markers)
        print(f'{label} HEAD=={name}: {actual == other}; bytes={len(actual)}; sha256={sha256(actual).hexdigest()}; ref_bytes={len(other)}; ref_sha256={sha256(other).hexdigest()}')
        checks.append(actual == other)

rules = blip_rules(head)
old_rules = blip_rules(ref)
removed = list((old_rules - rules).elements())
added = list((rules - old_rules).elements())
print(f'blip rules: 73dd34e={sum(old_rules.values())}, HEAD={sum(rules.values())}')
for rule in removed:
    print('-', rule.decode('utf-8'))
for rule in added:
    print('+', rule.decode('utf-8'))
assert not removed and added == [b'.blip.proto-blip.cohort::after{inset:-7px}']

paths = git('diff', '--name-only', '7b2cf8e..HEAD').decode('utf-8').splitlines()
bad = [p for p in paths if p != 'index.html' and not p.startswith(('tests/ux/', 'docs/tasks/T1130-I18N/'))]
print(f'changed paths={len(paths)}; outside scope={bad}')
assert paths and not bad

if '--prepared' in sys.argv:
    prepared = (out / 'ux-baseline.html').read_bytes()
    print(f'prepared baseline == raw first parent page: {prepared == parent}; bytes={len(prepared)}')
    assert prepared == parent
else:
    assert section(head, data_start, data_end) == section(old, data_start, data_end)
    (out / 'old-7b2cf8e.html').write_bytes(old)
raise SystemExit(0 if all(checks) else 1)



