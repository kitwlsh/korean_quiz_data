# -*- coding: utf-8 -*-
"""사전에서 받은 «낱말의 성질»을 기억한다 → `kdalin/nikl_cache.json`

🔑 2026-12-04 «보기 수준» 손질(사용자: 「터무니없는 보기가 있어 고르기 쉽다」).
   보기를 **같은 종류**로 맞추려면 낱말마다 품사·어종(한자어/고유어)·비슷한말이 필요하다.
   매일 다시 묻지 않게 여기에 남긴다(사전 정보는 거의 바뀌지 않는다).

   ① `noun`  — 낱말이 명사로 실려 있나 (③ 어휘력 보기에서 「못하고」「처지거」 같은 조각을 거른다)
   ② `word`  — {pos, type(한자어·고유어·혼종어·외래어), syn(비슷한말·동의어)}
   ③ `defs`  — 표제어 풀의 첫 뜻풀이(③ 어휘력 «이웃 낱말»을 찾는 말뭉치 · `build_dalin.near_answers`)
              (② 뜻풀이 보기를 같은 종류로 · 🔴 비슷한말은 «정답이 둘»이 되므로 보기에서 뺀다)

🔴 API 오류는 기억하지 않는다 — 잠깐 실패를 «명사 아님»으로 굳히면 영영 못 쓴다.
🔴 이 파일은 워크플로가 함께 커밋한다(`kdalin_daily.yml` 「결과 커밋」).
"""
import io
import json
import os
import re
import xml.etree.ElementTree as ET

import nikl

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'nikl_cache.json')

# 🔑 «정답이 둘»이 되는 관계만. 반대말·참고 어휘는 오히려 좋은 보기다.
SYNONYM_TYPES = ('비슷한말', '동의어')


def load():
    cache = {}
    if os.path.exists(PATH):
        try:
            cache = json.load(io.open(PATH, encoding='utf-8'))
        except ValueError:
            cache = {}
    cache.setdefault('noun', {})
    cache.setdefault('word', {})
    cache.setdefault('defs', {})
    return cache


def save(cache):
    out = {'noun': dict(sorted(cache['noun'].items())),
           'word': dict(sorted(cache['word'].items())),
           'defs': dict(sorted(cache.get('defs', {}).items()))}
    with io.open(PATH, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(out, f, ensure_ascii=False, indent=0, sort_keys=False)
        f.write('\n')


def clean_word(raw):
    """사전 표기(「일거-양득」「눈^코」「사과02」) → 맞춤 글자."""
    return re.sub(r'[\-\^\s0-9]', '', raw or '')


def is_noun(key, cache, token):
    """사전에 «명사»로 실린 표제어가 하나라도 있으면 True. 🔑 의존 명사·대명사는 빼고 명사만."""
    if token in cache['noun']:
        return cache['noun'][token]
    try:
        raw = nikl._get(nikl.SEARCH, {'key': key, 'q': token, 'req_type': 'json',
                                      'method': 'exact', 'num': 20})
    except nikl.NiklError:
        return False   # 🔴 통신 실패는 기억하지 않는다
    # 🔴 2026-12-09 — 사전에 «없는» 말은 search.do가 **빈 본문**을 준다(JSON 아님).
    #    전에는 이것도 «기억하지 않음»으로 넘겨서 매 실행 같은 조각(「처지거」 등)을 다시 물었다
    #    → 말뭉치 597개 뜻풀이를 훑는 데 Actions에서 1시간 넘게 걸렸고, 그 사이 다른 로봇이
    #    먼저 push해 12-08·12-09 커밋이 거부됐다. 빈 본문 = «명사 아님»으로 기억한다.
    if not raw.strip():
        cache['noun'][token] = False
        return False
    try:
        hit = json.loads(raw).get('channel', {}).get('item') or []
    except ValueError:
        return False   # 🔴 깨진 응답은 기억하지 않는다
    if isinstance(hit, dict):
        hit = [hit]
    ok = any((h.get('pos') or '').strip() == '명사' for h in hit)
    cache['noun'][token] = ok
    return ok


def word_facts(key, cache, word, homograph=None):
    """{pos, type, syn} — 못 받으면 None(기억하지 않는다)."""
    if word in cache['word']:
        return cache['word'][word]
    try:
        code = nikl.find(key, word, homograph)
        if not code:
            return None
        root = ET.fromstring(nikl._get(nikl.VIEW, {'key': key, 'method': 'target_code', 'q': code}))
    except (nikl.NiklError, ET.ParseError):
        return None
    syn = []
    for li in root.iter('lexical_info'):
        if (li.findtext('type') or '').strip() in SYNONYM_TYPES:
            w = clean_word(li.findtext('word'))
            if w and w != word and w not in syn:
                syn.append(w)
    facts = {
        'pos': (root.findtext('.//pos') or '').strip(),
        'type': (root.findtext('.//word_type') or '').strip(),
        'syn': syn,
    }
    cache['word'][word] = facts
    return facts


def is_reduplicated(word):
    """첩어 꼴(반짝반짝 · 옥신각신 · 우물쭈물)."""
    return len(word) == 4 and (word[:2] == word[2:] or word[1] == word[3])


def kind_of(word, facts):
    """보기를 맞출 «종류». 🔑 4글자에서 사자성어·첩어·고유어 명사가 섞이면 정답이 혼자 튄다."""
    # 🔴 「이심전심」도 2·4번째 글자가 같다 — 한자어(사자성어)는 첩어로 보지 않는다
    if is_reduplicated(word) and (not facts or facts.get('type') != '한자어'):
        return '첩어'
    if not facts:
        return '?'
    return '%s/%s' % (facts.get('pos') or '?', facts.get('type') or '?')
