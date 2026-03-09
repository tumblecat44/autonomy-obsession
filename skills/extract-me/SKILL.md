---
name: extract-me
description: "대화 기록에서 '나'의 생성 규칙을 추출하는 스킬. 1,196개 세션을 Python으로 정제 → Haiku 병렬 분석 → Opus 종합하여 10개 레이어별 판단 규칙집을 만든다. /extract-me, '나 추출', '규칙 추출', '판단 기준 분석', 'extract rules', 'extract me', 'analyze my patterns' 등으로 트리거. 대화 기록 분석, 패턴 추출, 자아 모델링, pretending 관련 요청에도 반드시 사용할 것."
user-invocable: true
classification: workflow
version: 1.0.0

evals:
  - name: phase1-clean
    prompt: evals/phase1-prompt.md
    expected: evals/phase1-expected.md
    criteria:
      - "analysis/cleaned/ 디렉토리가 생성되어야 한다"
      - "정제된 JSON 파일에 turns 배열이 있어야 한다"
      - "각 turn에 role 필드(user/assistant/tool_use/tool_result)가 있어야 한다"
      - "원본 대비 80% 이상 크기 감소해야 한다"
    timeout: 120000

  - name: phase2-batch
    prompt: evals/phase2-prompt.md
    expected: evals/phase2-expected.md
    criteria:
      - "analysis/batches.json이 생성되어야 한다"
      - "모든 bin의 total_kb가 400 이하여야 한다 (600KB 초과 분할 세션 제외)"
      - "모든 정제된 세션이 빠짐없이 bin에 포함되어야 한다"
    timeout: 60000

  - name: phase3-extract-sample
    prompt: evals/phase3-prompt.md
    expected: evals/phase3-expected.md
    criteria:
      - "추출된 moment에 layer, trigger, judgment, choice, evidence 필드가 있어야 한다"
      - "evidence에 실제 대화 인용이 포함되어야 한다"
      - "특성 묘사가 아닌 생성 규칙 형태여야 한다"
      - "counter_evidence가 가능한 경우 포함되어야 한다"
    timeout: 300000
---

# Extract Me — 대화 기록에서 "나"의 생성 함수 추출

## 철학

> 특성 목록(Table)이 아니라 생성 규칙(Function)을 추출한다.
> "미니멀 좋아함"이 아니라 "기본적으로 미니멀 선호. 단 반복 비용이 커지면 약간 복잡해도 자동화를 택함".
> 모든 규칙에는 반드시 반례(counter-example)가 있어야 한다.

상세 철학은 `PHILOSOPHY.md`를 참조.

---

## 파이프라인 개요

```
Phase 1: 정제 (Python, ~30초)
  history/index.json → 1,196 세션 JSONL
  → user/assistant 텍스트 + 도구 사용 내역만 추출
  → 379MB → 39MB (96.5% 노이즈 제거)
  → analysis/cleaned/ 에 정제된 파일 저장

Phase 2: 배치 (Python, ~5초)
  → 400KB 이하로 bin packing
  → ~115 bins 생성
  → analysis/batches.json 에 배치 매핑 저장

Phase 3: 추출 (Haiku 병렬, ~5분)
  → 각 bin → Haiku subagent
  → 10개 레이어별 판단 순간(moments) 추출
  → analysis/moments/ 에 bin별 결과 저장

Phase 4: 종합 (Opus, ~3분)
  → 전체 moments 통합
  → 중복 제거, 충돌 해결, 가치 위계 추론
  → analysis/rules.yaml (구조화된 규칙집)
  → analysis/pretend-as-me.md (시스템 프롬프트용)

Phase 5: 검증 (선택)
  → 처음 보는 상황 10개로 예측 테스트
  → 7/10 이상 일치 → 통과
```

---

## Phase 1: 정제 스크립트

`scripts/clean.py`를 실행한다.

이 스크립트는 각 JSONL 세션에서 다음만 추출한다:
- `type: "user"` → `message.content` 중 `type: "text"` 부분
- `type: "assistant"` → `message.content` 중 `type: "text"` 부분
- `type: "assistant"` → `message.content` 중 `type: "tool_use"` → 도구명 + 입력 요약
- `type: "user"` → `message.content` 중 `type: "tool_result"` → 결과 (2KB 제한)

