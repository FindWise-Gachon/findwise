# data/samples

공유 가능한 작은 예제를 추가합니다(합성 예제와, 공개 지명의 위치를 모은 구역명 사전). 실제 원자료·정답·비밀키는 포함하지 않습니다.

## 무전 시험지

| 파일 | 종류 | 문항 | 용도 |
| --- | --- | --- | --- |
| `radio-test-set.json` | 개발용 | 30 | 기본 유형, 부정문, 복수 문장 등 첫 시험지 |
| `radio-test-set-dev-ext.json` | 개발용 확장 | 30 | 철회·정정, 모호한 위치(규칙을 고치며 만든 사례)와 말 바꿔 말하기·이벤트 아닌 말(AI 보조 비교용) |
| `radio-test-set-dev-rules.json` | 개발용 규칙 개선 | 17 | 부정("아니라/아니고"), 수색 완료 부정, 이미 해소된 위험, 끊긴 말, 위치 없이 먼저 나온 미발견 문장(규칙 개선 사례) |
| `radio-test-set-dev-stt.json` | 개발용 STT 측정 | 14 | 2026-12-07 녹음 n01~n10(잡음·다른 화자·말투)의 변환 결과 10문항과 위치 없이 이어진 진입 불가·위험 문장 4문항. 이미 결과를 본 문장이라 최종 평가에는 쓰지 않음. y004는 "하프도마르"(STT 오인식)로 규칙이 읽지 못하는 알려진 한계 |
| `radio-test-set-final.json` | 최종용 | 60 | 점수를 보고할 때 한 번 재는 시험지 |
| `radio-gazetteer-example.json` | 구역명 사전(합성) | - | 시험지 위치 확정 시험용. 요세미티 격자 안의 임의 좌표이며 실제 지명의 위치가 아님 |
| `radio-gazetteer-bukhansan.json` | 구역명 사전(북한산, 개발용) | 19곳 | 지도 서비스에서 확인한 대략 좌표(2026-12-05). 격자 `bukhansan---test-grid`(EPSG:5179)용이며 측량값이 아님. 사건 지역이 정해지면 주변 지명을 추가 |
| `radio-gazetteer-yosar-2000-20003861.json` | 구역명 사전(요세미티 3번 사건, 평가용) | 13곳 | OpenStreetMap 지명의 실제 위경도(© OpenStreetMap contributors, 받은 날짜: 2026-12-10). 격자 YOSAR-2000-20003861(EPSG:32611)용이며 발견점 1km 이내 지명은 제외. SHA-256 `b5a31227f1e6d22eb79ba31f7f94794bf6d80c3a0d416f1805377dc2b08782a0` |
| `radio-gazetteer-seorak.json` | 구역명 사전(설악산, 시연용) | 15곳 | 인터넷 지도 서비스에서 확인한 대략 좌표(2026-12-12). 격자 `SEORAK-2023-0526-01`(EPSG:5179)용이며 측량값이 아님. 발견 장소(작은형제바위골, 발견점에서 약 450 m)는 평가 정답과 겹쳐 제외. "한계령삼거리"는 한계령으로 잡히므로 시나리오에 쓰지 않음. SHA-256(저장소 LF 기준) `695e35baba8d54465a4a95a0917b4b84723573582d0b84ed773cc05e7a77de96` |
| `radio-time-test-set.tsv` | 시간 측정 문항표 | 12 | 무전 평가 6(음성 vs 수동 위치 지정). 상대 위치 8, 위치 불명 4. SHA-256 `79cdfc313b7085ebdfad6a20844b7619174148eacbd6a89a9c8f3b8c8cf2d6ab` |
| `compute_location_error.py` | 계산 도구 | - | 목표 좌표와 위치 오차(m) 계산. SHA-256 `fd4e62483b7496a417b96df66e36428b7dafb9e9512686f818e91ba7303e9d42` |

