
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
import json
import re

page = Path('index.html').read_bytes()
embedded = json.loads(re.search(rb'const SITE_DATA = (.*?)\s*;?\s*/\*__THORADAR_DATA_END__\*/', page, re.S)[1])
history = json.loads(Path('data/radar_latest.json').read_bytes())
history = history if isinstance(history, list) else history['papers']
key = lambda p: str(p.get('pmid') or p.get('id') or '')
anchor = date.fromisoformat(embedded['briefing_date'])
active = {'1', '11', '2', '4', '3', '5', '10', '9'}
tiers = {'S', 'A', 'B', 'C', 'D'}
metadata = embedded.get('journal_meta', {})
def category(p):
    value = p.get('jcat')
    if value is None:
        value = metadata.get((p.get('journal_abbr') or '').upper())
    if value is None:
        value = metadata.get((p.get('journal_full') or '').upper())
    return str(value) if value is not None and value != '' else '待定'

rolling = {key(p): p for p in history if p and key(p)}
for p in embedded['papers']:
    identifier = key(p)
    if identifier and (identifier not in rolling or p.get('briefing_date') == embedded['briefing_date']):
        rolling[identifier] = p

for days, source in [(1, embedded['papers']), (7, rolling.values())]:
    start = (anchor - timedelta(days=days - 1)).isoformat()
    in_window = [p for p in source if start <= (p.get('briefing_date') or '') <= anchor.isoformat()]
    listed = [p for p in in_window if (p.get('tier') or '').upper() in tiers]
    sectors = Counter(category(p) for p in listed)
    eligible = sum(sectors[c] for c in active)
    print(json.dumps({'days': days, 'start': start, 'anchor': anchor.isoformat(),
                      'window': len(in_window), 'listed': len(listed), 'eligible': eligible,
                      'by_sector': dict(sorted(sectors.items()))}, ensure_ascii=False));