출력: `analysis/cleaned/{project}/{session_id}.json`

```json
{
  "session_id": "abc123",
  "project": "portagain",
  "turns": [
    {"role": "user", "text": "우아한 방법으로 해줘"},
    {"role": "assistant", "text": "심볼릭 링크를 쓰겠습니다"},
    {"role": "assistant", "tool": "Bash", "input": {"command": "ln -s ..."}},
    {"role": "tool_result", "content": "링크 생성됨"},
    {"role": "user", "text": "좋아"}
  ]
}
```

---

## Phase 2: 배치

`scripts/batch.py`를 실행한다.

정제된 파일들을 400KB 이하 bin으로 묶는다 (first-fit decreasing bin packing).
600KB 초과 파일이 있으면 50턴 슬라이딩 윈도우로 분할한다.

출력: `analysis/batches.json`

```json
{
  "bins": [
    {
      "bin_id": 0,
      "sessions": ["portagain/abc123.json", "portagain/def456.json"],
      "total_kb": 380
    }
  ],
  "total_bins": 115,
  "strategy": "first-fit-decreasing, limit=400KB"
}
```

---

## Phase 3: Haiku 추출

각 bin에 대해 Haiku subagent를 생성한다. 병렬도는 10으로 시작하고, 실패 시 줄인다.

### Haiku 프롬프트

```
너는 대화 기록 분석가다. 아래 대화에서 "이 사람의 판단 방식"을 드러내는 순간들을 추출하라.

## 추출할 10개 레이어

0. 목표 함수: 이 사람이 궁극적으로 최적화하는 것
1. 금지 규칙: 절대 안 하는 선택
2. 트레이드오프 가중치: 두 가치가 충돌할 때 뭘 택하는지
3. 예외 조건: 평소 규칙을 깨는 상황
4. 불확실성 처리: 모를 때 어떻게 반응하는지
5. 상태 변화: 피곤/급할/자신있을 때 달라지는 판단
6. 감정 방향성: 뭘 불쾌해하고 뭘 통쾌해하는지
7. 실패 패턴/약점: 이 사람의 판단이 실패하는 순간
8. 자기 수정 루프: 틀렸을 때 어떻게 업데이트하는지
9. 서사적 자아: 자신을 어떤 사람으로 이해하는지

## 추출 포맷

각 발견에 대해:

```yaml
- layer: 0  # 레이어 번호
  trigger: "어떤 상황에서"
  judgment: "무엇을 기준으로 보고"
  choice: "대체로 뭘 고르고"
  exception: "언제 바꾸고"
  expression: "어떤 말투로 드러내는지"
  evidence: "실제 대화에서의 원문 인용"
  counter_evidence: "이 규칙이 깨진 순간 (없으면 null)"
```

## 중요 규칙

- "미니멀 좋아함" 같은 특성 묘사는 추출하지 마라. 생성 규칙만 추출하라.
- 반례(counter_evidence)가 있으면 반드시 포함하라. 반례가 규칙을 강하게 만든다.
- 도구 선택도 판단이다. 왜 그 도구를 골랐는지도 분석하라.
- 증거 없는 추론은 하지 마라. evidence 필드에 실제 인용이 있어야 한다.
- 하나도 못 찾겠으면 빈 배열을 반환하라. 억지로 만들지 마라.

## 대화 기록

{cleaned_conversation_data}
```

### 결과 저장

`analysis/moments/bin-{id}.yaml`

---

## Phase 4: Opus 종합

모든 moments를 모아서 Opus agent에게 넘긴다.

### Opus 프롬프트

```
아래는 1,196개 대화 세션에서 추출한 판단 순간들이다.
이것들을 종합하여 이 사람의 "생성 규칙집"을 만들어라.

## 종합 시 규칙

1. 중복 제거: 같은 규칙이 여러 번 나오면 하나로 합치고 evidence를 모아라
2. 충돌 해결: 모순되는 규칙이 있으면 "기본 규칙 + 예외 조건"으로 통합하라
3. 가치 위계 추론: 트레이드오프 데이터에서 가치의 우선순위를 추론하라
4. 빈도 가중: 많이 나타난 패턴에 더 높은 confidence를 부여하라
5. 반례 보존: counter_evidence는 규칙의 예외 조건으로 통합하라

## 출력 1: rules.yaml

```yaml
meta:
  total_sessions_analyzed: 1196
  total_moments_extracted: N
  generated_at: "YYYY-MM-DD"
  confidence_note: "빈도가 높을수록 confidence가 높다"

