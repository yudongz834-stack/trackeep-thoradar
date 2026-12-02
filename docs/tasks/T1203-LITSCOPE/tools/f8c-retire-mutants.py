# Orchestrator (main controller's own evidence for the F8c adjustment, 2026-12-03): build the two sample pages that show
# the check keeps its strength after the retired-display-elements are normalised away.
#   sample A (swept): the new rules' deletions applied to the template and dictionary — F8 must come out 4/4 GREEN against the untouched shell
#   sample B (broken): sample A plus one kept label rewritten — F8c must come out RED (kept blocks are still compared verbatim)
# Sweep mechanics learned from the 2026-12-03 first run: an emptied dictionary value leaks its key name on screen
# (t('extra.ai') renders 'extra.ai'), so the sweep must delete template calls / fallback expressions — that is also
# what the task brief tells the builder seat to do.
# usage: E:/Python/python.exe f8c-retire-mutants.py <index.html source> <output dir>
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
src = Path(sys.argv[1])
out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
text = src.read_text(encoding='utf-8')

# template calls the new rules delete outright (score-source suffix, score-source meta cell, generated-interpretation
# blocks in the detail card and on queue cards, raw-field note, missing-field apologies and the empty fallback block)
TEMPLATE_RETIRES = [
    ' · ${esc(show(paperText(p,\'score_source\')))}',
    '<div class="meta-cell"><small>${t(\'meta.score\')}</small><b>${esc(show(paperText(p,\'score_source\')))}</b></div>',
    "if(hasValue(note))blocks.push(`<p class=\"honesty-note\"><strong>${t('honest.ai')}</strong><br>${esc(note)}</p>`);",
    "if(!blocks.length)blocks.push(`<p class=\"honesty-note\">${t('honest.none')}</p>`);",
    "<span>${t('excerpt.note')}</span>",
    '<span class="proto-extra-block"><b>${t(\'extra.ai\')}</b>${esc(note)}</span>',
    "abstract||t('excerpt.missing')",
    "||t('abs.missing.read')",
    "||t('finding.missing')",
]
# dictionary values the new rules reword or empty (banned process-talk and missing-field apologies; label keeps only its formal part)
DICT_RETIRES = [
    ("'score.source.llm':'模型评分'", "'score.source.llm':''"),
    ("'score.source.heuristic':'规则评分'", "'score.source.heuristic':''"),
    ("'extra.ai':'生成解读 · 未经人审'", "'extra.ai':''"),
    ("'extra.abs':'摘要导读 · 原始字段'", "'extra.abs':'摘要导读'"),
    ("'title.en.missing':'英文题名暂缺'", "'title.en.missing':''"),
    ("'abs.missing.read':'摘要摘录暂缺，请通过锁定详情查阅题录。'", "'abs.missing.read':''"),
    ("'finding.missing':'结论字段暂缺，请在锁定详情中阅读原始摘要。'", "'finding.missing':''"),
    ("'finding.label':'一句话结论 · 原文字段首句'", "'finding.label':'一句话结论'"),
    ("'ai.note.missing':'生成解读暂缺。'", "'ai.note.missing':''"),
    ("'excerpt.note':'原始字段 · 非全文'", "'excerpt.note':''"),
    ("'excerpt.missing':'摘要摘录暂缺，请通过题录链接查阅原文。'", "'excerpt.missing':''"),
    ("'honest.ai':'生成解读 · 未经人审'", "'honest.ai':''"),
    ("'honest.none':'作者结论与疑点未生成，本版留白不硬写。评分只用于文献排序，不代表临床推荐。'", "'honest.none':''"),
]
for needle in TEMPLATE_RETIRES:
    if '||' in needle or needle.startswith('abstract||'):
        assert text.count(needle) == 1, ('template-pair', needle[:60], text.count(needle))
        text = text.replace(needle, 'abstract' if needle.startswith('abstract||') else '')
    else:
        assert text.count(needle) == 1, ('template', needle[:60], text.count(needle))
        text = text.replace(needle, '')
for old, new in DICT_RETIRES:
    assert text.count(old) == 1, ('dict', old[:60], text.count(old))
    text = text.replace(old, new)

# kept-block corruption for sample B: the excerpt label is a kept block that renders for every paper
corrupt = text.replace("'excerpt.label':'摘要导读'", "'excerpt.label':'摘要导读改坏'", 1)
assert corrupt != text

a = out / 'sample-a-swept.html'
b = out / 'sample-b-broken.html'
a.write_text(text, encoding='utf-8', newline='')
b.write_text(corrupt, encoding='utf-8', newline='')
print('sample A (swept) ->', a, a.stat().st_size, 'bytes')
print('sample B (kept label rewritten) ->', b, b.stat().st_size, 'bytes')