- **개발용**은 규칙·프롬프트를 고치면서 자유롭게 씁니다.
- **최종용**은 고칠 때 문장을 보고 고치지 않습니다. 틀린 문항은 같은 유형의 새 문장을 개발용에 추가해서 고칩니다. 최종용을 고치면 SHA-256이 달라져 이전 점수와 비교할 수 없습니다.
- 최종용은 규칙·프롬프트를 확정한 뒤 한 번만 재고, 결과 JSON(`--out`)과 시험지·사전·프롬프트의 SHA-256을 함께 보관합니다.
- 개발용 `radio-test-set-dev-stt.json`의 문장은 실제 녹음을 변환한 결과이며 정답은 작성자 초안입니다. 녹음 원본(목소리)은 저장소에 두지 않고(`data/raw/`는 Git 제외), 아래 해시로 어떤 녹음에서 나온 글인지 대조합니다.
- 정답은 작성자가 정했고 팀원이 따로 쓰거나 검토한 문항은 없다(최종용 60문항 포함).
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
# 2·3회는 --out 끝의 -1을 -2, -3으로 바꾼다
PYTHONPATH=backend python -m app.radio.compare data/samples/radio-test-set-final.json \
    --gazetteer data/samples/radio-gazetteer-example.json --out data/evaluation/final-ai-YYYYMMDD-1.json

# 규칙만 재기
PYTHONPATH=backend python -m app.radio.compare data/samples/radio-test-set-final.json --gazetteer data/samples/radio-gazetteer-example.json --no-llm --out data/evaluation/final-rules-YYYYMMDD.json
```

`data/evaluation/`의 결과 파일에는 개인정보가 없지만 측정 기록이므로 팀이 정한 문항·설정과 함께 보관합니다.

## 요세미티 3번 사건 비교 평가 (case_eval)

팀원 산출물(사건 YOSAR-2000-20003861, 실행 edf12fc37fbda4c01257c5d6)의 확률 지도를 변환해 "모델만"과 "모델+무전"을 비교한다.
발견점 파일(`data/evaluation/find.json`)은 정답이라 Git에 올리지 않는다. 팀원 `ground_truth.json`의 발견점(lon, lat)과 위치 오차 41.348 m로 `{"lon":…, "lat":…, "unc_m":41.348}` 형식으로 만든다.

입력 SHA-256(실행 전 확인)

| 파일 | SHA-256 |
| --- | --- |
| probability_map.npz | `60ea1c24ec8e7d35636be22af10654ad2cdda0ee04fb75a05b650770e334faae` |
| grid.json | `a5c9f386d4e9cc25f05927baa0dd21fdcc840f340e53c6b4a886847a36ac89d4` |
| timeline-cells.json(변환 결과) | `4c3f4ff4f53ef654d8e777edf7d2567be9139e30d69ea9d972585ebd7cc0a646` |
| radio-gazetteer-yosar-2000-20003861.json | `b5a31227f1e6d22eb79ba31f7f94794bf6d80c3a0d416f1805377dc2b08782a0` |
| find.json | `d8b03d25b900b186ea23c34b66b3aea3ec19c099678bb7360b8e2f675aee1d8e` |

```bash
Z=팀원산출물폴더/cases/YOSAR-2000-20003861/edf12fc37fbda4c01257c5d6
PYTHONPATH=backend python -m app.radio.convert_abm_npz --npz $Z/probability_map.npz --grid $Z/grid.json \
    --out data/processed/yosar-20003861-timeline-cells.json \
    --sha256 npz=60ea1c24ec8e7d35636be22af10654ad2cdda0ee04fb75a05b650770e334faae \
    --sha256 grid=a5c9f386d4e9cc25f05927baa0dd21fdcc840f340e53c6b4a886847a36ac89d4
PYTHONPATH=backend python -m app.radio.case_eval --grid $Z/grid.json \
    --timeline data/processed/yosar-20003861-timeline-cells.json \
    --gazetteer data/samples/radio-gazetteer-yosar-2000-20003861.json --find data/evaluation/find.json \
    --find-hour 20 --first-hour 10 --interval-hours 2 --order greedy \
    --sha256 grid=a5c9f386d4e9cc25f05927baa0dd21fdcc840f340e53c6b4a886847a36ac89d4 \
    --sha256 timeline=4c3f4ff4f53ef654d8e777edf7d2567be9139e30d69ea9d972585ebd7cc0a646 \
    --out data/evaluation/yosar-20003861-final-greedy.json
