# -*- coding: utf-8 -*-
"""세 앱 문항을 «눈으로 검수»할 목록으로 뽑는다 — 문제 · 보기 · 정답.

🔑 2026-12-07 사용자: 「문제·보기·정답 리스트를 육안으로 검수할 수 있게, 분량이 많으니 나눠서」.
   파일 하나에 CHUNK문항씩 Markdown 표로 나눈다. 정답은 보기 안에서 **굵게** 표시한다.
   맨 끝 「확인」 칸은 비워 둔다 — 문제가 보이면 거기에 적는다(❌ 정답 틀림 · ⚠️ 보기 이상 등).

🔴 출력은 이 저장소 «밖»에 둔다(public 저장소 · 매일 바뀌는 생성물). 기본값 = KDalin/main/doc/검수/

사용:
  python review_export.py                 # 기본 위치로
  python review_export.py <출력 폴더>
"""
import io
import json
import os
import sys

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

ROOT = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.normpath(os.path.join(ROOT, '..', '..', 'KDalin', 'main', 'doc', '검수'))
CHUNK = 100
CHUNK_DALIN = 40      # 달인은 한 문항이 길다(맞춤법 3~5개 + 어휘력)

CHO = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'


def initials(word):
    out = []
    for ch in word:
        c = ord(ch) - 0xAC00
        out.append(CHO[c // 588] if 0 <= c < 11172 else ch)
    return ''.join(out)


def cell(s):
    return ' '.join(str(s if s is not None else '').split()).replace('|', '\\|')


def opts(options, answer):
    return ' · '.join('**%s** ✅' % cell(o) if o == answer else cell(o) for o in options or [])


def load(path):
    return json.load(io.open(os.path.join(ROOT, path), encoding='utf-8'))


# ── 각 묶음 → [표 한 줄] ─────────────────────────────────────────────────────
def kdaily(fn):
    rows = []
    for q in load(fn):
        if q.get('type') == 'MULTIPLE_CHOICE':
            rows.append([q['id'], q.get('subCategory', ''), cell(q['question']), opts(q['options'], q['answer'])])
        else:
            rows.append([q['id'], q.get('subCategory', ''), cell(q['question']), '(주관식) 정답 **%s**' % cell(q['answer'])])
    return ['id', '분류', '문제', '보기 (✅ = 정답)'], rows


def choseong():
    rows = []
    for it in load('choseong_2026.json')['items']:
        ans = opts(it['choices'], it['answer']) if it.get('choices') else '**%s** (주관식)' % it['answer']
        rows.append([it.get('level', ''), initials(it['answer']), cell(it['definition']), ans])
    return ['난이도', '초성', '뜻풀이(힌트)', '정답 (보기가 있으면 ✅ = 정답)'], rows


def general():
    kinds = {'definition': '뜻풀이', 'idiom': '관용구', 'proverb': '속담'}
    rows = []
    for it in load('general_2026.json')['items']:
        rows.append([kinds.get(it.get('kind'), it.get('kind')), cell(it.get('question')),
                     cell(it.get('prompt')), opts(it['choices'], it['answer'])])
    return ['종류', '물음', '제시문', '보기 (✅ = 정답)'], rows


def runner_elem():
    rows = []
    for g in load('runner/sources/elem_gen.json')['items']:
        rows.append([g['id'], g.get('subCategory', ''), cell(g['question']), opts(g['options'], g['answer'])])
    return ['id', '분류', '문제', '보기 (✅ = 정답)'], rows


def runner_stock():
    rows = []
    for i, q in enumerate(load('runner/sources/주식용어사전.kquiz')['questions'], 1):
        rows.append([i, q.get('subCategory', ''), cell(q['question']), opts(q.get('options'), q['answer'])])
    return ['#', '분류', '문제', '보기 (✅ = 정답)'], rows


def dalin_blocks():
    """달인은 표가 아니라 문항마다 블록."""
    out = []
    for it in load('dalin_2026.json')['items']:
        lines = ['### %s · %s (%s)' % (it['id'], cell(it.get('title')), it.get('level')), '']
        lines.append('**맞춤법** (바른 표기 ✅ / 틀린 표기)')
        lines.append('')
        for sp in it.get('spelling', []):
            lines.append('- %d. **%s** ✅ / %s — %s' % (sp['order'], sp['right'], sp['wrong'], cell(sp.get('rule'))))
        v = it.get('vocab')
        if v:
            lines += ['', '**어휘력** — 「%s」의 뜻풀이에 **없는** 낱말은?' % v['headword'], '',
                      '> %s' % cell(v['definition']), '',
                      '보기: %s' % opts(v['choices'], v['answer'])]
        lines += ['', '확인: ', '', '---', '']
        out.append('\n'.join(lines))
    return out


# ── 쓰기 ──────────────────────────────────────────────────────────────────
def write_table(out_dir, stem, title, head, rows):
    files = []
    for n, i in enumerate(range(0, len(rows), CHUNK), 1):
        part = rows[i:i + CHUNK]
        name = '%s_%02d.md' % (stem, n)
        md = ['# %s — %d / %d (%d~%d번)' % (title, n, (len(rows) + CHUNK - 1) // CHUNK, i + 1, i + len(part)), '',
              '| # | ' + ' | '.join(head) + ' | 확인 |',
              '|---|' + '---|' * len(head) + '---|']
        for k, r in enumerate(part, i + 1):
            md.append('| %d | %s |  |' % (k, ' | '.join(str(c) for c in r)))
        io.open(os.path.join(out_dir, name), 'w', encoding='utf-8', newline='\n').write('\n'.join(md) + '\n')
        files.append((name, len(part)))
    return files


def write_blocks(out_dir, stem, title, blocks):
    files = []
    for n, i in enumerate(range(0, len(blocks), CHUNK_DALIN), 1):
        part = blocks[i:i + CHUNK_DALIN]
        name = '%s_%02d.md' % (stem, n)
        md = '# %s — %d / %d (%d~%d번)\n\n' % (title, n, (len(blocks) + CHUNK_DALIN - 1) // CHUNK_DALIN,
                                                i + 1, i + len(part)) + '\n'.join(part)
        io.open(os.path.join(out_dir, name), 'w', encoding='utf-8', newline='\n').write(md)
        files.append((name, len(part)))
    return files


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUT
    if os.path.isdir(out_dir):
        for f in os.listdir(out_dir):
            if f.endswith('.md'):
                os.remove(os.path.join(out_dir, f))
    os.makedirs(out_dir, exist_ok=True)

    groups = [
        ('KDailyUtil', [
            ('1_KDailyUtil_우리말', '우리말 (korean.json)', kdaily('korean.json')),
            ('1_KDailyUtil_상식', '상식 (knowledge.json)', kdaily('knowledge.json')),
            ('1_KDailyUtil_세계여행', '세계여행 (travel.json)', kdaily('travel.json')),
            ('1_KDailyUtil_트렌드', '트렌드 (trend.json)', kdaily('trend.json')),
        ]),
        ('K달인', [
            ('2_K달인_1초성', '①초성 (choseong_2026.json)', choseong()),
            ('2_K달인_2일반', '②일반 (general_2026.json)', general()),
        ]),
        ('K줄달음 (고유 문항만 — 나머지는 위 파일에서 가져온다)', [
            ('3_K줄달음_초등', '초등 (runner/sources/elem_gen.json)', runner_elem()),
            ('3_K줄달음_주식', '주식 용어 (runner/sources/주식용어사전.kquiz)', runner_stock()),
        ]),
    ]
    index = ['# 문항 검수 목록', '',
             '`korean_quiz_data/review_export.py`가 만든다 — 다시 만들면 **이 폴더의 .md를 지우고** 새로 쓴다.',
             '🔴 그래서 검수 메모는 «확인» 칸에 적은 뒤 **Claude에게 넘기거나 다른 곳에 옮겨 둔다.**', '',
             '보기에서 ✅ 표시가 정답이다. 「확인」 칸에: ❌ 정답 틀림 · ⚠️ 보기 이상 · 💬 기타', '']
    total = 0
    for gname, parts in groups:
        index += ['## %s' % gname, '']
        for stem, title, (head, rows) in parts:
            files = write_table(out_dir, stem, title, head, rows)
            total += len(rows)
            index.append('- **%s** — %d문항: %s' % (title, len(rows), ' · '.join('[%s](%s)' % (f[:-3].split('_')[-1], f)
                                                                                for f, _ in files)))
        if gname == 'K달인':
            blocks = dalin_blocks()
            files = write_blocks(out_dir, '2_K달인_3달인', '③달인 — 맞춤법·어휘력 (dalin_2026.json)', blocks)
            total += len(blocks)
            index.append('- **③달인 — 맞춤법·어휘력** — %d문항(%d개씩): %s' % (
                len(blocks), CHUNK_DALIN, ' · '.join('[%s](%s)' % (f[:-3].split('_')[-1], f) for f, _ in files)))
        index.append('')
    index.append('합계 **%d문항**' % total)
    io.open(os.path.join(out_dir, '0_목차.md'), 'w', encoding='utf-8', newline='\n').write('\n'.join(index) + '\n')
    print('→ %s · %d문항 · 파일 %d개' % (out_dir, total, len([f for f in os.listdir(out_dir) if f.endswith('.md')])))


if __name__ == '__main__':
    main()
