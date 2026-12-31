# -*- coding: utf-8 -*-
"""K줄달음(퀴즈 러너) 문항 — `runner_2026.json`.

🔑 출처마다 형식이 다르다 → **여기서 하나로 합친다** (K줄달음 doc/03 10-15). 앱은 결과만 읽는다.

  출처                         카테고리       OX 문장
  knowledge/travel/korean/trend 상식 등       Gemini가 만든 «틀»에 보기를 넣는다 (며칠에 나눠)
  runner/sources/*.kquiz        경제          〃
  general_2026.json             우리말 사전   정해진 문장 (AI 없음 · 뜻풀이는 원문 그대로)
  kdalin/confusables.py         맞춤법        정해진 문장 (AI 없음)
  runner/sources/elem_gen.json  상식 등(초등) 로봇이 새로 만든 문항 + 틀 (하루 20문항, 목표 수까지)

🔴 **기존 파일은 읽기만 한다** — knowledge.json 등은 KDailyUtil, general_2026.json은 K달인이 쓴다.
🔴 문항 하나 = 항목 하나(`id` = 원 문항). 4지선다(`mc`)와 OX 문장들(`ox`)을 같이 담는다 —
   앱은 한 판에 같은 `id`를 한 번만 낸다(같은 문항의 O/X가 이어 나오면 답이 샌다, K줄달음 doc/03 10-15).

사용:
  python runner/build_runner.py             # 변환 대기 문항을 하루치만 Gemini로
  python runner/build_runner.py --no-ai     # Gemini 없이(정해진 문장·캐시만)
  python runner/build_runner.py --selftest  # 가짜 응답으로 한 바퀴 (파일 안 씀 · 키 불필요)
"""
import glob
import hashlib
import io
import json
import os
import re
import sys

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'kdalin'))
sys.path.insert(0, ROOT)   # quiz_quality.py (세 로봇 공용)

import ox_template  # noqa: E402
import quiz_quality  # noqa: E402
from josa import normalize  # noqa: E402

OUT = os.path.join(ROOT, 'runner_2026.json')

# 🔑 하루치 — 기존 로봇들과 무료 한도를 나눠 쓴다. 비상시 워크플로 env로 줄이거나 늘린다.
CALLS_PER_RUN = int(os.environ.get('RUNNER_CALLS_PER_RUN') or 2)
BATCH = int(os.environ.get('RUNNER_BATCH') or 30)   # 2회 × 30 = 하루 60문항 → 약 790문항이 2주 남짓

# 🔑 «쉬운 X» 고르기 (K줄달음 doc/09 §9, 2026-12-07) — 변환·다시 매기기가 남긴 호출로만.
#    응답이 «id + 보기 하나»라 짧다 → 한 번에 많이 묻는다. 2회 × 100 = 하루 200문항, 초등부터.
EASY_BATCH = int(os.environ.get('RUNNER_EASY_BATCH') or 100)

# 🔑 초등 문항 새로 만들기 (K줄달음 doc/03 2026-10-26) — 1단계가 7판쯤이면 겹친다.
#    하루 1회 × 20문항, 초등(OX 있는 것)이 목표 수에 닿으면 멈춘다. 0이면 만들지 않는다.
GEN_CALLS_PER_RUN = int(os.environ.get('RUNNER_GEN_CALLS') or 1)
GEN_BATCH = 20
ELEM_TARGET = int(os.environ.get('RUNNER_ELEM_TARGET') or 300)
GEN_FILE = os.path.join(HERE, 'sources', 'elem_gen.json')
GEN_CATEGORIES = ('상식', '세계여행', '우리말')
GEN_MAX_QUESTION_CHARS = 60

# 🔑 관문(레인)에 들어가는 보기 길이 — 넘으면 4지선다로는 안 쓰고 OX로만 쓴다 (K줄달음 P0: 6자 확인)
MC_MAX_OPTION_CHARS = 10

CREDIT = '뜻풀이 출처: 국립국어원 표준국어대사전 (CC BY-SA 2.0 KR)'
FORBIDDEN = ['우리말 겨루기', '우리말겨루기', 'KBS']

# 기존 파일 → 게임 카테고리. 🔴 순서 = Gemini 변환 순서(상식부터)
LEGACY = [
    ('knowledge.json', '상식'),
    ('travel.json', '세계여행'),
    ('korean.json', '우리말'),
    ('trend.json', '신조어'),
]
SUB = {
    '시사 상식': '시사',
    '맞춤법 및 띄어쓰기': '맞춤법',
    '고난이도 고유어': '고유어', '순우리말': '고유어', '아름다운 순우리말': '고유어',
    '국가 수도': '수도', '국가수도': '수도', '국가명': '수도',
    '세계명소': '명소', '세계 명소': '명소', '해외명소': '명소', '관광명소': '명소', '랜드마크': '명소',
    '최신 유행어/신조어': '신조어', '최신 유행어': '신조어', '유행어/신조어': '신조어', '유행어': '신조어',
    '라이프스타일': '신조어',
}
GENERAL_SUB = {'definition': '뜻풀이', 'idiom': '관용구', 'proverb': '속담'}