```

무작위 기준선은 `--order greedy`를 `--order random --runs 20`으로, `--out`을 `data/evaluation/yosar-20003861-final-random20.json`으로 바꿔 같은 방식으로 돌린다.

가정(결과를 보기 전에 정함)
- 마지막 목격(IPP)을 0시간, 발견을 20시간, 수색 시작을 8시간으로 둔다(TotalTimeM=20, TotalSearc=12를 시간으로 해석한 가정).
- 무전 보고는 수색 시작 이후인 10, 12, 14, 16, 18시간에 "수색 완료, 이상 없음"으로 넣고, 이후 프레임에도 적용한다.
- 발견점(위치 오차 포함) 1km 이내 지명은 보고에서 제외한다.
- 음성 인식은 평가에서 제외하고 문장을 글자로 입력한다.

## 위치 지정 시간 비교: 음성 vs 수동 (무전 평가 6, 2026-12-12)

같은 보고의 위치를 정해 '승인 대기'에 올리기까지의 시간·조작 횟수를 음성(말하기 → 변환 → 올리기)과 수동(붙여넣기 → 지도에서 찍기 → 올리기)으로 비교했다. 승인 단계는 양쪽이 같아 재지 않았다.

- 기준: 시작 = 첫 조작(음성: 녹음 버튼, 수동: 입력칸 붙여넣기 시작), 끝 = 카드가 '승인 대기'에 뜨고 위치가 정해진 순간(위치 불명이면 승인 카드 `수정`에서 지도에 찍은 순간). 문장 읽는 시간·복사는 제외. 조작 횟수는 입력칸 클릭·붙여넣기·지도 클릭·`올리기` 클릭 등 클릭·키 입력 시작을 센다. 연습 2건 제외, 한 문항 1회, 180초 초과 시 중단.
- 방법: 요세미티 20km 데모 사건, 참가자 1명(개발자), 문항 12건(음성 1~6, 수동 7~12), 화면 녹화에서 초 단위로 읽음. 보고자·반경은 비우고 시각은 기본값. 측정 환경 `https://findwise-9ffbsfgae-findwise.vercel.app/`, 프론트 커밋 `d066d61`.
- 위치 오차: 목표(마지막 확인 위치 `37.7687, -119.5877`에서 문장의 방향·거리만큼 이동한 점)와 사람이 찍은 점의 거리. 실행: `python data/samples/compute_location_error.py error --last-seen 37.7687 -119.5877 --reported data/evaluation/reported.csv --tsv data/samples/radio-time-test-set.tsv`

| 지표 | 음성 | 수동 |
| --- | --- | --- |
| 총 시간 평균(초) | 11.7 | 9.7 |
| 상대 위치 4건 평균(초) | 10.0 | 11.0 |
| 위치 불명 2건 평균(초) | 15.0 | 7.0 |
| 조작 횟수 평균 | 3.0 (상대 위치 2, 위치 불명 5) | 5.0 |
| 위치 오차 평균(m) | 370.2 (위치 불명 2건만) | 339.8 (6건) |
| 위치 자동 해석 성공 | 4/6 | 해당 없음 |

- 해석: 상대 위치는 시간이 비슷하고 조작은 2회 대 5회로 음성이 적다. 위치 불명은 음성이 서버 해석에 실패해 수정 단계를 거치므로 더 느렸다(15초 대 7초). 음성이 전체 시간을 줄인다는 증거는 없다.
- 위치 오차는 음성의 상대 위치 4건을 재지 않아(서버가 규칙대로 계산) 두 평균을 직접 비교할 수 없다. 수동의 큰 오차(문항 10: 654 m, 12: 987 m)는 먼 거리를 눈대중으로 찍은 값이고, 음성의 위치 불명 6번(710 m)도 같은 경우다.
- 한계: 참가자 1명, 12건의 예비 측정이다. 숙련도가 높아 일반 사용자와 다를 수 있다. 통계 검정은 하지 않았다. 지명 문항은 이 사건용 사전이 없어 제외했다. 서버의 '북쪽'은 분석 격자 기준이라 진북과 약 1.5° 다르고, 사람이 방향을 눈대중으로 구분한 오차도 수동 오차에 섞여 있다. 수동 경로에서 카드의 위치가 텍스트 내용으로 보여, 오차는 최종 위치가 아니라 사람이 찍은 핀의 오차다.
- 결과 기록(Git 제외): 측정표 `무전_평가_6_….xlsx` SHA-256 `9a9bd3ea30fe66063d286f53e06a11545a5da67c984dface8e1ca4287b21f1c5`, `reported.csv` `05fda89c4bb15cdc8b83a6841125f82537ba1a7787c1e0a5b97edd8f20eda124`, 녹화 영상 `c9a7b98e4cb1fa9309db65a71cdc20596b559f333026a4ed48f1591d8b56c180`(영상은 저장소에 두지 않음).

