# docs/ — 제품·디자인 문서

코드가 아니라 기획/디자인 근거를 담은 마크다운. 구현하기 전에 "왜 이렇게
만들었는지" 확인할 곳.

환경 설정(DB·Chroma·Ollama)은 여기가 아니라 [../rag/.env.example](../rag/.env.example)
주석과 [../rag/README.md](../rag/README.md) 에 있다.

## 구조

| 파일 | 내용 |
|---|---|
| `PRODUCT.md` | 제품 정의 - 플랫폼(데스크톱 Qt, 모바일 비율 420×760), 타깃 사용자, 제품 목적, 포지셔닝. `<!-- impeccable:product-schema 1 -->` 마커가 있는 표준 스키마 문서. |
| `DESIGN.md` | 디자인 가이드 - 색상(`#3F6657` 그린 등)·폰트(고운바탕/IBM Plex Sans KR) 선택과 그 이유. `../resources/style.qss`와 `../web/design.html`이 이 값을 실제로 구현한 것. |

## 필요한 것

- 없음 - 순수 문서. 렌더링해서 보려면 아무 마크다운 뷰어나 사용.

## 참고

실제 값(색상 코드, 폰트 파일)의 원본은 `../resources/style.qss`이고, 이 문서는
그 값을 고른 *이유*를 설명한다. 스타일을 바꿀 때 이 문서도 같이 갱신해야
기록이 어긋나지 않는다.
