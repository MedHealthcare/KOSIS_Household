# 가구당 의료비 지출 · KOSIS Household

가계동향조사 `DT_1L9U106`의 전국 1인 이상 가구 자료를 KOSIS 공식 API에서 수집하고 보건 소비지출을 분석합니다.

- [공식 통계표](https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1L9U106)
- [수집·배포 실행 결과](https://github.com/MedHealthcare/KOSIS_Household/actions)
- [대시보드 배포 주소](https://medhealthcare.github.io/KOSIS_Household/) — 최초 수집·Pages 배포 성공 후 이용 가능합니다.

## 수록기간과 수집 방식

수록정보 API(`method=getMeta&type=PRD&detail=Y`)에서 분기자료의 처음·마지막 시점을 읽고 전 기간을 연도별로 나누어 수집합니다. 마지막 100개 시점처럼 고정된 개수로 기간을 자르지 않습니다. 수집 후 실제 수록기간, 관측값 수, 조회 시각은 `data/metadata.json`에 기록됩니다. 이 저장소의 계산 대상은 분기자료입니다. 같은 통계표의 다른 주기나 구분류 통계표는 자동 연결하지 않습니다.

KOSIS 원응답의 `ITM_ID/ITM_NM`은 가구유형, `C1`은 소비구간, `C2`는 가계수지 항목입니다. 원자료 열은 그대로 보존하고, 파생통계의 `item_id/item`에는 가계수지 항목인 C2를 사용합니다.

KOSIS의 분기 코드 `YYYYQQ`(예: `201901` = 2019년 1분기)를 사용합니다. 원응답은 `data/raw/quarterly-YYYY.json`으로 보존합니다. 각 항목·소비구간·가구유형·단위별로 시계열을 구분하고 상충하는 중복 관측값, 누락된 기간, 대표 보건 합계의 모호함을 검사합니다. 오류가 있으면 최신 결과를 배포하지 않습니다.

## 계산 결과

| 파일 | 내용 |
|---|---|
| `data/kosis_all_observations.csv` | 모든 항목·분류의 관측값과 원자료 단위 |
| `data/kosis_health_observations.csv` | 보건 합계 및 7개 세부 항목 |
| `data/derived_metrics.csv` | 시계열별 평균·중앙값·최솟값·최댓값·표준편차·변동계수·최신 증감률·연평균 증가율 |
| `data/quarterly_metrics.csv` | 각 분기의 전분기·전년 동분기 증감률 |
| `data/annual_summary.csv` | 연도별 월평균, 공표 분기 수, 완결 연도 여부 |
| `data/health_burden.csv` | 보건지출의 소비지출·가계지출·소득·처분가능소득 대비 비중, 가구원수 환산 |

보건 전체·의약품·의료용 소모품·보건의료용품 및 기구·외래의료서비스·치과서비스·기타의료서비스·입원서비스를 명시적으로 구분합니다. 전체가구와 전체 소비구간의 보건 합계만 대표 지표로 사용합니다. 이름순으로 첫 관측값을 선택하지 않습니다. 차트는 외부 CDN에 의존하지 않습니다.

## 산식과 해석

- 전년 동분기 증감률 = `(해당 분기 / 4개 분기 전 - 1) × 100`.
- 완결 연도 월평균 = 1~4분기 모두 수치가 있을 때의 단순평균. KOSIS 공식 연간 추정치와 다를 수 있는 가공값입니다. 미완결 연도는 공표된 분기의 평균으로 별도 표시합니다.
- CAGR = `(마지막 완결 연도 평균 / 첫 완결 연도 평균)^(1/연도 차이) - 1`. 비교 연도는 결과 파일에 명시합니다.
- 지출비중 = 같은 분류·같은 분기의 보건지출 / 분모 항목 × 100. 화폐 단위를 원으로 통일한 후 계산합니다.
- 세부 항목 증가 기여도(%p) = 해당 항목의 전년 동분기 금액 변화 / 전년 동분기 보건 합계 × 100.
- 가구원수 환산 금액은 평균 보건지출 / 평균 가구원수입니다. 개인별 의료비 평균은 아닙니다.
- 월평균 × 12는 연 환산 참고값입니다. 미완결 연도의 연간 실측 총액으로 해석하면 안 됩니다.
- 결측·공표 제외는 빈값으로 보존합니다. 분모가 0이면 비율을 계산하지 않습니다.
- 기간 평균·중앙값·변동계수는 분기 집계수치의 통계이며 개별 가구 분포의 통계가 아닙니다. 명목값의 증가에는 물가 영향도 포함됩니다. 소비구간은 소득분위가 아닙니다. 인과관계나 가구별 과부담 의료비 발생률은 이 표만으로 산출할 수 없습니다.

## API 키 설정

[조직 Actions secrets](https://github.com/organizations/MedHealthcare/settings/secrets/actions)에서 이름이 정확히 `KOSIS_API_KEY`인 secret을 만들고 접근 저장소에 `KOSIS_Household`를 포함합니다. 이미 키를 등록했다면 값을 다시 공유할 필요가 없습니다. 조직 Secrets와 Variables는 다릅니다. 키는 Secrets에 보관합니다.

워크플로는 키의 값이나 인증 URL을 저장·출력하지 않습니다. 성공한 수집 단계와 Actions 요약에 `API credential accepted: True`가 표시되어야 실제 사용 가능 여부가 확인됩니다. 단순히 secret이 등록돼 있다는 것만으로 유효한 키라고 판정하지 않습니다.

## Pages와 실행

1. [Settings → Pages](https://github.com/MedHealthcare/KOSIS_Household/settings/pages)에서 Source를 **GitHub Actions**로 선택합니다. 최초 Pages 활성화는 저장소 관리자가 해야 합니다.
2. `.github/workflows/kosis-data.yml`이 실제로 저장소에 있는지 확인합니다. 브라우저에서 폴더를 끌어 올리면 `.github`가 누락될 수 있으므로 파일 경로를 확인해야 합니다.
3. [Actions](https://github.com/MedHealthcare/KOSIS_Household/actions)에서 **Refresh KOSIS household health spending → Run workflow → main**을 실행합니다.
4. `collect` 성공은 키 사용·수집·계산·데이터 저장 완료를, `deploy` 성공은 Pages 게시 완료를 뜻합니다.

소스 변경 시·수동 실행 시·매월 28일 한국시간 오전 7시 30분에 갱신합니다. GitHub 예약 실행 시각은 지연될 수 있습니다. 수집 결과는 먼저 저장소에 커밋되고, Pages 배포가 별도 작업으로 이어집니다. Pages 설정에 오류가 있어도 이미 수집·저장된 데이터를 확인할 수 있습니다.

`403 Resource not accessible by integration`이 발생하면 KOSIS 키 문제가 아니라 GitHub 연결 앱의 저장소 접근을 확인해야 합니다. 조직에 앱을 설치하고 `KOSIS_Household`를 허용해야 합니다. `.github/workflows` 편집에는 GitHub의 Workflows 권한도 필요합니다. 앱의 설치 승인과 저장소 선택은 별도 절차입니다.

## 로컬 검증

```sh
python -m unittest discover -s tests -v
node --check docs/dashboard.js
```

테스트는 합성 수치만 사용합니다. 테스트 성공은 실제 KOSIS 키의 유효성이나 Pages 배포 성공을 뜻하지 않습니다. 실제 API 데이터는 성공한 Actions 실행으로 별도 확인합니다.

```sh
# KOSIS_API_KEY 환경변수를 안전하게 설정한 환경에서 실행
python scripts/update_data.py
# 이미 수집한 단일 원응답을 다시 계산할 때
python scripts/update_data.py --input data/raw/quarterly-2019.json --output-root /tmp/kosis-rebuild
```

## 공식 기술 문서

- [KOSIS 통계자료 API](https://kosis.kr/openapi/devGuide/devGuide_0201List.do)
- [KOSIS 수록정보·분기 코드](https://kosis.kr/openapi/devGuide/devGuide_060103List.do)
- [GitHub Apps 설치와 저장소 접근](https://docs.github.com/en/apps/using-github-apps/installing-a-github-app-from-a-third-party)
