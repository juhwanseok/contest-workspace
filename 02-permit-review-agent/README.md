# AI 안전작업허가 검토관

> 정비·화기작업 허가 신청을 법령·KOSHA GUIDE 근거로 검토하는 로컬 LLM 에이전트

| 항목 | 내용 |
|---|---|
| 대회 | 2026 제4회 경남 AI·SW 경진대회 · 대학부 지정과제 3-3 |
| 결과 | **대학부 입선** ((사)경남인공지능아이시티협회장상) |
| 기간 | 2026-09-29 ~ 10-06 |
| 형태 | 팀 신호처리연구실 — 석주환(대표) · 하형준 · 박강현 |
| 기술 | Python, Streamlit, Ollama(gemma4:31b), SQLite, YAML 규칙 엔진 |
| 원본 저장소 | [juhwanseok/permit-review-agent](https://github.com/juhwanseok/permit-review-agent) |
| 수상 소식 | [국립창원대학교 (2026-10-21)](https://www.changwon.ac.kr/ce/na/ntt/selectNttInfo.do?mi=6636&nttSn=1436170) |

## 문제
작업 허가 검토는 여러 법령과 지침을 함께 확인해야 해서 누락과 모순이 생기기 쉽습니다.

## 해결
**LLM은 계획·해석, 규칙은 판정, 사람은 서명**으로 역할을 나눴습니다. 신청 구조화, 14개 항목 판정, 대안과 증빙 제안, 서명·발행, 작업 감시까지 한 흐름으로 처리하며, LLM 없이도 규칙 기반으로 끝까지 동작합니다.

## 산출물
- [개발완료보고서](source/docs/submission/1_개발완료보고서.pdf) · [기술설명서](source/docs/submission/2_AI_Agent_기술설명서.pdf) · [발표자료](source/docs/submission/5_발표자료.pdf) · [시연영상](source/docs/submission/4_시연영상.mp4)
- [전체 소스](source/) · [실행 방법](source/README.md) · [한계와 근거](source/LIMITATIONS.md)