## 최종 측정 결과 (2026-12-10)

최종 시험지 `radio-test-set-final.json` 60문항을 규칙 확정 뒤 1회(규칙만), AI 보조 3회 측정했다. 무전 반영 전후 비교(합성)는 아래에 따로 적는다. 측정 뒤 시험지와 규칙·프롬프트는 바꾸지 않았다.

- 코드 커밋: `f76bb6a`(브랜치 `feat/radio-eval-demo`)
- 시험지 SHA-256: `c7546bb12c81e04149fdec40af4714c5260b21b15c70a71972e7da357a416d75`(Windows 작업 파일, CRLF), 저장소(LF) 기준 `b726bfe285676266662cb09b3d61e995abcc8e6d44db23029bc4a74fa8faf432`
- 사전(radio-gazetteer-example.json): `ba4d83b2520097500b762f3ed1f90462e76563e3880931f9a4921887400c6e16`
- AI: `gpt-4o-mini`, 프롬프트 SHA-256 `a9133d7d070aedf0e9aa6189eeb4eb60047dea10f81c2efa70e74297741fc5fd`. 시험지 문장이 OpenAI로 전송됨

| 지표 | 규칙만 | 규칙+AI (3회) |
| --- | --- | --- |
| micro F1 | 84.7% | 95.0%, 95.0%, 95.0% |
| macro F1 | 80.5% | 92.8%, 92.8%, 93.0% |
| 유형이 모두 맞은 문항 | 47/60 | 55/60 |
| 유형·위치·강도 모두 맞음 | 35/60 | 37/60 |
| 위치 표현 정확도 | 24/36 | 27/48 |
| 확인 강도 정확도 | 17/18 | 17/22 |
| 기록만(이벤트 없음) 정확도 | 16/17 | 15/17 |
| 잘못 확정한 좌표 | 0 | 0 |

- AI가 고친 문항 f032, f033, f043. 망친 문항 f002("막힌 데 없이 지나갈 수 있습니다"를 진입 불가로 읽음).
- AI 호출 26회, 실패 0회, 형식 오류 0회. 응답 시간 평균 0.79~1.12초. 같은 입력에도 AI 결과가 조금씩 달랐다(진입 불가·위험 요소 오탐 수).
- 한계: 시험지는 규칙을 알고 작성했고 팀원이 따로 쓴 문항이 없어 점수가 높게 나올 수 있다. 음성 인식은 포함하지 않는다. 예시 사전에 시험지 지명이 들어 있어 위치 정확도는 "사전 조회가 되는지"를 보는 값이며 실제 지명 인식 성능이 아니다. 규칙+AI의 위치 분모(48)는 AI가 이벤트를 더 만들어 규칙만(36)과 직접 비교할 수 없다.

| 결과 파일(Git 제외) | SHA-256 |
| --- | --- |
| final-rules-20261210.json | `e6ca321c09d9fb09dcac4f8f75b1d27d954f64b3808e2cc92968ee542c0278e4` |
| final-ai-20261210-1.json | `31d27e480f4152f378148b4ba479111a2b856a338d8fbc9085eb0c707d4de5a2` |
| final-ai-20261210-2.json | `94e01b707863378bc8c3c906aa0241644849f982ecf7456cbccc26c93680b433` |
| final-ai-20261210-3.json | `465b37607665cc4610e2fed991b1885950b94947d404253e42fc1e143b2a878c` |

### 무전 반영 전후 비교 (합성 시나리오, 2026-12-11)

`PYTHONPATH=backend python -m app.radio.simulate`(기본 설정)을 1회 실행했다. 설정은 격자 200×200·셀 30 m, 사전 확률 격자 중심 가우시안 σ 600 m, 시행 1000회, 팀 8개, 수색 반경 300 m, 보고 강도 보통(실제 발견 확률 0.50), 위치 오차 0 m, 시드 2026이다. 코드 커밋은 `f76bb6a`다.

| 실험 1: 순차 수색 8단계 누적 발견율 | 8단계 |
| --- | --- |
| 미반영 | 9.4% |
| 단순 제외(수색한 영역을 통째로 지움) | 26.6% |
| 확률 보정(현재 규칙) | 29.8% |