# 🔴 사실이 의심스러운 원 문항 — 확인 전까지 내지 않는다
#    (30036 거중기·30072 사정전은 knowledge.json 수정 확인되어 2026-12-31 해제)
SKIP_IDS = {}

CATEGORY_ORDER = ['상식', '세계여행', '우리말', '신조어', '경제', '우리말 사전', '맞춤법']
LEVEL_OF = {1: 'easy', 2: 'normal', 3: 'hard'}   # 옛 응답(수준 도입 전) 읽기용

# 🔑 수준 = 교과 과정 기준 4단계 + 그 안의 1~3 (K줄달음 doc/03 2026-10-20)
#    🔑 tier는 앱이 «같은 수준 안에서 쉬운 것부터» 내는 순서에만 쓴다 — 화면에 안 보인다.
GRADES = {1: 'elem', 2: 'middle', 3: 'high', 4: 'expert'}
# 옛 앱(level만 읽는다)이 그대로 돌게 level도 채운다
LEVEL_BY_GRADE = {'elem': 'easy', 'middle': 'normal', 'high': 'normal', 'expert': 'hard'}


def load(path, default):
    if not os.path.exists(path):
        return default
    with io.open(path, encoding='utf-8') as f:
        return json.load(f)


def has_forbidden(*texts):
    return any(w in (t or '') for t in texts for w in FORBIDDEN)


def ox_key(question, options, answer):
    """원 문항이 바뀌면 OX를 다시 만든다 — 질문·보기·정답의 지문(指紋)."""
    raw = json.dumps([question, options, answer], ensure_ascii=False)
    return hashlib.sha1(raw.encode('utf-8')).hexdigest()[:10]


def sane_mc(options, answer):
    return (len(options) == 4 and len(set(options)) == 4 and answer in options
            and all(isinstance(o, str) and o.strip() for o in options))


# ── 출처 읽기 ──────────────────────────────────────────────────────────────

def legacy_sources():
    out = []
    for fn, category in LEGACY:
        for q in load(os.path.join(ROOT, fn), []):
            if q.get('type') != 'MULTIPLE_CHOICE' or q.get('id') in SKIP_IDS:
                continue
            options, answer = q.get('options') or [], q.get('answer')
            if not sane_mc(options, answer):
                continue
            if has_forbidden(q.get('question'), q.get('explanation'), *options):
                continue
            sub = (q.get('subCategory') or '').strip()
            out.append({
                'id': 'q-%s' % q['id'], 'via': 'ai', 'category': category,
                'subCategory': SUB.get(sub, sub),
                'question': q['question'].strip(), 'prompt': '',
                'options': options, 'answer': answer,
                'explanation': (q.get('explanation') or '').strip(), 'credit': '',
            })
    return out


def kquiz_sources():
    """runner/sources/*.kquiz — 🔑 「경제」(주식 용어 사전). 거의 AI 생성, 사용 확정 (K줄달음 doc/03 10-16 Q3)."""
    out = []
    for path in sorted(glob.glob(os.path.join(HERE, 'sources', '*.kquiz'))):
        for q in load(path, {}).get('questions', []):
            options, answer = q.get('options') or [], q.get('answer')
            if q.get('type') != 'MULTIPLE_CHOICE' or not sane_mc(options, answer):
                continue
            if has_forbidden(q.get('question'), q.get('explanation'), *options):
                continue
            # .kquiz에는 id가 없다 → 질문 글로 만든다(순서가 바뀌어도 같은 id)
            qid = 'eco-' + hashlib.sha1(q['question'].encode('utf-8')).hexdigest()[:8]
            out.append({
                'id': qid, 'via': 'ai', 'category': '경제',
                'subCategory': (q.get('subCategory') or '').strip(),
                'question': q['question'].strip(), 'prompt': '',
                'options': options, 'answer': answer,
                'explanation': (q.get('explanation') or '').strip(), 'credit': '',
            })
    return out


def general_sources():
    """general_2026.json (K달인 ②일반). 🔴 뜻풀이는 원문 그대로 — prompt 자리에만 둔다 (doc/04 §4)."""
    out = []
    for g in load(os.path.join(ROOT, 'general_2026.json'), {}).get('items', []):
        kind = g.get('kind')
        if kind not in GENERAL_SUB:
            continue
        options, answer = g.get('choices') or [], g.get('answer')
        if not sane_mc(options, answer) or not (g.get('prompt') or '').strip():
            continue
        out.append({
            'id': g['id'], 'via': kind, 'category': '우리말 사전', 'subCategory': GENERAL_SUB[kind],
            'question': g.get('question') or '', 'prompt': g['prompt'],
            'options': options, 'answer': answer,
            'explanation': '', 'credit': CREDIT,
        })
    return out


