---
name: saved-posts-sorter
description: Sort a JSON list of saved or bookmarked posts into region boxes (Seoul by district, elsewhere by city) and topic boxes, with one post allowed in many boxes and each region keeping the evidence it came from. Use for "organize my saved posts", "sort bookmarks by area", "저장한 게시물 정리", "저장 모음 지역별·주제별로 나눠줘", "맛집 저장한 것 구별로".
---

# Saved posts sorter

Turn a long, unsorted pile of saved posts into boxes you can actually use:
`성동구`, `마포구`, `부산`, `도쿄` on one axis, `맛집`, `건축·공간`, `웹디자인`, `AI` on the other.
A café interior in Yongsan lands in `용산구` + `카페·디저트` + `건축·공간`.

## What this skill does not do

It does not fetch anything from a social network and does not write anything back to one.
The input is a JSON file the user already has. Do not offer to scrape a service whose terms forbid it.

## Input

```json
{"posts": [{
  "id": "abc123",
  "url": "https://example.com/p/abc123/",
  "author": "handle", "author_name": "Display name",
  "posted_at": "2026-01-31",
  "caption": "full text of the post",
  "alt": "image description, optional",
  "location": {"name": "…", "address": "…", "city": "…", "lat": 37.5, "lng": 127.0},
  "extra_locations": ["names of per-slide location tags"],
  "tagged": ["tagged handles"],
  "collections": ["folders the user already filed it under"]
}]}
```

Only `id` (or `url`) and `caption` matter much. `examples/sample_posts.json` is a made-up example.

An optional config tells the sorter what the user's existing folders mean:

```json
{"collections": {"서울": {"region": "서울"}, "design": {"topics": ["그래픽·브랜딩"]}}}
```

## Steps

Keep the user's data and every output outside this skill's folder. Run the commands from a folder of your own and
give the script's full path.

1. **Rules.** `python scripts/sortposts.py rules posts.json --config config.json -o work/`
   Finds addresses, location tags, district polygons (for venue coordinates), neighborhood names and topic keywords.
2. **Batches.** `python scripts/sortposts.py batches work/rules.json -o work/batches --size 150`
3. **Review.** Rules alone mislabel often (a fish called 대구, a creator tagging their home city on a software post).
   Have a model read each batch with `prompts/review.md` and write one JSON line per post to
   `work/reviews/<same name>.jsonl`. With subagents, give each one or two batch files, and use a small model.
4. **Merge.** `python scripts/sortposts.py merge work/rules.json work/reviews -o work/sorted.json`
   A region from the model is kept only if its quoted words really occur in the post. Check the printed counts of
   rejected quotes and unreviewed posts; rerun missing batches.
5. **Report.** `python scripts/sortposts.py report work/sorted.json -o out/ --title "…"`
   Writes `posts.json`, `posts.csv`, `counts.md`, `boxes.json` (links per box) and `browse.html` (one offline page with filters).
6. **Check.** Take a handful of rows from the biggest district box and from `지역 모름` in `posts.json` and read them
   against the captions. Ask the user to open a few links themselves. Report the errors you saw, not only the counts.

## Rules that keep it honest

- Every region carries its evidence: `주소` > `위치 태그` > `위치 태그 좌표` > `설명글 지명` > `계정 이름` > `해시태그` > `추정`.
  One exception: when a post names no place at all but the user had filed it in a region folder, that region is used
  with the evidence `기존 모음`.
- If the post is about a place but nothing in it says where, the box is `지역 모름`. Do not fill it from memory of the venue.
- Seoul is split by district. Outside Seoul only the city or area name is used.
- Location tags are user input and are often wrong. When the caption names a place, a district guessed only from
  the tag's coordinates is dropped.

## Writing the boxes back

This skill does not write to any account, and neither should you on its behalf. Give the user the box names, the
counts and the link lists in `boxes.json`; they make folders and save posts by hand. Automated writes can break a
service's terms and get an account limited.

## Extending

- Neighborhood names: `data/regions.json`. Words that look like places but are not: its `false_friends`.
- Topics and their keywords: `data/topics.json`.
- District polygons: `scripts/build_geo.py` rebuilds `data/geo/kr_districts.json` from KOSTAT boundaries.
