# -*- coding: utf-8 -*-
"""③달인 도전 문항 생성 — `passages_2026.json` → `dalin_2026.json`

🔴 **`passages_2026.json`을 «읽기만» 한다.** 그 파일은 `update_passages.py`가 만들고
   KDailyUtil의 「빠른 독서 훈련」이 쓰고 있다 — 고치면 그쪽이 깨진다.
   (KDalin/CLAUDE.md · doc/05 §9-4)

🔑 **오류를 AI가 «지어내지» 않는다.** `confusables.PAIRS`에 있는 혼동쌍만 심는다.
   그래서 정답이 언제나 하나이고, 채점이 문자열 비교로 끝난다(doc/06 §1).

🔑 한 지문에서 **난이도별로 여러 벌**을 뽑는다 — 분량이 배로 는다(doc/08 §5-3).

사용:
  NIKL_API_KEY=... python kdalin/build_dalin.py
"""
import hashlib
import io
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import confusables  # noqa: E402
import lexicon  # noqa: E402
import nikl  # noqa: E402
import passage_source  # noqa: E402
import robot_state  # noqa: E402
import wordlist  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, 'passages_2026.json')      # 🔴 읽기 전용
OUT = os.path.join(ROOT, 'dalin_2026.json')

# 🔴 doc/08 §5-3 — 난이도는 「띄어쓰기 오류가 몇 곳인가」로 정한다. 객관적이다.
SPACING_ERRORS = {'easy': 3, 'normal': 5, 'hard': 8}
# 맞춤법 문항 수(지문에서 찾을 수 있는 만큼, 최대)
SPELLING_MAX = {'easy': 3, 'normal': 5, 'hard': 5}
# 보기 수 — hard는 헷갈리는 표기를 하나 더 붙인다
CHOICES = {'easy': 2, 'normal': 2, 'hard': 2}

# 🔑 앱이 한 번에 들고 있을 분량. 오래된 것부터 밀어낸다.
# 🔑 2026-10-26 120 → 300 (원본 100편 × 3수준). 120은 10-14에 차서 매일 6편씩 밀려났다 —
#    새로 설치한 사람은 최근 40편만 받았다. 1편 ≈ 5.5KB라 파일 ≈ 1.6MB.
#    🔴 상한을 없애지는 않는다 — 앱은 매일 파일을 «통째로» 받는다(GitHub 50MB 경고).
# 🔑 2026-12-03 300 → 900 (원본 300편 × 3수준). 300은 11-25 전에 차서 매일 6문항씩 밀려났다.
#    파일 ≈ 5MB지만 raw.githubusercontent가 **gzip으로 보낸다**(실측 1.6MB → 89KB) → 하루 ≈ 270KB.
#    🔴 **999를 넘기지 마라** — 앱 `PassageDao.upsertFeed`가 피드의 «모든 지문 id»를
#    `DELETE … WHERE passageId IN (:ids)` 한 번에 넣는다. API 26~30 기기의 SQLite는
#    변수 상한이 **999개**라, 넘으면 이미 깔린 1.0~1.2 앱의 동기화가 그 기기에서 통째로 실패한다.
#    `validate_kdalin.py`가 990에서 막는다. 더 늘리려면 앱이 먼저 쪼개 넣어야 하고(1.3+),
#    옛 판 사용자가 다 떠날 때까지 기다려야 한다.
KEEP_ITEMS = 900

# 🔴 하루에 새로 «쓰게» 할 지문 수. 🔑 한 편이 난이도 3벌을 낳으므로 하루 6문항이 는다.
#    Gemini 한도가 짜서(기존 로봇 실측) 욕심내지 않는다.
NEW_PASSAGES_PER_RUN = 2