def gen_sources(gen):
    """runner/sources/elem_gen.json — 로봇이 새로 만든 초등 문항. 틀까지 같이 있다(변환을 거치지 않는다)."""
    return [{
        'id': g['id'], 'via': 'gen', 'category': g['category'], 'subCategory': g['subCategory'],
        'question': g['question'], 'prompt': '', 'options': g['options'], 'answer': g['answer'],
        'explanation': g['explanation'], 'credit': '', 'template': g['template'], 'tier': g['tier'],
    } for g in gen]


def accept_generated(row, known_answers):
    """새로 받은 문항 한 줄 → (저장할 항목, None) 또는 (None, 이유). 🔴 하나라도 걸리면 버린다."""
    def text(k):
        v = row.get(k)
        return v.strip() if isinstance(v, str) else ''

    question, answer, template = text('question'), text('answer'), text('template')
    options = row.get('options')
    if not isinstance(options, list) or not all(isinstance(o, str) for o in options):
        return None, '보기가 문자열 목록이 아니다'
    options = [o.strip() for o in options]
    if text('category') not in GEN_CATEGORIES:
        return None, 'category가 이상하다 (%s)' % text('category')
    if not question or len(question) > GEN_MAX_QUESTION_CHARS:
        return None, '질문이 비었거나 %d자를 넘는다' % GEN_MAX_QUESTION_CHARS
    if '{X}' in question:   # 4지 질문에 틀 표기가 그대로 나갔다(2026-12-17)
        return None, '질문에 {X}가 있다'
    if not sane_mc(options, answer):
        return None, '보기 4개·정답이 맞지 않다'
    if any(len(o) > MC_MAX_OPTION_CHARS for o in options):
        return None, '보기가 %d자를 넘는다' % MC_MAX_OPTION_CHARS
    if answer in known_answers:
        return None, "이미 있는 정답 '%s'" % answer
    # 🔑 2026-12-04 «보기 수준» 자동 검사(quiz_quality.py) — 꼴만 봐도 답이 보이면 버린다
    hard = [why for lv, why in quiz_quality.check(question, options, answer) if lv == 'hard']
    if hard:
        return None, '보기 수준: %s' % hard[0]
    if has_forbidden(question, text('explanation'), template, *options):
        return None, '금지어가 들어 있다'
    problems = ox_template.verify(template, options, answer)
    if problems:
        return None, '틀: ' + '; '.join(problems)
    tier = row.get('tier') if row.get('tier') in (1, 2, 3) else 2
    return {
        'id': 'el-' + hashlib.sha1(question.encode('utf-8')).hexdigest()[:8],
        'category': text('category'), 'subCategory': text('subCategory'),
        'question': question, 'options': options, 'answer': answer,
        'explanation': text('explanation'), 'template': normalize(template), 'tier': tier,
    }, None


def pair_sources():
    """kdalin/confusables.py — 「바른 표기로 달려라」 2갈래. 한쪽만 맞는 짝만 있다(허용 규정 제외)."""
    from confusables import PAIRS
    out = []
    for right, wrong, _head, _sense, rule in PAIRS:
        # 보기 순서는 낱말로 정한다 — 매번 같고, 정답이 늘 왼쪽(위)이지는 않다
        flip = hashlib.sha1(right.encode('utf-8')).digest()[0] % 2 == 1
        out.append({
            'id': 'sp-' + right, 'via': 'pair', 'category': '맞춤법', 'subCategory': '바른 표기',
            'question': '바른 표기는?', 'prompt': '',
            'options': [wrong, right] if flip else [right, wrong], 'answer': right,
            'wrong': wrong, 'explanation': rule, 'credit': '',
        })
    return out


# ── 항목 만들기 ────────────────────────────────────────────────────────────

# 🔑 «오답 보기의 정체» (K줄달음 doc/11, 2026-12-07) — 「'노래' — 이 뜻에 맞는 낱말이다」가 X면
#    «그럼 노래는?»을 보여 준다. 사전 뜻풀이 오답은 K달인이 이미 받아 둔 표준국어대사전 뜻풀이(원문 그대로)로 — AI 없음.
#    항목에 oxWhy: {오답 보기: 뜻풀이}. 출처 표기는 항목 credit이 이미 같은 사전이다.
NIKL_CACHE = os.path.join(ROOT, 'kdalin', 'nikl_cache.json')
_NIKL_DEFS = None


