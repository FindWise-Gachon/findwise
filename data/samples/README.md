# data/samples

공유 가능한 작은 합성 예제만 추가합니다. 실제 원자료·정답·비밀키는 포함하지 않습니다.

## 무전 시험지

| 파일 | 종류 | 문항 | 용도 |
| --- | --- | --- | --- |
| `radio-test-set.json` | 개발용 | 30 | 기본 유형, 부정문, 복수 문장 등 첫 시험지 |
| `radio-test-set-dev-ext.json` | 개발용 확장 | 30 | 철회·정정, 모호한 위치(규칙을 고치며 만든 사례)와 말 바꿔 말하기·이벤트 아닌 말(AI 보조 비교용) |
| `radio-test-set-final.json` | 최종용 | 40 | 점수를 보고할 때 한 번 재는 시험지 |
| `radio-gazetteer-example.json` | 구역명 사전(합성) | - | 시험지 위치 확정 시험용. 요세미티 격자 안의 임의 좌표이며 실제 지명의 위치가 아님 |
| `radio-gazetteer-bukhansan.json` | 구역명 사전(북한산, 개발용) | 19곳 | 지도 서비스에서 확인한 대략 좌표(2026-12-05). 격자 `bukhansan---test-grid`(EPSG:5179)용이며 측량값이 아님. 사건 지역이 정해지면 주변 지명을 추가 |

- **개발용**은 규칙·프롬프트를 고치면서 자유롭게 씁니다.
- **최종용**은 고칠 때 문장을 보고 고치지 않습니다. 틀린 문항은 같은 유형의 새 문장을 개발용에 추가해서 고칩니다. 최종용을 고치면 SHA-256이 달라져 이전 점수와 비교할 수 없습니다.
- 최종용은 규칙·프롬프트를 확정한 뒤 한 번만 재고, 결과 JSON(`--out`)과 시험지·사전·프롬프트의 SHA-256을 함께 보관합니다.
- 정답은 작성자가 정한 초안입니다. 팀이 검토한 뒤 확정합니다.
- `"no_coordinate": true`인 문항은 기준 지점이 불분명한 위치입니다. 구역명 사전을 주고 잴 때 어떤 이벤트에도 좌표가 확정되면 안 됩니다(비교 결과의 "잘못 확정한 좌표"가 0이어야 합니다).
- 취소·정정 문장의 정답은 이벤트 없음(`[]`)입니다. 어느 이벤트를 어떻게 고치는지 자동으로 알 수 없으므로 이벤트를 만들지 않고, 지휘관이 이전 이벤트를 거절한 뒤 다시 보고하게 합니다.

### 측정 방법 (저장소 루트)

```bash
# 규칙만
PYTHONPATH=backend python -m app.radio.evaluate data/samples/radio-test-set.json --gazetteer data/samples/radio-gazetteer-example.json

# 규칙 vs AI 보조 (OPENAI_API_KEY가 있으면 AI도 잰다. 시험지 문장이 OpenAI로 전송된다)
PYTHONPATH=backend python -m app.radio.compare data/samples/radio-test-set-final.json \
    --gazetteer data/samples/radio-gazetteer-example.json --out data/evaluation/final-YYYYMMDD.json

# 규칙만 재기
PYTHONPATH=backend python -m app.radio.compare data/samples/radio-test-set-final.json --no-llm
```

`data/evaluation/`의 결과 파일에는 개인정보가 없지만 측정 기록이므로 팀이 정한 문항·설정과 함께 보관합니다.