layers:
  - id: 0
    name: "목표 함수"
    rules:
      - id: "goal-001"
        rule: "생성 규칙 문장"
        confidence: high|medium|low
        frequency: N  # 이 규칙이 관찰된 횟수
        evidence:
          - "인용 1"
          - "인용 2"
        exceptions:
          - condition: "이런 상황에서는"
            behavior: "이렇게 바뀜"
            evidence: "인용"
```

## 출력 2: pretend-as-me.md

rules.yaml을 기반으로, AI 시스템 프롬프트에 바로 넣을 수 있는 형태로 변환하라.
포맷은 자연어 지시문. "이 사람은..." 이 아니라 "너는..." 형태로 쓴다.

```

---

## 진행 상태 관리

`analysis/progress.json`으로 상태를 추적한다.

```json
{
  "phase": 3,
  "phase_name": "extraction",
  "total_bins": 115,
  "completed_bins": [0, 1, 2, ...],
  "failed_bins": [],
  "started_at": "...",
  "last_updated": "..."
}
```

이 파일이 존재하면 중단된 지점부터 재개한다.
Phase 1-2는 멱등이므로 항상 재실행해도 안전하다.

---

## 실행 규칙 (필수)

**`/extract-me` 를 실행하면 Phase 1 → 2 → 3 → 4 를 논스톱으로 끝까지 완주한다. 중간에 멈추지 않는다.**

### 실행 흐름

```
1. Phase 1 실행: python3 skills/extract-me/scripts/clean.py
   → 완료 확인: analysis/cleaned/ 에 파일 존재
   → 즉시 Phase 2로

2. Phase 2 실행: python3 skills/extract-me/scripts/batch.py
   → 완료 확인: analysis/batches.json 존재
   → 즉시 Phase 3으로

3. Phase 3 실행: batches.json에서 전체 bin 목록을 읽고,
   10개씩 병렬로 Haiku subagent 생성.
   각 agent는 bin 내 세션 파일을 읽고 moments를 추출하여
   analysis/moments/bin-{NNN}.yaml 에 저장.
   progress.json 으로 진행 추적.
   전체 bin 완료될 때까지 반복.
   → 전체 bin 완료 확인
   → 즉시 Phase 4로

4. Phase 4 실행: analysis/moments/ 의 모든 yaml을 읽고,
   Opus agent에게 종합을 맡김.
   → analysis/rules.yaml 생성
   → analysis/pretend-as-me.md 생성
   → 완료 보고
```

### 중단/재개

- `progress.json`이 있으면 완료된 bin은 건너뛰고 남은 것만 처리한다.
- Phase 1-2는 멱등이므로 항상 재실행해도 안전하다.
- `/extract-me --status` 로 현재 진행 상태를 확인할 수 있다.

### 핵심 원칙

- **절대 사용자에게 "다음 Phase 실행할까요?" 묻지 않는다.** 그냥 한다.
- 각 Phase 완료 시 한 줄 상태만 출력하고 바로 다음으로 넘어간다.
- 에러 발생 시 해당 bin만 failed_bins에 기록하고 나머지를 계속 처리한다.
- 전체 완료 후에만 최종 결과를 보고한다.

---

## 파일 구조

```
analysis/
├── cleaned/          # Phase 1 출력 (정제된 대화)
│   ├── portagain/
│   ├── ai-native-life/
│   └── ...
├── batches.json      # Phase 2 출력 (배치 매핑)
├── moments/          # Phase 3 출력 (bin별 추출 결과)
│   ├── bin-000.yaml
│   ├── bin-001.yaml
│   └── ...
├── rules.yaml        # Phase 4 출력 (최종 규칙집)
├── pretend-as-me.md  # Phase 4 출력 (시스템 프롬프트용)
└── progress.json     # 진행 상태
```