def nikl_defs():
    global _NIKL_DEFS
    if _NIKL_DEFS is None:
        _NIKL_DEFS = load(NIKL_CACHE, {}).get('defs', {}) if os.path.exists(NIKL_CACHE) else {}
    return _NIKL_DEFS


def ox_why(src):
    """사전 뜻풀이 문항의 오답 보기마다 뜻풀이(원문). 관용구·속담은 아직 없다 → {}."""
    if src.get('via') != 'definition':
        return {}
    defs = nikl_defs()
    return {o: defs[o] for o in src['options']
            if o != src['answer'] and isinstance(defs.get(o), str) and defs[o].strip()}


# 🔑 부정 틀(«{X}(은)는 … 아니다»)은 OX로 내지 않는다 (K줄달음 doc/11 §5, 2026-12-07) — O·X가 뒤집혀 읽히고
#    «돕기 위해는»처럼 조사가 어색하다. 4지(«아닌 것은?»)로는 그대로 낸다.
NEGATIVE_TEMPLATE = re.compile(r'아니(?:다|었다|였다)\.?$')


def negative_template(template):
    return bool(template) and bool(NEGATIVE_TEMPLATE.search(template.strip()))

def fixed_ox(src):
    """AI 없이 만드는 OX 문장. 🔴 조사가 필요 없는 꼴로 쓴다(따옴표 뒤 «—»)."""
    via = src['via']
    if via == 'pair':
        return [{'text': "'%s' — 바른 표기다." % src['answer'], 'answer': 'O'},
                {'text': "'%s' — 바른 표기다." % src['wrong'], 'answer': 'X'}]
    tail = {'definition': '낱말이다', 'idiom': '관용구다', 'proverb': '속담이다'}[via]
    mark = "'%s'" if via == 'definition' else '「%s」'
    ordered = [src['answer']] + [o for o in src['options'] if o != src['answer']]
    return [{'text': '%s — 이 뜻에 맞는 %s.' % (mark % o, tail), 'answer': 'O' if o == src['answer'] else 'X'}
            for o in ordered]


def easy_choice(src, value):
    """«쉬운 X»로 고른 보기가 지금 보기에서 쓸 수 있으면 그 값, 아니면 None."""
    if isinstance(value, str) and value in src['options'] and value != src['answer']:
        return value
    return None


def mark_easy(item, src, value):
    """틀로 만든 OX에 «쉬운 X» 표시를 단다. 🔴 statements()의 순서 = [정답] + 보기 순서대로 오답."""
    value = easy_choice(src, value)
    if not value or len(item['ox']) != len(src['options']):
        return
    wrong = [o for o in src['options'] if o != src['answer']]
    item['oxEasy'] = value
    item['ox'][1 + wrong.index(value)]['easy'] = True


def make_item(src, conv, easy=None, fixed_grades=None):
    easy = easy or {}
    fixed_grades = fixed_grades or {}
    options, answer = src['options'], src['answer']
    mc = None
    if all(len(o) <= MC_MAX_OPTION_CHARS for o in options):
        mc = {'options': options, 'answer': answer}
    item = {
        'id': src['id'], 'category': src['category'], 'subCategory': src['subCategory'],
        'level': 'normal', 'question': src['question'], 'prompt': src['prompt'],
        'mc': mc, 'ox': [], 'explanation': src['explanation'], 'credit': src['credit'],
    }
    if src['via'] == 'gen':
        item.update(level='easy', grade='elem', tier=src['tier'], oxTemplate=src['template'])
        if negative_template(src['template']):
            item['oxSkip'] = '부정 틀'
            return item
        item['ox'] = ox_template.statements(src['template'], options, answer)
        mark_easy(item, src, easy.get(src['id']))
        return item
    if src['via'] != 'ai':
        fg = fixed_grades.get(src['id'])
        if fg and fg.get('grade'):
            item['grade'], item['tier'] = fg['grade'], fg['tier']
            item['level'] = fg.get('level') or LEVEL_BY_GRADE.get(fg['grade'], 'normal')
        item['ox'] = fixed_ox(src)
        why = ox_why(src)
        if why:
            item['oxWhy'] = why
        return item
    c = conv.get(src['id'])
    if c and c.get('oxKey') == ox_key(src['question'], options, answer):
        item['level'] = c.get('level') or 'normal'
        if c.get('grade'):
            item['grade'], item['tier'] = c['grade'], c['tier']
        item['oxKey'] = c['oxKey']
        if c.get('oxSkip'):
            item['oxSkip'] = c['oxSkip']
        elif negative_template(c.get('oxTemplate')):
            item['oxSkip'] = '부정 틀'
        elif c.get('oxTemplate'):
            item['oxTemplate'] = c['oxTemplate']
            item['ox'] = ox_template.statements(c['oxTemplate'], options, answer)
            mark_easy(item, src, easy.get(src['id']))
    return item


