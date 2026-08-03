# core/ — 원본 UI 배후 레이어

`screens/*.py` 가 공통으로 쓰는 상태·API 클라이언트·위젯 헬퍼. **원본 저장소
소스라 손대지 않는다** — 실 DB 연결은 `glue/` 가 런타임에 갈아끼운다
([../glue/README.md](../glue/README.md) 참고).

## 구조

| 파일 | 역할 |
|---|---|
| `api_client.py` | `http://127.0.0.1:8000` 에 2초 타임아웃으로 요청하고, 실패하면 `mock_data`로 폴백. `glue/bootstrap.py` 가 `sys.modules['core.api_client']` 를 통째로 바꿔치기하므로, `glue` 로 실행하면 이 파일은 로드는 되지만 실제로는 안 쓰인다. |
| `mock_data.py` | 서버/DB가 전혀 없을 때 쓰는 가짜 제품 4개·분석 1건. `glue` 없이 `python main.py` 로 그냥 실행하면 이 데이터가 보인다. |
| `state.py` | `AppState` 싱글턴(`state`). 로그인 여부, 토큰, 프로필, 현재 카테고리/정렬, 즐겨찾기 id 를 들고 있다. 화면 간 공유 상태는 전부 여기로 모인다. |
| `widgets.py` | `chip`, `card_frame`, `section_label`, `thumb_label`, `tag_label`, `chip_row` — 화면들이 재사용하는 작은 PySide6 위젯 팩토리 함수. |

## 필요한 것

- `PySide6` (루트 `requirements.txt`)
- 이 폴더만 따로 실행할 일은 없다 - 항상 `main.py`(mock) 또는 `glue/run.py`(실 DB) 를 통해 로드된다.

## 실 DB로 실행하려면

`python main.py` 로 직접 켜지 말고 [../glue/run.py](../glue/run.py) 를 쓴다.
`core/api_client.py` 는 그대로 두고 `glue`가 가로챈다.
