# KOSIS Household Health Spending

KOSIS 가계동향조사 통계표 `DT_1L9U106`의 분기별 가구당 월평균 가계수지 자료를 수집하고, 보건·의료 관련 관측값과 전체 표를 GitHub Pages 대시보드로 게시합니다.

- 대시보드: https://medhealthcare.github.io/KOSIS_Household/
- 공식 출처: [KOSIS 통계표 DT_1L9U106](https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1L9U106)
- 수록 주기: 분기
- 수집 항목: API가 반환하는 모든 항목 및 분류 차원. 원자료는 `data/kosis_raw.json`, 전체 CSV는 `data/kosis_all_observations.csv`, 보건·의료 관련 CSV는 `data/kosis_health_observations.csv`에 저장됩니다.

## 자동 갱신 및 키 설정

`.github/workflows/kosis-data.yml`은 저장소에 push되거나 수동 실행할 때 KOSIS 데이터를 조회하고 CSV/JSON과 대시보드를 갱신한 뒤 Pages에 게시합니다. 워크플로는 `KOSIS_API_KEY`라는 GitHub Actions secret을 사용합니다. 키 값은 소스 코드에 저장하지 않습니다.

조직 secret을 사용할 때는 GitHub의 **MedHealthcare 조직 → Settings → Secrets and variables → Actions**에서 secret 이름을 `KOSIS_API_KEY`로 지정하고, Repository access를 **All repositories**로 두거나 선택 목록에 `KOSIS_Household`를 포함해야 합니다. API 키는 로그에 출력하지 않습니다.

## GitHub Pages 최초 설정

저장소 **Settings → Pages → Build and deployment → Source**를 **GitHub Actions**로 설정해야 합니다. 그런 다음 **Actions → Refresh KOSIS household health spending → Run workflow**를 실행합니다. 배포가 성공하면 위 URL에서 확인할 수 있습니다. 조직 플랜/저장소 정책에 따라 Pages 설정 또는 Actions 실행이 제한되면 조직 소유자에게 해당 기능 허용을 요청해야 합니다.

## 해석 유의사항

- `06. 보건`은 소비지출의 한 항목입니다. 건강보험 급여와 비급여를 합친 환자당 총진료비와 동일한 지표가 아닙니다.
- 분기 수치의 전년 동분기 비교를 우선하고, 연간 값은 완결된 4개 분기 평균으로 계산해야 합니다.
- 이 저장소는 KOSIS가 반환한 단위를 포함한 원자료 차원을 보존합니다. 단위·분류명은 CSV의 `UNIT_NM`, `ITM_NM`, `C*_NM` 열에서 확인하세요.
