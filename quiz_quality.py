# -*- coding: utf-8 -*-
"""4지선다 «보기 수준» 자동 검사 — 세 로봇(KDailyUtil · K달인 · K줄달음) 공용.

🔑 2026-12-04 사용자: 「터무니없는 보기가 있어 고르기 쉽다 — 난이도가 아니라 «수준»을 높이고 싶다」.
   그날 전수 검토(약 1,170문항)에서 고친 244건의 공통 꼴을 기계로 잡을 수 있는 것만 모았다.
   🔴 «그럴듯한가»는 기계가 못 본다 — 그건 생성 프롬프트(update_quiz.py · runner/ox_template.py)와
   주기적 전수 검토가 맡는다. 여기는 «꼴만 봐도 답이 보이는» 것만 본다.

  hard  = 문항을 받지 않는다(새로 만든 문항에만 적용)
  soft  = 경고만(기존 문항 · 사람이 볼 목록)

사용:
  python quiz_quality.py            # 기존 파일 전부 훑어 경고 목록
"""
import io
import json
import os
import re
import sys

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

ROOT = os.path.dirname(os.path.abspath(__file__))


def _script(s):
    """보기의 «글자 꼴» — 한글만 / 로마자·숫자 섞임."""
    return 'latin' if re.search(r'[A-Za-z0-9]', s) else 'hangul'


def _says(text, word):
    """[text]에 [word]가 «낱말로» 나오나 — 「알제」는 「알제리」 안에 있어도 아니다(조사가 붙는 건 맞다)."""
    if len(word) < 2 or not text:
        return False
    return re.search(re.escape(word) + r'(?:[은는이가을를의에와과도로만]|으로|에서)?(?![가-힣])', text) is not None


def check(question, options, answer):
    """→ [(등급, 이유)]"""
    out = []
    opts = [o.strip() for o in options or []]
    others = [o for o in opts if o != answer]
    if len(opts) != 4 or len(set(opts)) != 4 or answer not in opts:
        return [('hard', '보기 4개·중복·정답 자리가 맞지 않다')]

    # ② 정답만 질문에 나온다 — 단서가 샌다(질문에 나오는 오답은 괜찮다: 일부러 헷갈리게 한 것일 수 있다)
    if _says(question, answer) and not any(_says(question, o) for o in others):
        out.append(('hard', '정답 「%s」가 질문에 그대로 있다' % answer))

    # ③ 정답만 글자 꼴이 다르다(혼자 로마자·숫자 / 혼자 한글)
    if all(_script(o) != _script(answer) for o in others):
        out.append(('soft', '정답만 글자 꼴(로마자·숫자)이 다르다'))

    # ④ 정답만 길이가 튄다 — 오답 셋보다 2배 넘게 길거나, 오답 셋이 모두 정답의 절반이 안 된다
    lens = sorted(len(o) for o in others)
    if len(answer) >= 4 and len(answer) > 2 * lens[-1]:
        out.append(('soft', '정답만 혼자 길다(%d자 · 오답 최대 %d자)' % (len(answer), lens[-1])))
    if lens[0] >= 4 and len(answer) * 2 < lens[0]:
        out.append(('soft', '정답만 혼자 짧다'))

    # ⑤ 정답만 띄어쓰기가 있다/없다 — 「구 단위 정답 + 낱말 오답」
    if (' ' in answer) and not any(' ' in o for o in others) and len(answer) >= 6:
        out.append(('soft', '정답만 여러 낱말이다'))
    return out


def _rows():
    for fn in ('korean.json', 'knowledge.json', 'travel.json', 'trend.json'):
        p = os.path.join(ROOT, fn)
        if not os.path.exists(p):
            continue
        for q in json.load(io.open(p, encoding='utf-8')):
            if q.get('type') == 'MULTIPLE_CHOICE':
                yield '%s#%s' % (fn, q.get('id')), q.get('question'), q.get('options'), q.get('answer')
    p = os.path.join(ROOT, 'runner', 'sources', 'elem_gen.json')
    if os.path.exists(p):
        for g in json.load(io.open(p, encoding='utf-8')).get('items', []):
            yield 'elem_gen#%s' % g['id'], g['question'], g['options'], g['answer']
    p = os.path.join(ROOT, 'general_2026.json')
    if os.path.exists(p):
        for g in json.load(io.open(p, encoding='utf-8')).get('items', []):
            yield 'general#%s' % g['id'], g.get('prompt') or g.get('question'), g.get('choices'), g.get('answer')


def main():
    n, warn = 0, []
    for key, q, opts, ans in _rows():
        n += 1
        for level, why in check(q, opts, ans):
            warn.append((level, key, why))
    for level, key, why in sorted(warn):
        print('%-4s %-28s %s' % (level, key, why))
    print('\n%d문항 · hard %d · soft %d' % (n, sum(1 for w in warn if w[0] == 'hard'),
                                         sum(1 for w in warn if w[0] == 'soft')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
