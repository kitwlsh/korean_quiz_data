# -*- coding: utf-8 -*-
"""①초성 · ②일반 문항 생성 → `choseong_2026.json` · `general_2026.json`

🔑 **사전에서 곧바로 생성된다.** 지문 로봇(③달인)을 거치지 않으므로 파이프라인이 다르고,
   그래서 파일도 따로 낸다(KDalin/doc/03 2026-09-17).
🔴 Gemini를 쓰지 않는다 — 국립국어원 API만 쓴다. 한도가 짜지 않고 결과가 흔들리지 않는다.

🔴 **방송 기출을 옮겨 적지 않는다** (CLAUDE.md 1번). 표제어 풀(`wordlist.py`)에서
   뜻풀이를 «조회»해 문항을 만든다.

사용:
  NIKL_API_KEY=... python kdalin/build_quiz.py
"""
import io
import re
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lexicon  # noqa: E402
import nikl  # noqa: E402
import robot_state  # noqa: E402
import wordlist  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_CHOSEONG = os.path.join(ROOT, 'choseong_2026.json')
OUT_GENERAL = os.path.join(ROOT, 'general_2026.json')

CHO_BASE = 0xAC00
CHO = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'

# 🔑 한 번에 새로 만들 개수. 쿼터(하루 50,000건)는 넉넉하지만 실행이 길어지면 실패 반경이 커진다.
# 🔑 평소엔 12개. 🔴 풀을 «몰아서» 채울 때만 환경변수로 올린다 —
#    평소에 크게 잡으면 실행이 길어지고 실패 반경이 커진다.
NEW_PER_RUN = int(os.environ.get('KDALIN_NEW_PER_RUN', '12'))
# 🔑 2026-12-03 400 → 1000 — ①초성 낱말 597개가 다 쌓이면 400을 넘는다.
#    ①②는 앱이 `@Upsert`로 한 줄씩 넣어 SQLite 변수 상한(999)과 무관하다(③달인과 다르다).
KEEP_ITEMS = 1000

# 🔑 한 번 실행에서 «시도»할 수 있는 최대 후보 수 = 목표 × 이 값. (2026-12-03)
#    실패한 후보는 `robot_state`가 30일 건너뛰므로 평소엔 거의 안 닿는다 — 실행 시간의 안전판이다.
MAX_TRIES_FACTOR = 4

QUESTION_BY_KIND = {
    'definition': '다음 뜻풀이에 해당하는 낱말은?',
    'idiom': '다음 뜻의 관용구는?',
    'proverb': '다음 뜻의 속담은?',
}