# ③ 어휘력 — 정답(뜻풀이에 «없는» 낱말)의 둘째 후보: 사전 뜻풀이에 흔히 나오는 명사.
# 🔑 첫째 후보는 같은 표제어의 «다른 뜻풀이» 속 명사다(build_vocab). 둘 다 «뜻풀이에 나올 법한» 말이라
#    뜻을 알아야 가려진다. 🔴 2026-12-04 전에는 고드름·쇠망치 같은 사물 12개였다 — 늘 혼자 튀었다.
VOCAB_COMMON = [
    '상태', '정도', '모양', '행동', '생각', '성질', '태도', '느낌', '기운', '현상',
    '방법', '과정', '결과', '형편', '처지', '범위', '수준', '시간', '장소', '물건',
    '소리', '기분', '사정', '차례', '무렵', '부분', '바탕', '근거', '까닭', '의견',
    '관계', '능력', '가치', '목적', '상황', '모습', '마음', '감정', '형태', '방향',
    '대상', '내용', '의미', '사실', '사물', '동작', '말씨', '버릇', '성격', '처음',
    '자리', '무리', '사이', '사회', '자연', '세상', '생활', '경험', '기억', '의지',
    '노력', '재주', '솜씨', '기술', '지식', '이치', '도리', '정성', '용기', '걱정',
    '모임', '집단', '규칙', '질서', '조건', '원인', '이유', '기준', '단계', '순서',
    '물체', '공간', '시기', '계절', '날씨', '바람', '언어', '문자', '표현', '대답',
    '몸짓', '얼굴', '눈길', '목소리', '마무리', '테두리', '울타리', '실마리', '언저리', '가장자리',
]
VOCAB_STOPWORDS = {
    '이나', '또는', '있는', '하는', '되는', '따위', '그것', '이것', '저것',
    '여러', '가지', '모든', '어떤', '대한', '위한', '통해', '아니', '아니하',
}
VOCAB_PARTICLES = ('으로서', '으로써', '에서의', '에게서', '으로', '이나', '에서', '에게',
                   '에는', '와의', '과의', '의', '를', '을', '이', '가', '은', '는',
                   '에', '와', '과', '로', '도', '만', '나')
VOCAB_VERBAL_ENDINGS = ('고', '며', '서', '게', '지', '다', '면', '니', '여', '어', '아',
                        '은', '는', '을', '던', '된', '한', '할', '될', '운', '울', '인', '일', '든',
                        '러', '려')
VOCAB_BAD_SUFFIXES = ('도록', '하게', '하여', '으며', '면서', '지만', '거나', '어서')
# 「물이」「말이」 = 한 글자 명사 + 이/가 (사전에 우연히 같은 꼴 표제어가 있어 명사로 통과했다)
VOCAB_ONE_CHAR_NOUNS = frozenset('물말돌산점일천길집땅몸눈손발등배코귀입뼈피살털꽃잎풀해달별불빛소개새쥐차옷밥떡술돈힘뜻때곳것수줄알씨쌀콩벼실끈칼활책글값')
# 동사 활용형인데 사전에 같은 꼴 명사가 있는 것(떡을 «치기» · «변치» 않는 · «보이»는)
VOCAB_NOT_NOUN = frozenset(['변치', '치기', '보이', '쓰기', '받기', '생기', '하기', '되기', '말이',
                            # 2026-12-07 전체 재생성에서 본 것 — 부사·활용형·명사+조사
                            '자꾸', '한데', '울리', '말리', '쌍이', '남이', '건너질러', '저절'])


def spacing_of(text):
    """공백을 뺀 글자열과 경계 배열. 🔴 「공백을 보면 직전 경계를 켠다」로 쓰면 한 칸 밀린다."""
    chars, gaps, pending = [], [], False
    for ch in text:
        if ch == ' ':
            pending = True
            continue
        if chars:
            gaps.append(pending)
        pending = False
        chars.append(ch)
    return ''.join(chars), gaps


