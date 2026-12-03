# word_editor 작업 규칙

## 메모리 규칙 (반드시 지킬 것)
- 목표: LibreOffice Writer보다 훨씬 적은 메모리. 같은 1.3MB 문서 기준 Writer ≈ 236MB, 이 편집기 ≈ 90MB.
- 상한: 편집기 프로세스 RSS 150MB 이하 (큰 문서 + 계산표를 연 상태 기준).
- pandas, numpy, matplotlib, openpyxl 같은 무거운 라이브러리 추가 금지. 차트는 PyQt 기본 QPainter로 그린다.
- 처음부터 필요하지 않은 기능은 지연 로딩: 모듈은 기능을 처음 열 때 함수 안에서 import (예: `mini_sheet`).
- 새 기능을 넣으면 RSS를 측정해서 PR 설명에 적는다 (`/proc/self/status`의 VmRSS).
