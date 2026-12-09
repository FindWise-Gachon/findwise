# data/samples

공유 가능한 작은 합성 예제만 추가합니다. 실제 원자료·정답·비밀키는 포함하지 않습니다.

## 무전 시험지

| 파일 | 종류 | 문항 | 용도 |
| --- | --- | --- | --- |
| `radio-test-set.json` | 개발용 | 30 | 기본 유형, 부정문, 복수 문장 등 첫 시험지 |
| `radio-test-set-dev-ext.json` | 개발용 확장 | 30 | 철회·정정, 모호한 위치(규칙을 고치며 만든 사례)와 말 바꿔 말하기·이벤트 아닌 말(AI 보조 비교용) |
| `radio-test-set-dev-rules.json` | 개발용 규칙 개선 | 17 | 부정("아니라/아니고"), 수색 완료 부정, 이미 해소된 위험, 끊긴 말, 위치 없이 먼저 나온 미발견 문장(규칙 개선 사례) |
| `radio-test-set-dev-stt.json` | 개발용 STT 측정 | 14 | 2026-12-07 녹음 n01~n10(잡음·다른 화자·말투)의 변환 결과 10문항과 위치 없이 이어진 진입 불가·위험 문장 4문항. 이미 결과를 본 문장이라 최종 평가에는 쓰지 않음. y004는 "하프도마르"(STT 오인식)로 규칙이 읽지 못하는 알려진 한계 |
| `radio-test-set-final.json` | 최종용 | 40 | 점수를 보고할 때 한 번 재는 시험지 |
| `radio-gazetteer-example.json` | 구역명 사전(합성) | - | 시험지 위치 확정 시험용. 요세미티 격자 안의 임의 좌표이며 실제 지명의 위치가 아님 |
| `radio-gazetteer-bukhansan.json` | 구역명 사전(북한산, 개발용) | 19곳 | 지도 서비스에서 확인한 대략 좌표(2026-12-05). 격자 `bukhansan---test-grid`(EPSG:5179)용이며 측량값이 아님. 사건 지역이 정해지면 주변 지명을 추가 |

- **개발용**은 규칙·프롬프트를 고치면서 자유롭게 씁니다.
- **최종용**은 고칠 때 문장을 보고 고치지 않습니다. 틀린 문항은 같은 유형의 새 문장을 개발용에 추가해서 고칩니다. 최종용을 고치면 SHA-256이 달라져 이전 점수와 비교할 수 없습니다.
- 최종용은 규칙·프롬프트를 확정한 뒤 한 번만 재고, 결과 JSON(`--out`)과 시험지·사전·프롬프트의 SHA-256을 함께 보관합니다.
- 개발용 `radio-test-set-dev-stt.json`의 문장은 실제 녹음을 변환한 결과이며 정답은 작성자 초안입니다. 녹음 원본(목소리)은 저장소에 두지 않고(`data/raw/`는 Git 제외), 아래 해시로 어떤 녹음에서 나온 글인지 대조합니다.
- 정답은 작성자가 정한 초안입니다. 팀이 검토한 뒤 확정합니다.
- `"no_coordinate": true`인 문항은 기준 지점이 불분명한 위치입니다. 구역명 사전을 주고 잴 때 어떤 이벤트에도 좌표가 확정되면 안 됩니다(비교 결과의 "잘못 확정한 좌표"가 0이어야 합니다).
- 취소·정정 문장의 정답은 이벤트 없음(`[]`)입니다. 어느 이벤트를 어떻게 고치는지 자동으로 알 수 없으므로 이벤트를 만들지 않고, 지휘관이 이전 이벤트를 거절한 뒤 다시 보고하게 합니다.

### 녹음 기록 (2026-12-07, Soniox `stt-async-v6`, 개인 Vercel 배포)

| 녹음 | 조건 | 오디오 SHA-256 |
| --- | --- | --- |
| n01 | 야외 바람 | `10a056af3dccdcf76fbacbd6100ad90f0eff69c3609586209b77c03ec3042942` |
| n02 | 걸으면서 | `440939e9926980ef316107bc8d17871983be3246bef1c3c0ba71d4fe2559af2f` |
| n03 | 옆에서 두 사람 대화 | `0affd1829cd6be3662a28e61510de31396afe4e88cc6220da72b87a3272e358b` |
| n04 | TV·음악 배경 | `e118fa668b067c8278a81252cdab6ded9f005b5260a5f7f4262ac4bd2536db5e` |
| n05 | 빠르게 | `91243e4577987fff962f14d072dce942948175b5198a1c6133a31e334598b02c` |
| n06 | 휴대폰 1m 거리, 작은 소리 | `27b71403663b36d43ed0453717d7d1646d854f3001edef076bb0c8a4c838fc8f` |
| n07 | 숨 찬 듯 끊어서(더듬기) | `b9947234954b944e3141fdacf44fddeb65cdc391ed283682f14fa5ee0316ed06` |
| n08 | 옆 사람 동시 발화 + 한글 숫자 | `5f65821418268716eb9d869d6eb7078d50067c1a5060465ee6767c9d93402e4a` |
| n09 | 부정 말투 | `f6e41fd2e7847d8417a1756fb97c24bab30e176ec3826f4cf36cc53d0301ec6c` |
| n10 | 취소 말투 | `90549a6b5951faf0b17bda2f9cd0f3a316f4f25bd0684d97c87b4d7c1b63ef4b` |
| long01 | 65초 이상 긴 녹음(성공) | `9dac7c5c966b7128be0113c44621a468a1933fd1ec2e8b74a951a4e192cc9bb7` |

서버 응답의 `audio_sha256`과 로컬 `sha256sum` 결과가 모두 일치함을 확인했습니다. 알려진 오류: n04에서 "하프돔"이 "하프도마르"로 인식됨.

### 측정 방법 (저장소 루트)

```bash
# 규칙만
PYTHONPATH=backend python -m app.radio.evaluate data/samples/radio-test-set.json --gazetteer data/samples/radio-gazetteer-example.json

# 개발용 STT 측정 시험지 (규칙만)
PYTHONPATH=backend python -m app.radio.evaluate data/samples/radio-test-set-dev-stt.json --gazetteer data/samples/radio-gazetteer-example.json

# 규칙 vs AI 보조 (OPENAI_API_KEY가 있으면 AI도 잰다. 시험지 문장이 OpenAI로 전송된다)
PYTHONPATH=backend python -m app.radio.compare data/samples/radio-test-set-final.json \
    --gazetteer data/samples/radio-gazetteer-example.json --out data/evaluation/final-YYYYMMDD.json

# 규칙만 재기
PYTHONPATH=backend python -m app.radio.compare data/samples/radio-test-set-final.json --no-llm
```

`data/evaluation/`의 결과 파일에는 개인정보가 없지만 측정 기록이므로 팀이 정한 문항·설정과 함께 보관합니다.