def grading(row):
    """응답의 grade·tier → {'grade', 'tier', 'level'}. 🔴 값이 이상하면 {} — 매기지 않은 채로 둔다."""
    grade, tier = row.get('grade'), row.get('tier')
    if not isinstance(grade, int) or grade not in GRADES:
        return {}
    if not isinstance(tier, int) or tier not in (1, 2, 3):
        tier = 2
    name = GRADES[grade]
    return {'grade': name, 'tier': tier, 'level': LEVEL_BY_GRADE[name]}


def apply_answer(src, row):
    """Gemini 응답 한 줄 → 캐시 항목. 🔴 검사에 걸리면 내지 않고 이유를 남긴다(매일 다시 묻지 않게)."""
    key = ox_key(src['question'], src['options'], src['answer'])
    graded = grading(row) or {
        'level': LEVEL_OF.get(row.get('level') if isinstance(row.get('level'), int) else None, 'normal')}
    if row.get('ok') is False:
        return dict(graded, oxKey=key, oxSkip='AI: %s' % (row.get('why') or '부적합'))
    template = row.get('template')
    problems = ox_template.verify(template, src['options'], src['answer'])
    if not problems and has_forbidden(template):
        problems = ['금지어가 들어 있다']
    if problems:
        return dict(graded, oxKey=key, oxSkip='검사: %s' % '; '.join(problems))
    return dict(graded, oxKey=key, oxTemplate=normalize(template.strip()))


def all_sources(gen=()):
    return legacy_sources() + kquiz_sources() + general_sources() + pair_sources() + gen_sources(gen)