def choseong_of(word):
    """🔑 앱은 이 값을 «저장하지 않고» answer에서 유도한다 — 검사용으로만 쓴다."""
    out = []
    for ch in word:
        c = ord(ch)
        out.append(CHO[(c - CHO_BASE) // 588] if CHO_BASE <= c <= 0xD7A3 else ch)
    return ''.join(out)


def pick_balanced(entries, count):
    """🔑 **글자 수를 번갈아** 뽑는다. (2026-09-21 리서치 반영)

    🔴 전에는 목록 앞에서부터 잘랐다(`[:count]`). `WORDS`가 2글자부터 나열돼 있어
    **60문항이 쌓일 때까지 98%가 2글자**였다 — 3·4글자를 목록에 넣어 두고도 차례가 안 왔다.

    🔑 방송은 2~4글자가 고루 나오고 **중심이 3글자**다(KBS 클립 15개 실측).
    """
    by_len = {}
    for word, sense in entries:
        by_len.setdefault(len(word), []).append((word, sense))
    lengths = sorted(by_len)
    out = []
    while len(out) < count and any(by_len[n] for n in lengths):
        for n in lengths:
            if by_len[n]:
                out.append(by_len[n].pop(0))
                if len(out) >= count:
                    break
    return out


def load(path):
    if not os.path.exists(path):
        return {'version': 1, 'items': []}
    try:
        return json.load(io.open(path, encoding='utf-8'))
    except ValueError:
        return {'version': 1, 'items': []}


def save(path, items):
    with io.open(path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'version': 1, 'items': items[-KEEP_ITEMS:]}, f,
                  ensure_ascii=False, indent=2)
        f.write('\n')


# ── ① 초성 ──────────────────────────────────────────────────────────────────

def build_choseong(key, entries, pool, target, state):
    """🔴 4지선다의 보기는 **초성이 전부 같아야** 한다 — 앱의 `QuizValidation`이 막는다.

    🔑 초성이 같은 낱말을 넷 모으기는 어렵다. 못 모으면 **주관식**으로 낸다 —
    방송의 초성 문제도 주관식에 가깝고, 앱에서는 그게 「어려움」 난이도가 된다.
    """
    made = []
    by_cho = {}
    for w in pool:
        by_cho.setdefault(choseong_of(w), []).append(w)

    # 🔴 2026-12-03 — 목표 개수가 «만들어질» 때까지 다음 후보로 넘어간다(전에는 고른 만큼만 시도).
    for word, sense in entries[:target * MAX_TRIES_FACTOR]:
        if len(made) >= target:
            break
        # 🔑 sense가 None이면 로봇이 고른다(한계 안에서 가장 앞선 뜻).
        got = nikl.definition_of(key, word, sense, wordlist.HOMOGRAPH.get(word))
        if not got:
            print('  ↪ 사전에 없다(또는 지정한 뜻이 없다): %s' % word)
            robot_state.mark_failed(state, 'choseong', word)
            continue
        cho = choseong_of(word)
        same = [w for w in by_cho.get(cho, []) if w != word]
        choices = sorted([word] + same[:3]) if len(same) >= 3 else []
        made.append({
            'id': 'cho-%s' % word,
            'answer': word,
            'definition': got['definition'],       # 🔴 원문 그대로
            'link': got['link'],
            'pos': got['pos'],
            'choices': choices,
            'accepted': [],
            'level': 'normal',
        })
        print('  ✅ %-6s %-5s %s  뜻 %d자%s'
              % (word, cho, '4지선다' if choices else '주관식 ',
                 len(got['definition']), ' (뜻 %s번 지정)' % sense if sense else ''))
    return made


# ── ② 일반 ──────────────────────────────────────────────────────────────────

# 🔑 뜻풀이끼리 «가까운가»를 잴 때 빼는 말 — 어디에나 나와서 가깝다는 근거가 못 된다
OVERLAP_STOP = {'이르는', '뜻으로', '또는', '그런', '있는', '하는', '되는', '따위', '것을', '말로',
                '사람', '모양', '상태', '여러', '가지', '어떤', '모든', '비유적', '속되게', '이르는말'}
OVERLAP_PARTICLES = ('으로', '에서', '에게', '이나', '의', '를', '을', '이', '가', '은', '는', '에', '와', '과',
                     '로', '도')


def content_tokens(text):
    out = set()
    for raw in re.findall(r'[가-힣]{2,}', text or ''):
        t = raw
        for p in OVERLAP_PARTICLES:
            if t.endswith(p) and len(t) - len(p) >= 2:
                t = t[: -len(p)]
                break
        if t not in OVERLAP_STOP:
            out.add(t)
    return out


def definition_distractors(word, prompt, pool, info=None):
    """뜻풀이 문항의 오답 보기 3개.

    🔴 전에는 풀 앞에서 3개를 잘랐다(`[:3]`). 140문항 중 139문항의 오답이
    「마음·바람·사람」으로 같아 **보기만 보고 답이 지워졌다** — K줄달음 OX에서는
    「이 셋은 늘 X」로 외워진다(2026-10-19 발견).

    🔑 **글자 수가 같은 낱말**에서 먼저 고른다 — 혼자 긴 보기가 답으로 보이지 않게.
    🔑 시드 = 낱말 → 다시 돌려도 같은 보기가 나온다(앱 캐시·커밋 diff가 흔들리지 않는다).
    🔴 제시문에 나오는 낱말은 보기로 쓰지 않는다 — 뜻풀이 속 낱말이 보기에 있으면 헷갈린다.

    🔑 2026-12-04 «보기 수준» 손질(사용자: 터무니없는 보기) — [info]가 있으면:
       ① **같은 종류**에서 고른다 — 사자성어는 사자성어끼리, 첩어(반짝반짝)는 첩어끼리,
          고유어 명사는 고유어 명사끼리(`lexicon.kind_of`). 전에는 「괄목상대 / 두근두근·반짝반짝·차곡차곡」.
       ② 그중 둘까지는 **뜻풀이가 가까운** 낱말 — 뜻을 알아야 가려진다.
       ③ 🔴 사전의 **비슷한말·동의어는 뺀다** — 「일석이조」에 「일거양득」이 나오면 정답이 둘이다.
    """
    rng = random.Random('gen-def-%s' % word)
    usable = sorted({w for w in pool if w != word and w not in prompt})
    if info:
        syn = info['syn']
        usable = [w for w in usable if w not in syn.get(word, ()) and word not in syn.get(w, ())
                  and frozenset((word, w)) not in wordlist.NOT_TOGETHER]
    same = [w for w in usable if len(w) == len(word)]
    picked = []
    if info:
        kind = info['kind'].get(word, '?')
        twin = [w for w in same if kind != '?' and info['kind'].get(w) == kind]
        mine = content_tokens(prompt)
        # 🔴 첩어(옥신각신·티격태격)는 뜻이 몰려 있어 «가까운» 것이 곧 «같은 뜻»이다 → 가까운 보기를 안 쓴다
        scored = [] if kind == '첩어' else sorted(
            ((len(mine & content_tokens(info['defs'].get(w))), w) for w in twin), reverse=True)
        # 🔑 가까운 것 최대 2개 — 셋 다 가까우면 «뜻이 겹치는» 위험이 커진다
        for sc in sorted({sc for sc, _ in scored if sc >= 1}, reverse=True):
            top = sorted(w for s2, w in scored if s2 == sc)
            rng.shuffle(top)
            picked += top[:2 - len(picked)]
            if len(picked) >= 2:
                break
        rest = [w for w in twin if w not in picked]
        rng.shuffle(rest)
        picked += rest[:3 - len(picked)]
    if len(picked) < 3:
        more = [w for w in same if w not in picked]
        rng.shuffle(more)
        picked += more[:3 - len(picked)]
    if len(picked) < 3:
        rest = [w for w in usable if w not in picked]
        rng.shuffle(rest)
        picked += rest[:3 - len(picked)]
    return picked


def word_info(key, cache, words, feeds):
    """보기 고르기에 쓸 낱말 정보 — 종류·비슷한말(사전, 캐시) + 뜻풀이(이미 만든 문항에서)."""
    kind, syn = {}, {}
    for w in words:
        facts = lexicon.word_facts(key, cache, w, wordlist.HOMOGRAPH.get(w))
        kind[w] = lexicon.kind_of(w, facts)
        syn[w] = (facts or {}).get('syn', [])
    defs = {}
    for items in feeds:
        for it in items:
            if it.get('kind', 'definition') == 'definition' and it.get('answer') and it.get('definition'):
                defs.setdefault(it['answer'], it['definition'])
    return {'kind': kind, 'syn': syn, 'defs': defs}


def refresh_definition_choices(items, pool, info=None):
    """이미 만든 뜻풀이 문항의 보기를 `definition_distractors`로 다시 고른다.

    🔑 사전 API를 다시 부르지 않는다 — 제시문은 그대로, 보기만 바뀐다. 같은 결과가 나오므로
    매번 돌려도 바뀌는 게 없다. 바꾼 개수를 돌려준다.
    """
    changed = 0
    for it in items:
        if it.get('kind') != 'definition':
            continue
        others = definition_distractors(it['answer'], it.get('prompt') or '', pool, info)
        if len(others) < 3:
            continue
        choices = sorted([it['answer']] + others)
        if choices != it.get('choices'):
            it['choices'] = choices
            changed += 1
    return changed


def repair_homographs(key, items, senses_by_word):
    """`wordlist.HOMOGRAPH`에 있는 낱말의 기존 문항을 «맞는 표제어»의 뜻풀이로 다시 받는다.

    🔑 링크(`word_no`)가 맞는 표제어를 가리키면 건드리지 않는다 — 고친 뒤로는 낱말마다 검색 1번뿐.
    🔴 다시 받은 뜻풀이에 정답이 그대로 들어 있으면(답이 보이면) 문항을 버린다.
    @return (남길 문항, 고친 수, 버린 수)
    """
    kept, fixed, dropped = [], 0, 0
    for it in items:
        word = it.get('answer')
        homograph = wordlist.HOMOGRAPH.get(word)
        if not homograph or it.get('kind', 'definition') != 'definition':
            kept.append(it)
            continue
        code = nikl.find(key, word, homograph)
        if not code or it.get('link') == nikl.WORD_URL % code:
            kept.append(it)
            continue
        sense = senses_by_word.get(word) if 'kind' not in it else 1
        got = nikl.definition_of(key, word, sense, homograph)
        if not got or word in got['definition']:
            dropped += 1
            print('  ✂️ %s — 맞는 뜻풀이를 못 받았거나 답이 보인다' % word)
            continue
        it['definition'] = got['definition']           # 🔴 원문 그대로
        it['link'] = got['link']
        if 'kind' in it:
            it['prompt'] = got['definition']
        else:
            it['pos'] = got['pos']
        kept.append(it)
        fixed += 1
        print('  🔧 %-4s → %s' % (word, got['definition'][:30]))
    return kept, fixed, dropped


def build_general_definitions(key, words, pool_defs, target, state, info=None):
    """뜻풀이 → 낱말. 🔴 제시문에 정답이 그대로 들어 있으면 답이 보인다 → 버린다.

    🔴 2026-12-03 — 목표 개수가 «만들어질» 때까지 다음 후보로 넘어간다. 실패는 `robot_state`에 남긴다.
    """
    made = []
    for word in words[:target * MAX_TRIES_FACTOR]:
        if len(made) >= target:
            break
        got = nikl.definition_of(key, word, 1, wordlist.HOMOGRAPH.get(word))
        if not got:
            print('  ↪ 사전에 없다: %s' % word)
            robot_state.mark_failed(state, 'general-def', word)
            continue
        prompt = got['definition']
        if word in prompt:
            print('  ↪ 제시문에 정답이 들어 있다: %s' % word)
            robot_state.mark_failed(state, 'general-def', word)
            continue
        others = definition_distractors(word, prompt, pool_defs, info)
        if len(others) < 3:
            robot_state.mark_failed(state, 'general-def', word)
            continue
        made.append({
            'id': 'gen-def-%s' % word,
            'kind': 'definition',
            'question': QUESTION_BY_KIND['definition'],
            'prompt': prompt,                       # 🔴 원문 그대로
            'answer': word,
            'choices': sorted([word] + others),
            'definition': prompt,
            'link': got['link'],
            'rule': '',
            'note': '',
            'level': 'normal',
        })
        print('  ✅ 뜻풀이 %-6s' % word)
    return made


def build_general_relations(key, heads, kind, rng, target, state):
    """🔑 관용구·속담은 **검색이 안 된다** — 표제어 상세의 `relation_info`에 있다.

    🔴 2026-12-03 — 전에는 남은 머리말 «앞 3개»만 시도했다. 그 셋이 늘 실패하면 뒤가 굶는다.
    """
    made = []
    skip_kind = 'idiom' if kind == '관용구' else 'proverb'
    for head in heads[:target * MAX_TRIES_FACTOR]:
        if len(made) >= target:
            break
        got, _ = nikl.relations(key, head, kind)
        usable = [r for r in got if r['definition'] and r['word']]
        if len(usable) < 4:
            print('  ↪ %s: %s가 %d개뿐' % (head, kind, len(usable)))
            robot_state.mark_failed(state, skip_kind, head)
            continue
        answer = usable[0]
        distractors = [r['word'] for r in usable[1:4]]
        # 🔴 뜻풀이에 정답 표현이 그대로 들어 있으면 답이 보인다
        if answer['word'] in answer['definition']:
            print('  ↪ %s: 뜻풀이에 정답 표현이 들어 있다' % head)
            robot_state.mark_failed(state, skip_kind, head)
            continue
        made.append({
            'id': 'gen-%s-%s' % ('idiom' if kind == '관용구' else 'proverb', head),
            'kind': 'idiom' if kind == '관용구' else 'proverb',
            'question': QUESTION_BY_KIND['idiom' if kind == '관용구' else 'proverb'],
            'prompt': answer['definition'],          # 🔴 원문 그대로
            'answer': answer['word'],
            'choices': sorted([answer['word']] + distractors),
            'definition': answer['definition'],
            'link': answer['link'],
            'rule': '',
            'note': '',
            'level': 'normal',
        })
        print('  ✅ %s %-4s → %s' % (kind, head, answer['word']))
    return made


def main():
    key = nikl.read_key()
    rng = random.Random(os.environ.get('KDALIN_SEED', ''))
    state = robot_state.load()

    all_entries = wordlist.entries()
    pool = [w for w, _ in all_entries]

    # ── ① 초성 ──
    senses_by_word = dict(all_entries)
    cho_feed = load(OUT_CHOSEONG)
    cho_feed['items'], cho_fixed, cho_dropped = repair_homographs(key, cho_feed['items'], senses_by_word)
    done_cho = {it['id'] for it in cho_feed['items']}
    remaining = [(w, s) for w, s in all_entries if 'cho-%s' % w not in done_cho
                 and not robot_state.is_skipped(state, 'choseong', w)]
    # 🔑 «전부» 글자 수 순서로 늘어놓고, 만들어진 개수가 NEW_PER_RUN이 될 때까지 앞에서부터 시도한다
    todo = pick_balanced(remaining, len(remaining))
    print('① 초성 — 후보 %d개 · 목표 %d개' % (len(todo), NEW_PER_RUN))
    cho_new = build_choseong(key, todo, pool, NEW_PER_RUN, state) if todo else []

    # ── ② 일반 ──
    gen_feed = load(OUT_GENERAL)
    gen_feed['items'], gen_fixed, gen_dropped = repair_homographs(key, gen_feed['items'], senses_by_word)
    done_gen = {it['id'] for it in gen_feed['items']}
    gen_new = []
    # 🔑 2026-12-04 — 보기를 같은 종류로 · 비슷한말 제외(lexicon). 사전 조회는 캐시(nikl_cache.json).
    cache = lexicon.load()
    info = word_info(key, cache, pool, [gen_feed['items'], cho_feed['items'] + cho_new])
    refreshed = refresh_definition_choices(gen_feed['items'], pool, info) + gen_fixed + gen_dropped
    if refreshed:
        print('② 일반 — 기존 뜻풀이 보기 %d개 다시 고름' % refreshed)

    def_left = [(w, s) for w, s in all_entries if 'gen-def-%s' % w not in done_gen
                and not robot_state.is_skipped(state, 'general-def', w)]
    def_todo = [w for w, _ in pick_balanced(def_left, len(def_left))]
    if def_todo:
        print('② 일반 — 뜻풀이 후보 %d개 · 목표 %d개' % (len(def_todo), NEW_PER_RUN // 2))
        gen_new += build_general_definitions(key, def_todo, pool, NEW_PER_RUN // 2, state, info)

    for kind, prefix in (('관용구', 'idiom'), ('속담', 'proverb')):
        heads = [h for h in wordlist.RELATION_HEADS
                 if 'gen-%s-%s' % (prefix, h) not in done_gen
                 and not robot_state.is_skipped(state, prefix, h)]
        if heads:
            print('② 일반 — %s 후보 %d개 · 목표 %d개' % (kind, len(heads), NEW_PER_RUN // 4))
            gen_new += build_general_relations(key, heads, kind, rng, NEW_PER_RUN // 4, state)

    if cho_new or cho_fixed or cho_dropped:
        save(OUT_CHOSEONG, cho_feed['items'] + cho_new)
    if gen_new or refreshed:
        save(OUT_GENERAL, gen_feed['items'] + gen_new)
    robot_state.save(state)
    lexicon.save(cache)

    print('\n① 초성  새로 %2d개 · 전체 %d개' % (len(cho_new), len(cho_feed['items']) + len(cho_new)))
    print('② 일반  새로 %2d개 · 전체 %d개' % (len(gen_new), len(gen_feed['items']) + len(gen_new)))
    # 🔑 아무것도 못 만들어도 «실패»는 아니다 — 풀을 다 쓴 것일 수 있다.
    return 0


if __name__ == '__main__':
    sys.exit(main())