def make_initial_spacing(answer_text, wrong_count, rng):
    """정답 경계에서 [wrong_count]곳을 뒤집어 «문제 시작 상태»를 만든다.

    🔑 붙임 오류(띄운 곳을 붙임)와 띄움 오류(붙은 곳을 띄움)를 **섞는다** —
    한쪽만 내면 「전부 붙이면 된다」는 요령이 생긴다.
    🔴 문장부호 뒤 경계는 건드리지 않는다 — 앱이 거기를 잠가 두므로(자동 띄어쓰기)
       뒤집어 봐야 사용자가 고칠 수 없다.
    """
    chars, answer = spacing_of(answer_text)
    punct = {i for i in range(len(answer)) if chars[i] in '.,?!;:'}
    open_gaps = [i for i, v in enumerate(answer) if v and i not in punct]
    closed_gaps = [i for i, v in enumerate(answer) if not v and i not in punct]
    if len(open_gaps) + len(closed_gaps) < wrong_count:
        return None

    want_join = min(len(open_gaps), (wrong_count + 1) // 2)
    want_split = wrong_count - want_join
    if want_split > len(closed_gaps):
        want_split = len(closed_gaps)
        want_join = min(len(open_gaps), wrong_count - want_split)
    if want_join + want_split != wrong_count:
        return None

    flipped = set(rng.sample(open_gaps, want_join)) | set(rng.sample(closed_gaps, want_split))
    return [(not v) if i in flipped else v for i, v in enumerate(answer)]


def definition_nouns(key, cache, text):
    """뜻풀이 속 **명사**만, 나온 순서대로. 🔑 사전에 «명사»로 실린 꼴만 쓴다(`lexicon.is_noun`).

    🔴 2026-12-04 전에는 글자 조각을 그대로 보기로 썼다 — 「못하고」「처지거」「하여야」「사용된다」.
       그 사이에 멀쩡한 명사(정답) 하나가 섞이니 **보기 꼴만 보고 답이 보였다.**
    """
    import re
    out = []
    for raw in re.findall(r'[가-힣]{2,}', text):
        if raw.endswith(VOCAB_BAD_SUFFIXES) or raw in VOCAB_STOPWORDS:
            continue
        cands = [raw] + [raw[: -len(s)] for s in VOCAB_PARTICLES
                         if raw.endswith(s) and len(raw) - len(s) >= 2]
        for c in cands:
            if c in VOCAB_STOPWORDS or c in out or len(c) > 5:
                continue
            # 🔴 조사를 안 뗀 꼴이 용언 어미로 끝나면 명사로 보지 않는다 —
            #    「하고」「하며」도 사전엔 명사 표제어가 있다(何故 등). 정밀도가 먼저다.
            if c == raw and raw.endswith(VOCAB_VERBAL_ENDINGS):
                continue
            # 🔴 「수와」「외의」 — 한 글자 명사+조사인데 사전에 같은 꼴의 드문 한자어가 있다
            if c == raw and len(raw) == 2 and raw[-1] in '와의에를을는은로도만':
                continue
            # 🔴 「물이」「돌이」 — 한 글자 명사+이/가. 「풀이」「길이」 같은 진짜 명사도 빠지지만 정밀도가 먼저다
            # (조사를 뗀 꼴에도 — 「산이나」 → 「산이」)
            if len(c) == 2 and c[1] in '이가' and c[0] in VOCAB_ONE_CHAR_NOUNS:
                continue
            if c in VOCAB_NOT_NOUN:
                continue
            if lexicon.is_noun(key, cache, c):
                out.append(c)
                break
    return out


# ③ 어휘력 «이웃 낱말» — 표제어 풀의 첫 뜻풀이 속 명사를 말뭉치로 쓴다.
# 🔑 너무 흔한 명사(여러 뜻풀이에 두루 나오는 「사람」「물건」)는 «이웃»의 근거도, 정답도 되지 못한다.
VOCAB_NEAR_DF_MAX = 12
VOCAB_NEAR_MIN_SCORE = 0.25
# 재는 말·세는 말 — 뜻풀이에 흔하지만 정답으로는 뜻과 상관없이 튄다
VOCAB_NEAR_SKIP = frozenset(['길이', '마리', '미터', '가로', '세로', '크기', '종류', '부분', '무게', '높이',
                             '넓이', '두께', '색깔', '모양', '정도', '센티미터', '킬로미터', '개체'])
_CORPUS = None


def _corpus(key, cache):
    """[(표제어, {명사})] + 명사별 등장 수. 처음 한 번은 사전을 훑는다(이후 nikl_cache.json)."""
    global _CORPUS
    if _CORPUS is not None:
        return _CORPUS
    rows = []
    for word, _sense in wordlist.entries():
        d = cache['defs'].get(word)
        if d is None:
            try:
                got, _ = nikl.senses(key, word, homograph=wordlist.HOMOGRAPH.get(word))
            except nikl.NiklError:
                continue                       # 🔴 기억하지 않는다
            d = got[0]['definition'] if got else ''
            cache['defs'][word] = d
        if d:
            rows.append((word, set(definition_nouns(key, cache, d))))
    df = {}
    for word, nouns in rows:
        for n in nouns | {word}:
            df[n] = df.get(n, 0) + 1
    _CORPUS = (rows, df)
    return _CORPUS


def near_answers(key, cache, headword, definition):
    """정답 후보 — 이 뜻풀이와 «핵심 명사»를 나눠 가진 이웃 낱말의 표제어·명사. 가까운 순.

    🔑 기준은 여전히 «이 뜻풀이에 글자 그대로 있느냐»라 정답은 하나다. 이웃에서 가져오는 건
       «그럴듯함»을 위해서다(방송 3단계도 뜻과 어울리지만 뜻풀이엔 없는 말을 낸다).
    """
    rows, df = _corpus(key, cache)
    mine = {n for n in definition_nouns(key, cache, definition)
            if df.get(n, 0) <= VOCAB_NEAR_DF_MAX and n not in VOCAB_COMMON}
    if not mine:
        return []
    heads = {w for w, _ in rows}
    idiom = len(headword) == 4 and (cache['word'].get(headword) or {}).get('type') == '한자어'
    score = {}
    for word, nouns in rows:
        if word == headword:
            continue
        # 🔑 드문 명사를 나눠 가질수록 가깝다 — 「음식」 하나 겹친 이웃(수제비 ↔ 두꺼비)보다
        #    「곡식」「절굿공이」를 겹친 이웃(절구 ↔ 맷돌)이 앞선다
        shared = sum(1.0 / df[m] for m in mine & nouns)
        if not shared:
            continue
        for n in nouns | {word}:
            if (n in mine or n in VOCAB_COMMON or n in VOCAB_NEAR_SKIP or n == headword
                    or not 2 <= len(n) <= 5 or df.get(n, 0) > VOCAB_NEAR_DF_MAX or n in definition):
                continue
            # 🔴 표제어 풀(사람이 고른 낱말)이 아니면 뜻풀이 «두 곳 이상»에 나온 명사만 —
            #    한 번만 나온 말은 「올린」「두기」「가배」 같은 드문 꼴이 섞인다(2026-12-07 실측)
            if n not in heads and df.get(n, 0) < 2:
                continue
            # 🔴 사자성어는 사자성어 표제어에만 — 「김치 → 횡설수설」은 혼자 튄다
            if len(n) == 4 and (cache['word'].get(n) or {}).get('type') == '한자어' and not idiom:
                continue
            score[n] = score.get(n, 0) + shared
    # 🔑 표제어 풀의 낱말을 먼저(절구 → 맷돌), 그다음 명사
    # 🔑 이웃이 약하면(드문 명사를 하나도 못 나눔) 쓰지 않는다 → 흔한 명사로 물러난다
    return sorted((n for n in score if score[n] >= VOCAB_NEAR_MIN_SCORE),
                  key=lambda n: (n not in heads, -score[n], n))


def build_vocab(key, headword, distractor_from=0, cache=None):
    """③ 어휘력 — 뜻풀이에 «있는» 명사 4개 + «없는» 명사 1개. 못 만들면 None.

    🔑 2026-12-04 «보기 수준» 손질 — 방송의 3단계는 「사전적 정의에 포함되지 않는 단어」를 고른다.
       정답(없는 말)이 **그럴듯해야** 문제가 된다. 전에는 고정 12개(고드름·쇠망치…)에서 골라
       360문항의 정답이 9개 낱말뿐이었고, 뜻과 동떨어져 바로 보였다.
       → 정답 후보 ① 같은 표제어의 **다른 뜻풀이**에 나오는 명사(«이 낱말 뜻에 나올 법한» 말)
                    ② 사전 뜻풀이에 흔한 명사(`VOCAB_COMMON`)
       🔑 정답이 둘이 될 수 없다 — 기준이 «뜻풀이에 글자 그대로 있느냐»라 객관적이다.
    """
    if cache is None:
        cache = lexicon.load()
    # 🔴 동음이의어는 뜻번호 표대로 — 안 넘기면 「세월」에 초승달 뜻풀이가 붙는다(2026-12-04 발견)
    got, link = nikl.senses(key, headword, homograph=wordlist.HOMOGRAPH.get(headword))
    if not got:
        return None
    definition = got[0]['definition']

    present = definition_nouns(key, cache, definition)
    if len(present) < 4:
        return None
    present = sorted(present, key=len, reverse=True)[:4]

    def absent(w):
        return (w not in definition and w != headword and headword not in w
                and not any(w in p or p in w for p in present))

    rng = random.Random('vocab|%s|%d' % (headword, distractor_from))
    lo, hi = min(map(len, present)), max(map(len, present))
    # 🔑 2026-12-07 첫째 후보: «이웃 낱말»에서 — 이 뜻풀이와 핵심 명사를 나눠 가진 낱말(절구 ↔ 맷돌)의
    #    표제어·뜻풀이 명사. 「절구 → 능력」처럼 추상어가 혼자 튀던 것을 «뜻을 알아야 가려지는» 말로.
    near_pool = [w for w in near_answers(key, cache, headword, definition) if absent(w)]
    near_pool = [w for w in near_pool if lo <= len(w) <= hi] or near_pool
    if near_pool:
        answer = rng.choice(near_pool[:3])
        return {
            'headword': headword,
            'definition': definition,       # 🔴 원문 그대로
            'link': link,
            'choices': sorted(present + [answer]),
            'answer': answer,
            'note': '',
        }
    # 🔑 정답은 «흔한 명사»에서만 고른다 — 다른 뜻풀이 속 명사를 그대로 쓰면 「수와」「됨됨」 같은
    #    드문 표제어가 끼어든다(2026-12-04 실측). 같은 표제어의 다른 뜻풀이에 나오는 흔한 명사를 먼저.
    other = ' '.join(s['definition'] for s in got[1:])
    common = [w for w in VOCAB_COMMON if absent(w)]
    rng.shuffle(common)
    near = [w for w in common if w in other]
    # 🔑 보기 길이가 혼자 튀지 않게 — 있는 말들의 길이 범위 안에서 고른다
    pool = [w for w in near + common if lo <= len(w) <= hi] or near + common
    answer = pool[0] if pool else None
    if answer is None:
        return None

    return {
        'headword': headword,
        'definition': definition,       # 🔴 원문 그대로
        'link': link,
        'choices': sorted(present + [answer]),
        'answer': answer,
        'note': '',
    }


def build_item(key, passage, level, rng, index, cache=None):
    """지문 한 편 + 난이도 하나 → 달인 문항 하나. 못 만들면 None."""
    text = ' '.join(passage['text'].split())          # 공백 정규화
    pairs = confusables.usable_pairs(text)[: SPELLING_MAX[level]]
    if len(pairs) < 2:
        return None, '혼동쌍이 %d개뿐' % len(pairs)

    initial = make_initial_spacing(text, SPACING_ERRORS[level], rng)
    if initial is None:
        return None, '띄어쓰기 오류 %d곳을 못 만듦' % SPACING_ERRORS[level]

    spelling = []
    for order, p in enumerate(pairs, start=1):
        got = nikl.definition_of(key, p['head'], p['sense'])
        if not got:
            # 🔴 뜻풀이가 없으면 «해설 없는 문항»이 된다 — 그 문항만 버린다.
            continue
        start = text.index(p['right'])
        spelling.append({
            'order': order,
            'span': [start, start + len(p['right'])],
            'right': p['right'],
            'wrong': p['wrong'],
            'choices': sorted([p['right'], p['wrong']][: CHOICES[level]]),
            'rule': p['rule'],
            'definition': got['definition'],          # 🔴 원문 그대로
            'link': got['link'],
            'note': '',
        })
    if len(spelling) < 2:
        return None, '뜻풀이를 못 구한 문항이 많아 %d개만 남음' % len(spelling)

    # order를 1..n으로 다시 매긴다(중간에 버린 것이 있을 수 있다)
    for i, sp in enumerate(spelling, start=1):
        sp['order'] = i

    item = {
        'id': 'dalin-%s-%s' % (passage['id'], level),
        # 🔴 **반드시 문자열로.** 원본(passages_2026.json)의 id는 대개 문자열이지만 숫자인 것이
        #    섞여 있다(20261003001). 앱은 String으로 읽어 **파일 전체를 버린다** — 2026-10-03부터
        #    ③달인이 111편 중 하나도 안 들어간 사고. 원본은 KDailyUtil 소유라 고치지 않고 여기서 맞춘다.
        'sourcePassageId': str(passage['id']),
        'level': level,
        'title': passage.get('title', ''),
        'answerText': text,
        'initialSpacing': initial,
        'spelling': spelling,
    }

    # ③ 어휘력 — 🔴 **후보를 여럿 시도한다.** 뜻풀이가 짧으면 보기 4개가 안 나온다
    #    (예: '며칠' = 「몇 날.」). 지문의 낱말 → 표제어 풀 순으로 훑는다.
    candidates = [sp['right'] for sp in spelling]
    # 🔑 풀을 지문마다 다른 자리부터 — 늘 맨 앞부터면 짧은 뜻풀이 낱말 다음엔 전부 「사람」이 된다
    words = [w for w in wordlist.WORDS if isinstance(w, str) and len(w) >= 2]
    start = int(hashlib.md5(str(passage['id']).encode('utf-8')).hexdigest(), 16) % len(words)
    candidates += (words[start:] + words[:start])[:40]
    vocab = None
    for offset, head in enumerate(candidates):
        vocab = build_vocab(key, head, distractor_from=(index * 3 + offset) % 12, cache=cache)
        if vocab is not None:
            break
    if vocab is not None:
        item['vocab'] = vocab
    return item, None


# 🔴 2026-12-04 전 어휘력의 정답 목록 — 이 중 하나가 정답이면 «옛 방식» 문항이다.
LEGACY_VOCAB_ANSWERS = {
    '고드름', '수레바퀴', '종이배', '쇠망치', '거미줄', '무쇠솥', '연필심', '장작불',
    '물레방아', '대나무', '보름달', '꽹과리',
}


def refresh_legacy_vocab(key, items, cache):
    """옛 어휘력 → 새 규칙. 표제어는 되도록 그대로 두고, 안 되면 그 문항의 맞춤법 낱말 → 표제어 풀.

    @return (다시 만든 수, 못 만들어 옛것을 둔 수)
    """
    fixed = kept = 0
    for it in items:
        v = it.get('vocab')
        if not v or v.get('answer') not in LEGACY_VOCAB_ANSWERS:
            continue
        heads = [v['headword']] + [sp['right'] for sp in it.get('spelling', [])]
        # 🔑 풀을 문항마다 다른 자리부터 훑는다 — 늘 맨 앞부터면 전부 같은 표제어(「사람」)가 된다
        words = [w for w in wordlist.WORDS if isinstance(w, str) and len(w) >= 2]
        seed = int(hashlib.md5(it['id'].encode('utf-8')).hexdigest(), 16)
        start = seed % len(words)
        heads += (words[start:] + words[:start])[:40]
        new = None
        for offset, head in enumerate(dict.fromkeys(heads)):
            new = build_vocab(key, head, distractor_from=(seed + offset) % 12, cache=cache)
            if new is not None:
                break
        if new is None:
            kept += 1
            continue
        it['vocab'] = new
        fixed += 1
    return fixed, kept


def generated_passages(rng, want, used_ids):
    """🔑 **낱말을 먼저 정하고 지문을 쓰게 한다.**

    🔴 기존 `passages_2026.json`에는 혼동쌍이 한 개도 안 나왔다(2026-09-18 실측) —
    그 파일은 읽기 훈련용 문학 지문이라 맞춤법 함정이 될 낱말이 애초에 안 쓰인다.
    """
    made = []
    pool = [p[0] for p in confusables.PAIRS]
    for i in range(want):
        words = rng.sample(pool, 5)
        theme = passage_source.THEMES[(len(used_ids) + i) % len(passage_source.THEMES)]
        text = passage_source.write_passage(words, theme)
        problems = passage_source.verify(text, words)
        if problems:
            print('  ↪ 지문 %d 버림: %s' % (i + 1, '; '.join(problems)[:120]))
            continue
        pid = 'gen-%s-%d' % (time.strftime('%Y%m%d'), i + 1)
        if pid in used_ids:
            continue
        made.append({'id': pid, 'title': theme, 'text': text})
        print('  ✍ 지문 %s (%d자) — %s' % (pid, len(text), ' · '.join(words)))
    return made


# 🔑 **Gemini 없이 파이프라인을 증명하는** 지문. `--selftest`로만 쓴다.
#    🔴 이것은 시드도 로봇 산출물도 아니다 — 오류 주입·뜻풀이 조회·어휘력 생성이
#    «끝에서 끝까지» 도는지 확인하는 용도다.
SELFTEST_PASSAGE = {
    'id': 'selftest-001',
    'title': '자체 시험',
    'text': (
        '며칠 동안 그는 밤새 뒤척였다. 왠지 마음이 무거웠다. '
        '창밖에는 나뭇잎이 바람에 흔들리고 있었다. '
        '그는 서류를 꼼꼼히 살폈지만 실수는 줄지 않았다. '
        '이번만큼은 반드시 끝내야 한다고 다짐했다.'
    ),
}


def main():
    key = nikl.read_key()
    selftest = '--selftest' in sys.argv
    if selftest:
        passages = [SELFTEST_PASSAGE]
        print('🧪 자체 시험 — Gemini 없이 파이프라인만 확인한다')
    else:
        passages = json.load(io.open(SOURCE, encoding='utf-8'))
        print('지문 %d편을 읽었다 (🔴 읽기 전용)' % len(passages))

    # 🔑 이미 만든 것은 다시 만들지 않는다 — 쿼터를 아끼고 결과가 흔들리지 않는다.
    existing = []
    if os.path.exists(OUT):
        try:
            existing = json.load(io.open(OUT, encoding='utf-8')).get('items', [])
        except ValueError:
            existing = []
    # 🔴 이미 만든 것도 고친다 — 숫자 sourcePassageId가 파일에 남아 있으면 앱이 통째로 버린다.
    for it in existing:
        it['sourcePassageId'] = str(it.get('sourcePassageId', ''))
    done = {it['id'] for it in existing}

    # 🔴 2026-12-03 — 이 파일은 300개 «창»이라 밀려난 지문은 `done`에서 빠진다.
    #    그러면 기존 지문(예: KDailyUtil 10-03 지문)을 다시 만들어 하루 몫을 차지한다.
    #    → 한 번 만든 기존 지문 id를 `robot_state`에 남기고 다시 쓰지 않는다.
    state = robot_state.load()
    state['dalinPassages'] += [str(it.get('sourcePassageId', '')) for it in existing
                               if it.get('sourcePassageId')
                               and not str(it['sourcePassageId']).startswith('gen-')]
    made_before = set(state['dalinPassages'])

    # 🔑 ① 기존 지문에서 혼동쌍이 나오는 것만 고른다 (API 0회 · 공짜)
    # 🔴 «이미 다 만든» 지문은 세지 않는다. 전에는 셌다 → 10-03 지문 하나가 하루 몫 2편 중
    #    1편을 매일 차지해 Gemini에는 1편만 시켰다(10-04~10-26 실제 생성이 설계의 절반).
    usable_existing = [p for p in passages
                       if len(confusables.usable_pairs(' '.join(p['text'].split()))) >= 2
                       and str(p['id']) not in made_before
                       and any('dalin-%s-%s' % (p['id'], lv) not in done
                               for lv in ('easy', 'normal', 'hard'))]
    print('기존 지문 중 쓸 수 있는 것: %d편' % len(usable_existing))

    # 🔑 ② 모자라면 «낱말을 주고» 새로 쓰게 한다
    source = list(usable_existing)
    if not selftest and len(source) < NEW_PASSAGES_PER_RUN:
        rng_gen = random.Random(time.strftime('%Y%m%d'))
        source += generated_passages(rng_gen, NEW_PASSAGES_PER_RUN - len(source), done)

    # 🔑 2026-12-04 — 옛 어휘력(정답이 고드름·쇠망치 같은 고정 사물)을 새 규칙으로 다시 만든다.
    #    지문·맞춤법·띄어쓰기는 그대로, `vocab`만. 한 번 고치면 정답이 옛 목록에서 벗어나 다시 안 돈다.
    cache = lexicon.load()
    revoc, revoc_kept = refresh_legacy_vocab(key, existing, cache)
    if revoc or revoc_kept:
        print('③ 어휘력 다시 만듦 %d개 · 못 만들어 옛것 유지 %d개' % (revoc, revoc_kept))

    made, skipped = [], []
    for index, passage in enumerate(source):
        for level in ('easy', 'normal', 'hard'):
            item_id = 'dalin-%s-%s' % (passage['id'], level)
            if item_id in done:
                continue
            rng = random.Random('%s|%s' % (passage['id'], level))   # 🔑 결정적
            item, why = build_item(key, passage, level, rng, index, cache)
            if item is None:
                skipped.append('%s: %s' % (item_id, why))
                continue
            made.append(item)
            print('  ✅ %-34s 맞춤법 %d · 띄어쓰기 오류 %d · 어휘력 %s'
                  % (item_id, len(item['spelling']), SPACING_ERRORS[level],
                     '있음' if 'vocab' in item else '없음'))

    items = (existing + made)[-KEEP_ITEMS:]
    if not selftest:
        state['dalinPassages'] += [str(it['sourcePassageId']) for it in made
                                   if not str(it['sourcePassageId']).startswith('gen-')]
        robot_state.save(state)
        lexicon.save(cache)
    if not items:
        print('🔴 만들어진 문항이 없다 — 파일을 쓰지 않는다')
        for s in skipped[:10]:
            print('   -', s)
        return 1

    with io.open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'version': 1, 'items': items}, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print('\n새로 %d개 · 전체 %d개 → %s' % (len(made), len(items), OUT))
    if skipped:
        print('건너뛴 것 %d개 (처음 5개):' % len(skipped))
        for s in skipped[:5]:
            print('   -', s)
    return 0


if __name__ == '__main__':
    sys.exit(main())