def build(ask, use_ai=True, ask_grades=None, ask_new=None, ask_easy=None):
    """ask(batch) → {id: row}. 반환: (items, 요약, 새로 만든 초등 문항 전체).

    🔑 ask_grades가 있으면 변환 대기가 다 끝난 뒤 남는 호출로 «수준 없는» 옛 변환을 다시 매긴다
       (수준 도입 전 240문항 — K줄달음 doc/03 2026-10-20). 틀은 건드리지 않는다.
    🔑 ask_new(count, avoid)가 있으면 초등 문항을 새로 받는다 — 변환이 한도에 막히지 않았을 때만.
    🔑 ask_easy(batch)가 있으면 남은 호출로 «쉬운 X»(K줄달음 1단계용 오답 문장)를 고른다 — 초등부터.
    """
    existing = load(OUT, {}).get('items', [])
    conv = {it['id']: it for it in existing if it.get('oxKey')}
    fixed_grades = {
        it['id']: {
            'grade': it['grade'],
            'tier': it.get('tier', 2),
            'level': it.get('level') or LEVEL_BY_GRADE.get(it['grade'], 'normal'),
        }
        for it in existing
        if it.get('grade') and not it.get('oxKey') and not str(it.get('id', '')).startswith('el-')
    }
    easy = {it['id']: it['oxEasy'] for it in existing if it.get('oxEasy')}
    gen = list(load(GEN_FILE, {}).get('items', []))
    sources = all_sources(gen)

    # 🔑 2026-12-04 — 원 문항의 «오답 보기만» 바뀌었으면 틀을 그대로 쓴다(Gemini 다시 안 부름).
    #    전에는 보기 하나만 손봐도 지문이 달라져 OX가 빠진 채 며칠 변환을 기다렸다.
    #    🔴 질문이 같고 · 틀이 새 보기로도 검사를 통과하고 · «O 문장»(=정답)이 그대로일 때만.
    rekeyed = 0
    old_items = {it['id']: it for it in existing}
    for s in sources:
        c = conv.get(s['id'])
        new_key = ox_key(s['question'], s['options'], s['answer'])
        if s['via'] != 'ai' or not c or c.get('oxKey') == new_key:
            continue
        old = old_items.get(s['id'], {})
        if old.get('question') != s['question']:
            continue
        if c.get('oxTemplate'):
            if ox_template.verify(c['oxTemplate'], s['options'], s['answer']):
                continue
            o_old = [x['text'] for x in old.get('ox', []) if x.get('answer') == 'O']
            o_new = [x['text'] for x in ox_template.statements(c['oxTemplate'], s['options'], s['answer'])
                     if x.get('answer') == 'O']
            if o_old != o_new:
                continue
        elif not str(c.get('oxSkip', '')).startswith('AI:'):
            continue
        c['oxKey'] = new_key
        rekeyed += 1
    if rekeyed:
        print('보기만 바뀐 %d문항 — 틀을 그대로 쓴다' % rekeyed)

    pending = [s for s in sources if s['via'] == 'ai'
               and conv.get(s['id'], {}).get('oxKey') != ox_key(s['question'], s['options'], s['answer'])]
    print('출처 %d문항 · OX 변환 대기 %d' % (len(sources), len(pending)))

    converted, regraded, calls, blocked = 0, 0, 0, False
    regrade_failed = False
    if use_ai and pending:
        for n in range(CALLS_PER_RUN):
            batch = pending[n * BATCH:(n + 1) * BATCH]
            if not batch:
                break
            calls += 1
            print('  🤖 변환 %d/%d — %d문항' % (n + 1, CALLS_PER_RUN, len(batch)))
            rows = ask(batch)
            if not rows:
                print('  ↪ 이번 실행은 여기까지 — 내일 이어서 한다')
                calls = CALLS_PER_RUN   # 🔴 한도에 막혔으면 다시 매기기·새로 만들기도 하지 않는다
                blocked = True
                break
            for s in batch:
                row = rows.get(s['id'])
                if row:
                    conv[s['id']] = apply_answer(s, row)
                    converted += 1

    # 🔑 변환이 다 끝났을 때만 — 한도를 나눠 쓰지 않는다
    #    옛 AI 변환(수준 없음) + AI를 안 거친 우리말 사전·맞춤법 문항도 함께 수준을 매긴다
    still_pending = len(pending) - converted
    regrade = (
        [s for s in sources if s['via'] == 'ai' and s['id'] in conv and not conv[s['id']].get('grade')
         and conv[s['id']].get('oxKey') == ox_key(s['question'], s['options'], s['answer'])]
        + [s for s in sources if s['via'] not in ('ai', 'gen') and s['id'] not in fixed_grades]
    )
    if use_ai and ask_grades and still_pending == 0 and regrade:
        for n in range(CALLS_PER_RUN - calls):
            batch = regrade[n * BATCH:(n + 1) * BATCH]
            if not batch:
                break
            calls += 1
            print('  🤖 수준 다시 매기기 — %d문항' % len(batch))
            rows = ask_grades(batch)
            if not rows:
                regrade_failed = True
                break
            for s in batch:
                graded = grading(rows.get(s['id']) or {})
                if graded:
                    if s['via'] == 'ai':
                        conv[s['id']] = dict(conv[s['id']], **graded)
                    else:
                        fixed_grades[s['id']] = graded
                    regraded += 1

    # 🔑 «쉬운 X» — 틀이 있는(=OX 문장이 보기 수만큼인) 문항만, 초등부터. 남은 호출로만
    def has_template(s):
        if s['via'] == 'gen':
            return True
        c = conv.get(s['id'], {})
        return s['via'] == 'ai' and bool(c.get('oxTemplate')) and c.get('oxKey') == ox_key(
            s['question'], s['options'], s['answer'])

    def grade_rank(s):
        g = 'elem' if s['via'] == 'gen' else conv.get(s['id'], {}).get('grade')
        order = [GRADES[k] for k in sorted(GRADES)]
        return order.index(g) if g in order else len(order)

    easy_wait = sorted((s for s in sources if has_template(s) and len(s['options']) == 4
                        and not easy_choice(s, easy.get(s['id']))), key=grade_rank)
    picked = 0
    if use_ai and ask_easy and not blocked and not regrade_failed and still_pending == 0 and easy_wait:
        for n in range(CALLS_PER_RUN - calls):
            batch = easy_wait[n * EASY_BATCH:(n + 1) * EASY_BATCH]
            if not batch:
                break
            calls += 1
            print('  🤖 쉬운 X 고르기 — %d문항' % len(batch))
            rows = ask_easy(batch)
            if not rows:
                break
            for s in batch:
                value = easy_choice(s, (rows.get(s['id']) or {}).get('easy'))
                if value:
                    easy[s['id']] = value
                    picked += 1

    # 🔑 초등이 목표에 못 미치면 새로 만든다 — 변환과 별도 호출 수(GEN_CALLS_PER_RUN)
    elem = sum(1 for c in conv.values() if c.get('grade') == 'elem' and c.get('oxTemplate')) + len(gen)
    made, rejected = 0, []
    if use_ai and ask_new and not blocked and elem < ELEM_TARGET:
        known = {s['answer'] for s in sources}
        for _ in range(GEN_CALLS_PER_RUN):
            print('  🤖 초등 문항 새로 만들기 — %d문항 (초등 %d/%d)' % (GEN_BATCH, elem + made, ELEM_TARGET))
            rows = ask_new(GEN_BATCH, sorted(known))
            if not rows:
                break
            for row in rows:
                got, why = accept_generated(row, known) if isinstance(row, dict) else (None, '객체가 아니다')
                if got and got['id'] in {g['id'] for g in gen}:
                    got, why = None, '같은 질문이 있다'
                if not got:
                    rejected.append(why)
                    continue
                gen.append(got)
                known.add(got['answer'])
                made += 1
        if rejected:
            print('  ↪ 버린 것 %d: %s' % (len(rejected), ' / '.join(rejected[:5])))
        sources = all_sources(gen)

    items = [make_item(s, conv, easy, fixed_grades) for s in sources]
    items.sort(key=lambda it: (CATEGORY_ORDER.index(it['category']), it['id']))

    summary = {
        'items': len(items),
        'mc': sum(1 for it in items if it['mc']),
        'oxItems': sum(1 for it in items if it['ox']),
        'statements': sum(len(it['ox']) for it in items),
        'skipped': sum(1 for it in items if it.get('oxSkip')),
        'pending': sum(1 for it in items if not it['ox'] and not it.get('oxSkip')),
        'convertedThisRun': converted,
        'graded': sum(1 for it in items if it.get('grade')),
        'regradePending': len(regrade) - regraded,
        'regradedThisRun': regraded,
        'elem': sum(1 for it in items if it.get('grade') == 'elem' and it['ox']),
        'generated': len(gen),
        'generatedThisRun': made,
        'generatedRejected': len(rejected),
        'oxEasy': sum(1 for it in items if it.get('oxEasy')),
        'oxEasyPending': len(easy_wait) - picked,
        'oxEasyThisRun': picked,
    }
    return items, summary, gen


