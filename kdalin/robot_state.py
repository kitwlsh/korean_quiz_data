# -*- coding: utf-8 -*-
"""K달인 로봇이 **실행 사이에 기억할 것** → `kdalin/robot_state.json`

🔴 2026-12-03 발견: ②일반이 11-25부터 **하루 1개**만 늘었다.
   `build_quiz.py`가 하루 몫을 «먼저 고르고» 만들었는데, 맨 앞에 **매번 실패하는 낱말**
   (뜻풀이에 정답이 든 보리·눈물·우산·다듬이 · 사전에 없는 들꽃밭)이 서 있어
   매일 같은 자리를 차지했다 → 남은 뜻풀이 135개가 차례를 못 받았다.

🔑 그래서 두 가지를 기억한다.
   ① `skip` — 실패한 후보와 날짜. **SKIP_DAYS일** 동안 건너뛴다.
      🔴 영구히 빼지 않는다 — 사전 API가 잠깐 오류를 내도 «없음»처럼 보인다(`nikl.find`).
   ② `dalinPassages` — 이미 ③달인 문항으로 만든 **기존 지문**(`passages_2026.json`) id.
      🔴 `dalin_2026.json`은 300개 창이라 밀려난 지문은 `done`에서 빠진다 →
      예전엔 다시 만들어 Gemini 몫을 차지했다(10-26 버그의 변형).

🔴 이 파일은 워크플로가 함께 커밋한다(`kdalin_daily.yml` 「결과 커밋」).
"""
import datetime
import io
import json
import os

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'robot_state.json')
SKIP_DAYS = 30


def today():
    return datetime.date.today().isoformat()


def load():
    state = {}
    if os.path.exists(PATH):
        try:
            state = json.load(io.open(PATH, encoding='utf-8'))
        except ValueError:
            state = {}
    state.setdefault('skip', {})
    state.setdefault('dalinPassages', [])
    return state


def save(state):
    # 🔑 정렬해서 쓴다 — 매일 커밋 diff가 «바뀐 것»만 보이게
    out = {
        'skip': {k: dict(sorted(v.items())) for k, v in sorted(state['skip'].items()) if v},
        'dalinPassages': sorted(set(state['dalinPassages'])),
    }
    with io.open(PATH, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
        f.write('\n')


def is_skipped(state, kind, name, now=None):
    """SKIP_DAYS일 안에 실패한 적이 있으면 True. 기한이 지난 것은 지운다(다시 시도)."""
    when = state['skip'].get(kind, {}).get(name)
    if not when:
        return False
    now = now or datetime.date.today()
    try:
        age = (now - datetime.date.fromisoformat(when)).days
    except ValueError:
        age = SKIP_DAYS
    if age >= SKIP_DAYS:
        del state['skip'][kind][name]
        return False
    return True


def mark_failed(state, kind, name):
    state['skip'].setdefault(kind, {})[name] = today()