확률 보정은 미반영보다 +20.4%p(95% 구간 +17.6 ~ +23.2), 단순 제외보다 +3.2%p(+0.4 ~ +6.0) 높았다.

| 실험 2: 같은 면적에서 실종자가 포함된 비율 | 상위 1% | 상위 5% | 상위 10% | 상위 20% | 평균 면적 비율 |
| --- | --- | --- | --- | --- | --- |
| 미반영 | 13.8% | 49.2% | 75.5% | 95.6% | 7.1% |
| 단순 제외 | 16.0% | 43.5% | 55.8% | 62.3% | 37.4% |
| 확률 보정(현재 규칙) | 16.0% | 52.3% | 76.7% | 95.6% | 6.8% |

수색 중 발견 274회는 제외하고 726회로 쟀다. 평균 면적 비율은 확률 보정이 미반영보다 0.32%p 낮았다(95% 구간 −0.46 ~ −0.17, 낮을수록 좋음).

한계: 지도가 정확하고 실종자가 지도 분포에서 나온다고 가정한 합성 시나리오라 현장 성능의 증거가 아니다. 흔적 발견(가우시안 이동)은 이 실험에서 재지 않았고 POD(꼼꼼히 0.8·보통 0.5·대충 0.3)와 흔적 파라미터는 임시 값이다.

### 요세미티 3번 사건 결과 (2026-12-10)

설정은 위 가정과 같고 결과를 보기 전에 정했다. 보고는 10·12·14·16·18시간, 발견 시점은 20시간이다. 아래는 20시간 시점의 변화이며, 변화 = "모델+무전" − "모델만"이다.

| 지표 | greedy 1회 | random 20회 (평균, 최소~최대) |
| --- | --- | --- |
| 평균 거리 변화(m) | +2.16 | +3.34 (−2.29 ~ +8.59) |
| 250 m 안 확률 질량 변화 | +0.0000 | +0.0000 |
| 500 m 안 확률 질량 변화 | +0.0000 | +0.0000 |
| 1000 m 안 확률 질량 변화 | +0.0001 | +0.0000 (최대 +0.0001) |

- 모델만 평균 거리는 4440.5 m이고 greedy로 반영하면 4442.7 m이다.
- greedy 보고 5건은 엘리너 호수, 엘리너 개울, 미겔 초원 소방도로, 키비 개울, 허클베리 트레일이다(반경 500·250·200·200·200 m).
- random 20회에서는 사전 13곳이 모두 한 번 이상 쓰였다.
- 입력 SHA-256: grid `a5c9f386d4e9…`, timeline `4c3f4ff4f53e…`, find `d8b03d25b900…`. 사전은 저장소(LF) 기준 `b5a31227…`, Windows 작업 파일(CRLF) 기준 `e1cfa457fe2d…`.
- 코드 커밋 `f76bb6a`.
- 결과 파일 SHA-256(실행 컴퓨터 기준, 소수 끝자리는 컴퓨터마다 다를 수 있음):

| 결과 파일(Git 제외) | SHA-256 |
| --- | --- |
| yosar-20003861-final-greedy.json | `545374e71a57f2679eb28bd73bb030781a1878ac2d2b1baebe415b5b085b6eaf` |
| yosar-20003861-final-random20.json | `6d25c399382bc617e9196f8f15cb1c13d48070458c5759478915ac812bf02c37` |

- 해석: 이 사건에서는 무전 반영으로 발견점까지의 평균 거리가 개선되지 않았다(+2~3 m, 무작위 순서에서는 −2.3~+8.6 m). 초기 확률이 넓게 퍼져 있고 발견점이 마지막 확인 위치에서 약 3.6 km 떨어져 있으며, "수색 완료, 이상 없음" 보고는 해당 구역 확률만 낮추기 때문이다. 파이프라인이 끝까지 동작함을 확인한 결과이며 성능 향상의 증거가 아니다. 발견점 파일은 정답이라 저장소에 포함하지 않는다. 모델만 값은 에이전트 500개 기준이라 0.002 단위로만 움직인다. 10시간 보고는 평균 거리를 약 10 m 줄였지만 18시간 이후 보고는 다시 늘렸다. 정식 실행 전에 같은 입력으로 시험 실행을 했고(`data/evaluation/trial/`), 정식 설정은 그 결과를 보고 바꾸지 않았다.