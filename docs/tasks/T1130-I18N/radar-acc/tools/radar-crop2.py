# Orchestrator: cut the radar pictures out of the full-window captures made by radar-shots2.mjs, check every cut-out by
# numbers (size, ink), and build the before / after page for PI.  Every number in the page's words comes from the facts
# written by radar-shots2.mjs; nothing is typed in by hand.
# usage: E:/Python/python.exe radar-crop2.py
import json
import sys
from pathlib import Path

from PIL import Image

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
RAW = Path('D:/claude-tmp/T1130-I18N-BUILD/accept/int/radar-shots2-raw')
OUT = Path('D:/trackeep/trackeep-workbench/t1130-radar-shots')
DSF = 3
PAD = 10
made = []
problems = []


def load(page, size, window):
    return (Image.open(RAW / f'{page}-{size}-{window}.png').convert('RGB'),
            json.loads((RAW / f'{page}-{size}-{window}.json').read_text(encoding='utf-8')))


def ink(im, box=None):
    """share of pixels that are not the most common colour of the region, and the count of dark text-like pixels"""
    region = im.crop(box) if box else im
    small = region.resize((max(1, region.width // 3), max(1, region.height // 3)))
    colours = small.getcolors(maxcolors=small.width * small.height + 1)
    colours.sort(reverse=True)
    background = colours[0][1]
    dark = sum(n for n, c in colours if sum(c) < 3 * 150)
    return 1 - colours[0][0] / (small.width * small.height), dark


def cut(page, size, window, name, box):
    im, facts = load(page, size, window)
    x, y, w, h = box
    left, top = max(0, round(x * DSF)), max(0, round(y * DSF))
    right, bottom = min(im.width, round((x + w) * DSF)), min(im.height, round((y + h) * DSF))
    out = im.crop((left, top, right, bottom))
    path = OUT / name
    out.save(path, optimize=True)
    share, dark = ink(out)
    print(f'{name}: {out.width}x{out.height} from {im.width}x{im.height} | {path.stat().st_size} bytes | ink {share:.1%} of the area, dark pixels (third size) {dark}')
    made.append((name, out.width, out.height, share, dark, facts))
    if out.width < 300 or out.height < 300 or path.stat().st_size < 20000 or share < 0.005:
        problems.append(name)
    return im, facts


def disc_box(facts, pad=PAD):
    s = facts['geom']['scope']
    return s['x'] - pad, s['y'] - pad, s['w'] + 2 * pad, s['h'] + 2 * pad


def panel_box(facts):
    p = facts['geom']['panel']
    return p['x'] - 4, p['y'] - 4, p['w'] + 8, p['h'] + 8


def pair(window, size, label, out_name):
    """cut before and after; returns the facts of both"""
    _, before = load('before', size, window)
    _, after = load('after', size, window)
    whole = size == 'computer' and before['panelInside'] and after['panelInside']
    box_of = panel_box if whole else disc_box
    cut('before', size, window, f'before-{out_name}.png', box_of(before))
    cut('after', size, window, f'after-{out_name}.png', box_of(after))
    return before, after, whole


OUT.mkdir(parents=True, exist_ok=True)
for old in OUT.iterdir():
    if old.is_file() and old.suffix.lower() in ('.png', '.html'):
        old.unlink()

b_c, a_c, whole_c = pair('today', 'computer', 'computer', 'computer-today')
b_p, a_p, _ = pair('today', 'phone', 'phone', 'phone-today')
b_n, a_n, _ = pair('today', 'narrow computer', 'narrow computer', 'narrow-today')
b_c7, a_c7, whole_c7 = pair('seven days', 'computer', 'computer', 'computer-week')
b_p7, a_p7, _ = pair('seven days', 'phone', 'phone', 'phone-week')
b_n7, a_n7, _ = pair('seven days', 'narrow computer', 'narrow computer', 'narrow-week')

g = lambda f: f['geom']
for name, f in [('before computer today', b_c), ('after computer today', a_c), ('before computer week', b_c7), ('after computer week', a_c7)]:
    print(f'{name}: unmoved during capture {f["still"]} | page errors {f["errors"]} | data {g(f)["date"]} | days {g(f)["days"]}')
for f in (b_c, a_c, b_p, a_p, b_n, a_n, b_c7, a_c7, b_p7, a_p7, b_n7, a_n7):
    if not f['still'] or f['errors']:
        problems.append('capture facts ' + str(g(f)['days']) + ' ' + f['size'])

hint_c, hint_p = g(a_c7)['hint'], g(a_p7)['hint']
# the hint's letters really drawn: dark pixels inside the hint's rectangle on the "after" pictures
def hint_ink(facts, png):
    im, _ = load('after', facts['size'], facts['window'])
    r = facts['geom']['hint']['rect']
    box = (round(r['x'] * DSF), round(r['y'] * DSF), round((r['x'] + r['w']) * DSF), round((r['y'] + r['h']) * DSF))
    share, dark = ink(im, box)
    return box, dark


box_c, dark_c = hint_ink(a_c7, 'after-computer-week.png')
box_p, dark_p = hint_ink(a_p7, 'after-phone-week.png')
print(f'hint on the computer picture: {g(a_c7)["hint"]["rect"]} -> {box_c}, dark pixels (third size) {dark_c}')
print(f'hint on the phone picture: {g(a_p7)["hint"]["rect"]} -> {box_p}, dark pixels (third size) {dark_p}')
if dark_c < 15 or dark_p < 15:
    problems.append('hint letters')

n = lambda x: f'{x}'
page = f'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>雷达图：改之前 / 改之后</title>
<style>
body{{font-family:system-ui,"Microsoft YaHei","PingFang SC",sans-serif;margin:24px;background:#f5f5f2;color:#1d1d1d;line-height:1.75;font-size:16px}}
h1{{font-size:22px;margin:0 0 8px}}h2{{font-size:18px;margin:30px 0 10px}}
p{{max-width:1100px;margin:6px 0}}
.pair{{display:flex;gap:18px;align-items:flex-start;flex-wrap:wrap}}
figure{{margin:0;flex:1 1 420px;max-width:760px}}
img{{width:100%;height:auto;border:1px solid #bbb;background:#fff;display:block}}
figcaption{{margin-top:6px;font-size:15px}}
</style>
</head>
<body>
<h1>雷达图：改之前 / 改之后（还没发布）</h1>
<p>左边是现在用的摆法，右边是改完的样子。两边摆的是同一份数据：今天（{n(g(a_c)['date'])}）的 {n(g(a_c)['window'])} 篇，盘上 {n(g(a_c)['dots'])} 个点（另外 {n(g(a_c)['window'] - g(a_c)['dots'])} 篇不上盘，只在左边列表里，两边一样）。</p>
<p>改之前：电脑窗口里有 {n(len(g(b_c)['covered']))} 个点、手机上有 {n(len(g(b_p)['covered']))} 个点，中心被旁边的点盖住——手指或鼠标点它，开出来的是别的那一篇。改之后都是 {n(len(g(a_c)['covered']))} 个：每个点周围能点到的范围互不重叠，点哪一篇开哪一篇。</p>

<h2>一、今天的数据·电脑窗口（1440 宽）：雷达这一块</h2>
<div class="pair">
<figure><img src="before-computer-today.png" alt="改之前，电脑"><figcaption><b>改之前</b></figcaption></figure>
<figure><img src="after-computer-today.png" alt="改之后，电脑"><figcaption><b>改之后</b>：每块的点只在自己的扇形里，沿几条弧线排开；同一个扇形里分数越高的离圆心越近。</figcaption></figure>
</div>

<h2>二、今天的数据·手机（390 宽）：只看盘</h2>
<div class="pair">
<figure><img src="before-phone-today.png" alt="改之前，手机"><figcaption><b>改之前</b></figcaption></figure>
<figure><img src="after-phone-today.png" alt="改之后，手机"><figcaption><b>改之后</b></figcaption></figure>
</div>

<h2>三、时间拉到 7 天·电脑窗口：这是代价所在</h2>
<p>7 天一共 {n(g(a_c7)['window'])} 篇。改之前 {n(g(b_c7)['dots'])} 个点全挤在盘上；改之后盘上放得下 {n(g(a_c7)['dots'])} 个（每块里分数高的先放），其余 {n(g(a_c7)['window'] - g(a_c7)['dots'])} 篇只在左边列表里，一篇不少；盘的右下角写一行小字「{n(g(a_c7)['hint']['text'])}」。</p>
<div class="pair">
<figure><img src="before-computer-week.png" alt="改之前，7 天，电脑"><figcaption><b>改之前</b>（7 天）</figcaption></figure>
<figure><img src="after-computer-week.png" alt="改之后，7 天，电脑"><figcaption><b>改之后</b>（7 天）：右下角一行小字说明盘上放了几篇、列表里另有几篇。</figcaption></figure>
</div>

<h2>四、时间拉到 7 天·手机</h2>
<div class="pair">
<figure><img src="before-phone-week.png" alt="改之前，7 天，手机"><figcaption><b>改之前</b>（7 天）</figcaption></figure>
<figure><img src="after-phone-week.png" alt="改之后，7 天，手机"><figcaption><b>改之后</b>（7 天）：「{n(g(a_p7)['hint']['text'])}」</figcaption></figure>
</div>

<h2>五、今天的数据·窄一点的电脑窗口（1024 宽）：只看盘</h2>
<div class="pair">
<figure><img src="before-narrow-today.png" alt="改之前，窄窗口"><figcaption><b>改之前</b>：{n(len(g(b_n)['covered']))} 个点的中心被盖住。</figcaption></figure>
<figure><img src="after-narrow-today.png" alt="改之后，窄窗口"><figcaption><b>改之后</b>：{n(len(g(a_n)['covered']))} 个点的中心被盖住。</figcaption></figure>
</div>
</body>
</html>
'''
(OUT / 'compare.html').write_text(page, encoding='utf-8')
print('compare page:', OUT / 'compare.html', (OUT / 'compare.html').stat().st_size, 'bytes')
print('pictures made:', len(made))
print('pictures with something to explain:', problems or 'none')
print('crop exit=' + ('1' if problems else '0'))
