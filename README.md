# saved-posts-sorter

저장해 둔 게시물 목록을 지역 칸과 주제 칸으로 나누는 도구입니다. 서울은 구 단위(성동구, 마포구, 용산구), 서울 밖은 도시 이름(부산, 일산, 강릉), 해외는 도시 이름(도쿄, 홍콩)으로 나눕니다. 한 게시물은 여러 칸에 들어갈 수 있어서 용산구에 있는 카페 인테리어 글은 `용산구`, `카페·디저트`, `건축·공간` 세 칸에 모두 보입니다.

Claude Code 스킬로 쓸 수 있고, 파이썬 스크립트만 따로 돌려도 됩니다.

## 하지 않는 일

SNS에서 글을 가져오지 않고 SNS 계정에 아무것도 쓰지 않습니다. 입력은 이미 가지고 있는 JSON 파일이며 결과도 내 컴퓨터의 파일입니다. 수집 코드는 이 저장소에 없습니다.

## 필요한 것

- Python 3.10 이상. 표준 라이브러리만 씁니다.
- 설명글을 한 번 더 읽어 줄 언어 모델(선택). 없어도 규칙만으로 결과가 나오지만 틀리는 곳이 많습니다.

## 설치

스킬로 쓰려면 폴더를 통째로 `~/.claude/skills/saved-posts-sorter/`에 둡니다.

## 돌리는 법

예시 데이터는 모두 지어낸 것입니다.

```bash
python scripts/sortposts.py rules examples/sample_posts.json --config examples/config.json -o work/
python scripts/sortposts.py batches work/rules.json -o work/batches --size 150
# work/batches/*.jsonl 을 prompts/review.md 지시로 모델에게 읽히고 work/reviews/ 에 답을 저장
python scripts/sortposts.py merge work/rules.json work/reviews -o work/sorted.json
python scripts/sortposts.py report work/sorted.json -o out/ --title "저장한 게시물"
```

검토 단계를 건너뛰려면 `merge`에서 `work/reviews`를 빼면 됩니다.

결과 파일은 다섯 개입니다.

| 파일 | 내용 |
|---|---|
| `posts.csv` | 링크, 계정, 게시일, 요약, 지역, 주제, 기존 모음, 지역 근거 |
| `posts.json` | 같은 내용의 JSON |
| `counts.md` | 칸별 개수, 지역마다 많은 주제, 근거별 횟수 |
| `boxes.json` | 칸마다 링크 목록 |
| `browse.html` | 인터넷 없이 열리는 한 장짜리 화면. 칸 고르기, 검색, 보이는 링크 복사 |

## 지역은 어떻게 정하나

지역마다 근거를 남깁니다. 센 순서는 주소, 위치 태그, 위치 태그 좌표, 설명글 지명, 계정 이름, 해시태그, 추정입니다. 게시물에서 아무 지역도 못 찾았는데 예전에 지역 모음(예: 서울)에 넣어 둔 글이면 그 지역을 쓰고 근거를 `기존 모음`으로 적습니다. 모델이 "서울"이라고만 하거나 지역을 못 골랐는데 게시물에 주소나 위치 태그 이름이 있으면 그것을 씁니다. 좌표만으로는 되살리지 않습니다.

- 장소 글인데 어디인지 알 수 없으면 `지역 모름`에 둡니다. 가게 이름을 기억해서 채우지 않습니다.
- 모델이 붙인 지역은 근거로 든 글자가 게시물에 실제로 있어야 받습니다.
- "Seoul, South Korea"처럼 도시 이름만 있는 위치 태그는 좌표를 쓰지 않습니다. 시청 좌표라서 모두 중구가 되기 때문입니다.
- 설명글에 지명이 있으면 위치 태그의 좌표만 보고 정한 지역은 버립니다.
- 두 글자 이하의 지명("서울"은 빼고)은 낱말 첫머리나 시·도 이름 바로 뒤에서만 셉니다. 그러지 않으면 해운대구에서 대구가, 매일산책에서 일산이 잡힙니다.

## 고칠 곳

- 동네 이름, 지명처럼 보이지만 아닌 낱말, 같은 곳의 다른 표기(`aliases`): `data/regions.json`. 도시에 딸린 동네 이름과 다른 표기는 한 칸으로 접힙니다.
- 내 목록에만 나오는 지명은 저장소를 고치지 말고 설정 파일의 `places`에 적습니다. 예: `{"places": {"abroad": ["예시마을"], "aliases": {"예시 마을": "예시마을"}}}`. 여기 적은 이름은 모델의 답을 받을 때만 쓰고 규칙 검색에는 쓰지 않습니다.
- 주제와 낱말: `data/topics.json`
- 행정구역 경계: `scripts/build_geo.py`로 `data/geo/kr_districts.json`을 다시 만듭니다.

## 시험

```bash
python -m unittest discover -s tests
```

## 데이터 출처

`data/geo/kr_districts.json`은 KOSTAT 2018 시군구 경계를 간단히 한 것입니다. 2018년 경계라서 그 뒤에 바뀐 곳은 맞지 않을 수 있습니다.

- 원본 저장소: https://github.com/southkorea/southkorea-maps
- 파일: `kostat/2018/json/skorea-municipalities-2018-topo-simple.json`
- 받은 커밋: `fe65e05e549d04083e52f380a7e9166a8ea0a01e` (2026-12-06에 받음)
- 조건: 원본 README의 License 절에 "KOSTAT: Free to share or remix."라고 적혀 있습니다. 원본 루트에는 별도 LICENSE 파일이 없습니다.

## English

A Claude Code skill (and plain Python script) that sorts a JSON list of saved or bookmarked posts into region boxes (Seoul by district, elsewhere in Korea by city, abroad by city) and topic boxes, with one post allowed in many boxes. Every region keeps the evidence it came from, and a model-assigned region is rejected unless the words it quotes occur in the post. It does not scrape or write to any social network; you bring the JSON. The gazetteer and topic keywords are Korean-first. See `SKILL.md` for the input format.

## License

MIT. District boundaries follow the terms of their source, noted above.