def write(items):
    # 🔑 «한 줄에 한 문항» — 앱이 통째로 받는 파일이라 들여쓰기 공백을 뺀다(약 절반).
    #    그래도 줄 단위라 git diff로 어느 문항이 바뀌었는지 보인다.
    rows = ',\n'.join(json.dumps(it, ensure_ascii=False, separators=(',', ':')) for it in items)
    text = '{"version":1,"items":[\n' + rows + '\n]}\n'
    if os.path.exists(OUT) and io.open(OUT, encoding='utf-8').read() == text:
        print('바뀐 것이 없다 — 쓰지 않는다')
        return
    with io.open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    print('💾 %s 저장' % os.path.basename(OUT))


def selftest():
    """키 없이 한 바퀴 — 가짜 응답으로 틀 검사·조사·문장 생성을 본다. 파일은 쓰지 않는다."""
    global OUT
    OUT = os.path.join(HERE, '__selftest_none__.json')   # 캐시 없이 시작

    def fake_ask(batch):
        rows = {}
        for s in batch:
            if s['id'] == 'q-30002':
                rows[s['id']] = {'id': s['id'], 'template': '태양계에서 가장 큰 행성은 {X}이다.',
                                 'grade': 1, 'tier': 1, 'ok': True}
            elif s['id'] == 'q-30067':
                rows[s['id']] = {'id': s['id'], 'ok': False, 'why': '기준 연도가 있다', 'grade': 1}
            elif s['id'] == 'q-30004':
                # 옛 형식(수준 도입 전) — level만 온다
                rows[s['id']] = {'id': s['id'], 'template': "'별이 빛나는 밤'을 그린 작가는 {X}(이)다.",
                                 'level': 1, 'ok': True}
            else:
                rows[s['id']] = {'id': s['id'], 'template': s['question'], 'grade': 9, 'ok': True}
        return rows

    asked = []

    def fake_grades(batch):
        asked.extend(s['id'] for s in batch)
        return {s['id']: {'id': s['id'], 'grade': 4, 'tier': 3} for s in batch}

    def fake_new(count, avoid):
        assert '목성' in avoid, '이미 있는 정답을 알려 준다'
        good = {'category': '상식', 'subCategory': '과학', 'question': '물이 얼면 무엇이 될까요?',
                'options': ['얼음', '수증기', '구름', '이슬'], 'answer': '얼음',
                'explanation': '물은 0도에서 얼어 얼음이 된다.', 'template': '물이 얼면 {X}이 된다.', 'tier': 1}
        return [good,
                dict(good, question='목성은?', answer='목성', options=['목성', '화성', '금성', '토성']),
                dict(good, question='물이 얼면 무엇이 되나요?')]   # 정답이 겹친다

    def fake_easy(batch):
        # 마지막 오답을 고른다 · q-30004만 정답을 «잘못» 돌려준다(받지 않아야 한다)
        return {s['id']: {'id': s['id'], 'easy': s['answer'] if s['id'] == 'q-30004'
                          else [o for o in s['options'] if o != s['answer']][-1]} for s in batch}

    global CALLS_PER_RUN, BATCH, GEN_FILE, EASY_BATCH
    CALLS_PER_RUN, BATCH, EASY_BATCH = 3, 2000, 2000
    GEN_FILE = os.path.join(HERE, '__selftest_none__.json')
    items, summary, gen = build(fake_ask, ask_grades=fake_grades, ask_new=fake_new, ask_easy=fake_easy)
    by_id = {it['id']: it for it in items}
    # 🔑 새 초등 문항 — 틀 그대로 OX가 되고, 이미 있는 정답·겹치는 정답은 버린다
    assert [g['answer'] for g in gen] == ['얼음'], gen
    ice = by_id[gen[0]['id']]
    assert (ice['grade'], ice['tier'], ice['ox'][0]['text']) == ('elem', 1, '물이 얼면 얼음이 된다.'), ice
    jupiter = by_id['q-30002']
    print(json.dumps(jupiter['ox'], ensure_ascii=False))
    assert jupiter['ox'][0] == {'text': '태양계에서 가장 큰 행성은 목성이다.', 'answer': 'O'}, jupiter['ox']
    assert (jupiter['grade'], jupiter['tier'], jupiter['level']) == ('elem', 1, 'easy'), jupiter
    # 🔑 수준이 없는 변환(옛 형식·이상한 값) + 우리말 사전·맞춤법도 변환이 끝난 뒤 남은 호출로 수준 매기기
    assert 'q-30002' not in asked and 'q-30004' in asked and 'sp-며칠' in asked
    assert (by_id['q-30004']['grade'], by_id['q-30004']['level']) == ('expert', 'hard')
    assert (by_id['sp-며칠']['grade'], by_id['sp-며칠']['level']) == ('expert', 'hard')
    assert by_id['q-30004']['ox'], '다시 매겨도 OX 문장은 그대로'
    assert 'oxSkip' in by_id['q-30067']
    assert by_id['sp-며칠']['ox'][0]['answer'] == 'O'
    # 🔑 쉬운 X — 고른 오답 문장 하나에만 표시 · 정답을 돌려주면 받지 않는다 · 짝 문항(틀 없음)은 묻지 않는다
    marked = [s for s in jupiter['ox'] if s.get('easy')]
    last_wrong = [o for o in jupiter['mc']['options'] if o != '목성'][-1]
    assert len(marked) == 1 and marked[0]['answer'] == 'X' and jupiter['oxEasy'] == last_wrong, jupiter
    assert last_wrong in marked[0]['text'], marked
    assert 'oxEasy' not in by_id['q-30004'] and not any(s.get('easy') for s in by_id['q-30004']['ox'])
    assert 'oxEasy' not in by_id['sp-며칠']
    assert 'oxEasy' not in by_id[gen[0]['id']], '오늘 새로 만든 문항은 내일 묻는다'
    assert all(it['credit'] == CREDIT for it in items if it['category'] == '우리말 사전')
    # 🔑 doc/11 — 부정 틀은 OX를 안 낸다 · 사전 뜻풀이 오답엔 뜻풀이가 붙는다(정답·관용구엔 없다)
    assert negative_template('{X}(은)는 세종대왕이 한글을 창제한 목적이 아니다.')
    assert not negative_template('{X}(은)는 아니다 싶은 말이다 하는 것이다.')
    assert not negative_template('태양계에서 가장 큰 행성은 {X}(이)다.')
    for it in items:
        why = it.get('oxWhy') or {}
        assert all(k in ((it.get('mc') or {}).get('options') or []) for k in why), it['id']
        assert (it.get('mc') or {}).get('answer') not in why, it['id']
        assert not why or it['id'].startswith('gen-def-'), it['id']
    print('요약', summary)
    print('✅ selftest 통과')


def main():
    args = sys.argv[1:]
    if '--selftest' in args:
        selftest()
        return 0
    use_ai = '--no-ai' not in args
    items, summary, gen = build(ox_template.ask, use_ai=use_ai, ask_grades=ox_template.ask_grades,
                                ask_new=ox_template.ask_new if GEN_CALLS_PER_RUN > 0 else None,
                                ask_easy=ox_template.ask_easy)
    if summary['generatedThisRun']:
        with io.open(GEN_FILE, 'w', encoding='utf-8', newline='\n') as f:
            f.write('{"version":1,"items":[\n' + ',\n'.join(
                json.dumps(g, ensure_ascii=False, separators=(',', ':')) for g in gen) + '\n]}\n')
        print('💾 %s 저장 (+%d)' % (os.path.basename(GEN_FILE), summary['generatedThisRun']))
    write(items)
    print('요약', json.dumps(summary, ensure_ascii=False),
          '· Gemini 호출 %d회 · 한도 대기 %d회 · 모델 %s'
          % (ox_template.Stats.calls, ox_template.Stats.quota_waits, ox_template.Stats.model))
    return 0


if __name__ == '__main__':
    sys.exit(main())
