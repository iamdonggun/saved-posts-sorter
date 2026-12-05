#!/usr/bin/env python3
"""Sort a list of saved posts into region and topic boxes (multi-label).

Standard library only. This script never talks to any social network: it reads a
JSON file you prepared yourself and writes files next to it.

  python sortposts.py rules   posts.json -o work/           rule-based candidates
  python sortposts.py batches work/rules.json -o work/batches --size 200
  python sortposts.py merge   work/rules.json work/reviews/ -o work/sorted.json
  python sortposts.py report  work/sorted.json -o out/

Input format: see examples/sample_posts.json and SKILL.md.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
KST = timezone(timedelta(hours=9))

UNKNOWN = "지역 모름"
SEOUL_UNKNOWN = "서울(구 모름)"

# evidence, strongest first
EV_ADDRESS = "주소"
EV_TAG = "위치 태그"
EV_COORD = "위치 태그 좌표"
EV_TEXT = "설명글 지명"
EV_NAME = "계정 이름"
EV_HASH = "해시태그"
EV_GUESS = "추정"
EV_ORDER = [EV_ADDRESS, EV_TAG, EV_COORD, EV_TEXT, EV_NAME, EV_HASH, EV_GUESS]
STRONG = {EV_ADDRESS, EV_TAG, EV_COORD}

CITY_PREFIX = r"(서울|부산|대구|인천|대전|광주|울산)"
# start of a Korean word: not glued to a letter or number, unless that is a city or province name
WORD_START = (r"(?:(?<![가-힣0-9])|(?<=서울)|(?<=부산)|(?<=경기)|(?<=강원)|(?<=제주)"
              r"|(?<=경북)|(?<=경남)|(?<=전북)|(?<=전남)|(?<=충북)|(?<=충남))")
PROVINCE = r"(?:경기|강원|충청북|충청남|충북|충남|전라북|전라남|전북|전남|경상북|경상남|경북|경남)(?:특별자치)?(?:도)?"

# location tags whose name is only a city or country: use the name, never the coordinates
GENERIC_PLACE = re.compile(
    r"^(대한민국|한국|korea|south korea|republic of korea|"
    r"(서울|seoul|부산|busan|대구|daegu|인천|incheon|대전|daejeon|광주|gwangju|울산|ulsan|제주|jeju|"
    r"tokyo|osaka|kyoto|hong kong|taipei|paris|london|new york)"
    r"(특별시|광역시|시|도| city)?)([ ,·]*(south korea|korea|대한민국|japan))?$",
    re.I,
)
ROMAN = {"seoul": "서울", "busan": "부산", "daegu": "대구", "incheon": "인천", "daejeon": "대전",
         "gwangju": "광주", "ulsan": "울산", "jeju": "제주", "suwon": "수원", "gangneung": "강릉",
         "gyeongju": "경주", "jeonju": "전주"}
ROMAN_GU = {"jongno": "종로구", "jung-gu": "중구", "yongsan": "용산구", "seongdong": "성동구", "seongsu": "성동구",
            "gwangjin": "광진구", "mapo": "마포구", "hongdae": "마포구", "yeonnam": "마포구", "itaewon": "용산구",
            "hannam": "용산구", "gangnam": "강남구", "seocho": "서초구", "songpa": "송파구", "jamsil": "송파구",
            "yeouido": "영등포구", "seodaemun": "서대문구", "sinchon": "서대문구"}
# rough boxes (south, west, north, east) for cities outside Korea
ABROAD_BOX = {
    "홍콩": (22.15, 113.83, 22.57, 114.45), "마카오": (22.10, 113.52, 22.22, 113.60),
    "도쿄": (35.50, 139.40, 35.85, 139.95), "오사카": (34.55, 135.35, 34.80, 135.65),
    "교토": (34.90, 135.60, 35.15, 135.85), "후쿠오카": (33.48, 130.25, 33.70, 130.52),
    "삿포로": (42.95, 141.20, 43.20, 141.50), "타이베이": (24.96, 121.44, 25.21, 121.67),
    "상하이": (30.95, 121.20, 31.45, 121.80), "방콕": (13.55, 100.35, 13.95, 100.80),
    "싱가포르": (1.20, 103.60, 1.48, 104.05), "파리": (48.80, 2.22, 48.92, 2.47),
    "런던": (51.35, -0.45, 51.65, 0.20), "밀라노": (45.39, 9.07, 45.54, 9.28),
    "뉴욕": (40.55, -74.10, 40.92, -73.70), "로스앤젤레스": (33.70, -118.68, 34.34, -118.10),
    "코펜하겐": (55.62, 12.45, 55.75, 12.65), "암스테르담": (52.30, 4.75, 52.43, 5.02),
    "베를린": (52.38, 13.10, 52.68, 13.76), "바르셀로나": (41.32, 2.05, 41.47, 2.23),
}


def load_json(p: Path):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def dump_json(p: Path, obj) -> None:
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def norm(s: str | None) -> str:
    return unicodedata.normalize("NFKC", s or "")


def squash(s: str) -> str:
    return re.sub(r"\s+", "", norm(s)).lower()


class Gazetteer:
    def __init__(self, path: Path = DATA / "regions.json", extra: dict | None = None):
        g = load_json(path)
        extra = extra or {}
        self.gu = g["seoul_gu"]
        self.hoods = g["seoul_neighborhoods"]
        self.korea = g["korea"]
        self.abroad = g["abroad"]
        self.false_friends = g.get("false_friends", [])
        self.aliases = {**g.get("aliases", {}), **extra.get("aliases", {})}
        # places a model may name but the keyword rules never search for (too easy to confuse)
        self.korea_other = set(g.get("korea_other", [])) | set(extra.get("korea", []))
        self.abroad_other = set(g.get("abroad_other", [])) | set(extra.get("abroad", []))
        self.shapes = load_shapes()

    def labels(self) -> set[str]:
        return (set(self.gu) | set(self.korea) | set(self.abroad) | self.korea_other | self.abroad_other
                | {"서울", SEOUL_UNKNOWN})

    def canonical(self, label: str) -> str:
        """One box per place: spelling variants and parts of a listed city fold into its label."""
        label = label.strip()
        inner = re.fullmatch(r"서울\s*\(?\s*(\S+구)\s*\)?", label)
        if inner and inner.group(1) in self.gu:
            return inner.group(1)
        head = label.split(" ")[0]
        if " " in label and head in self.korea and label.endswith(("구", "군")):
            return head
        label = self.aliases.get(label, label)
        if label in self.labels():
            return label
        for table in (self.korea, self.abroad, self.hoods):
            for city, names in table.items():
                if label in names:
                    return city
        return label

    def clean(self, text: str) -> str:
        for w in self.false_friends:
            text = text.replace(w, " ")
        return text


def load_shapes():
    """Korean district polygons (optional). Returns [(label, [rings])]."""
    path = DATA / "geo" / "kr_districts.json"
    if not path.exists():
        return []
    return [(d["label"], d["rings"]) for d in load_json(path)]


def in_ring(lng: float, lat: float, ring) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def reverse_geocode(gz: Gazetteer, lat, lng) -> str | None:
    if lat is None or lng is None:
        return None
    if 33.0 <= lat <= 38.7 and 124.5 <= lng <= 131.0:
        for label, rings in gz.shapes:
            if any(in_ring(lng, lat, r) for r in rings):
                return label
    for label, (s, w, n, e) in ABROAD_BOX.items():
        if s <= lat <= n and w <= lng <= e:
            return label
    return None


def add(found: dict, label: str, ev: str, quote: str) -> None:
    cur = found.get(label)
    if cur is None or EV_ORDER.index(ev) < EV_ORDER.index(cur["evidence"]):
        found[label] = {"region": label, "evidence": ev, "quote": quote[:60]}


def addresses(gz: Gazetteer, text: str, found: dict) -> None:
    gu_short = {g[:-1]: g for g in gz.gu if len(g) > 2}
    gu_alt = "|".join(sorted(gz.gu, key=len, reverse=True))
    # "서울 마포구 ...", "서울특별시 성동구"
    for m in re.finditer(r"서울(?:특별시|시)?\s*(" + gu_alt + ")", text):
        add(found, m.group(1), EV_ADDRESS, m.group(0))
    # "서울 마포 양화로 12"
    short_alt = "|".join(sorted(gu_short, key=len, reverse=True))
    for m in re.finditer(r"서울(?:특별시|시)?\s+(" + short_alt + r")\s+[가-힣0-9]+(?:로|길|동)\s*\d", text):
        add(found, gu_short[m.group(1)], EV_ADDRESS, m.group(0))
    # "성동구 연무장길 5" without a city name; 중구 and 강서구 exist elsewhere
    for m in re.finditer(r"(?<![가-힣])(" + gu_alt + r")\s+[가-힣0-9]+(?:로|길|동|가)\s*\d", text):
        if m.group(1) in ("중구", "강서구"):
            continue
        if re.search(CITY_PREFIX.replace("서울|", "") + r"[가-힣]*\s*$", text[:m.start()]):
            continue
        add(found, m.group(1), EV_ADDRESS, m.group(0))
    for m in re.finditer(r"(부산|대구|인천|대전|광주|울산)(?:광역시|시)?\s*[가-힣]{1,3}(?:구|군)(?![가-힣])", text):
        add(found, m.group(1), EV_ADDRESS, m.group(0))
    for m in re.finditer(PROVINCE + r"\s*([가-힣]{2,3})(시|군)(?:\s*([가-힣]{2,3})구)?", text):
        name, kind, gu = m.group(1), m.group(2), m.group(3)
        if name == "고양" and gu and gu.startswith("일산"):
            add(found, "일산", EV_ADDRESS, m.group(0))
        elif name in gz.korea:
            add(found, name, EV_ADDRESS, m.group(0))
        elif name == "광주":
            add(found, "광주(경기)", EV_ADDRESS, m.group(0))
    for m in re.finditer(r"(?<![가-힣])(제주(?:특별자치도)?\s*(?:제주시|서귀포시))", text):
        add(found, "제주", EV_ADDRESS, m.group(1))
    for m in re.finditer(r"고양시\s*일산(?:동|서)구", text):
        add(found, "일산", EV_ADDRESS, m.group(0))
        found.pop("고양", None)


def contains(text: str, name: str) -> bool:
    """Is the place name in the text? Very short Korean names must start a word:
    without this, 해운대구 holds 대구, 매일산책 holds 일산 and 촬영도 holds 영도."""
    if name.isascii():
        low, name = text.lower(), name.lower()
        # the plain substring test first: compiling hundreds of patterns for every post is slow
        return name in low and re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", low) is not None
    if name not in text:
        return False
    return len(name) > 2 or re.search(WORD_START + re.escape(name), text) is not None


def words(gz: Gazetteer, text: str, found: dict, ev: str) -> None:
    text = gz.clean(text)
    for gu in gz.gu:
        if gu in ("중구", "강서구") and "서울" not in text:
            continue
        if contains(text, gu):
            add(found, gu, ev, gu)
    for gu, names in gz.hoods.items():
        for n in names:
            if contains(text, n):
                add(found, gu, ev, n)
                break
    for table in (gz.korea, gz.abroad):
        for label, names in table.items():
            for n in names:
                if contains(text, n):
                    add(found, label, ev, n.strip())
                    break
    if re.search(r"서울(?!대|우유|역사박물관)", text):
        add(found, "서울", ev, "서울")


def from_location(gz: Gazetteer, loc: dict | None, found: dict) -> None:
    if not loc:
        return
    name = norm(loc.get("name") or loc.get("short_name") or "").strip()
    addr = norm(" ".join(x for x in (loc.get("address"), loc.get("city")) if x)).strip()
    if not name and not addr:
        return
    here: dict = {}
    addresses(gz, f"{addr} {name}", here)
    low = f"{name} {addr}".lower()
    for rom, gu in ROMAN_GU.items():
        if rom in low and ("seoul" in low or "서울" in low or rom != "jung-gu"):
            add(here, gu, EV_TAG, name)
    generic = bool(GENERIC_PLACE.match(name))
    words(gz, f"{name} {addr}", here, EV_TAG)
    for rom, ko in ROMAN.items():
        if re.search(r"(?<![a-z])" + rom + r"(?![a-z])", low):
            add(here, ko, EV_TAG, name)
    coord = None if generic else reverse_geocode(gz, loc.get("lat"), loc.get("lng"))
    districts = [r for r in here if r != "서울"]
    if coord:
        # a name that already says where it is wins over coordinates (tags are often misplaced)
        if not districts and not ("서울" in here and coord not in gz.gu):
            add(here, coord, EV_COORD, name)
    for label, item in here.items():
        item["quote"] = (name or addr)[:60]
        add(found, label, EV_ADDRESS if item["evidence"] == EV_ADDRESS else item["evidence"], item["quote"])


def tidy_regions(gz: Gazetteer, found: dict) -> list[dict]:
    if any(r in gz.gu for r in found):
        found.pop("서울", None)
    elif "서울" in found:
        item = found.pop("서울")
        item["region"] = SEOUL_UNKNOWN
        found[SEOUL_UNKNOWN] = item
    if "일산" in found and "고양" in found:
        found.pop("고양")
    return sorted(found.values(), key=lambda x: (EV_ORDER.index(x["evidence"]), x["region"]))


def hashtags(text: str) -> list[str]:
    return re.findall(r"#([0-9A-Za-z_가-힣]+)", text)


def region_candidates(gz: Gazetteer, p: dict) -> list[dict]:
    cap = norm(p.get("caption"))
    body = re.sub(r"#[0-9A-Za-z_가-힣]+", " ", cap)
    tags = " ".join(hashtags(cap))
    found: dict = {}
    addresses(gz, body, found)
    from_location(gz, p.get("location"), found)
    for extra in p.get("extra_locations") or []:
        from_location(gz, {"name": extra}, found)
    words(gz, body, found, EV_TEXT)
    words(gz, norm(p.get("author_name")) + " " + norm(p.get("author")), found, EV_NAME)
    in_tags: dict = {}
    words(gz, tags, in_tags, EV_HASH)
    if len(in_tags) <= 3:  # long tag lists name every district for reach
        for label, item in in_tags.items():
            add(found, label, EV_HASH, item["quote"])
    # a place written in the caption beats where the pin happens to sit
    written: dict = {}
    addresses(gz, body, written)
    words(gz, body, written, EV_TEXT)
    written.pop("서울", None)
    if written:
        for label in [k for k, v in found.items() if v["evidence"] == EV_COORD and k not in written]:
            del found[label]
    return tidy_regions(gz, found)


class Topics:
    def __init__(self, path: Path = DATA / "topics.json", collection_map: dict | None = None):
        t = load_json(path)
        self.topics = t["topics"]
        self.other = t.get("other", "그 밖")
        self.ids = [x["id"] for x in self.topics]
        self.place = {x["id"] for x in self.topics if x.get("place")}
        self.collection_map = collection_map or {}

    def candidates(self, p: dict) -> list[str]:
        text = norm(" ".join([p.get("caption") or "", p.get("author") or "", p.get("author_name") or ""]))
        low = text.lower()
        out = []
        for t in self.topics:
            hits = 0
            for k in t["keywords"]:
                kl = k.lower()
                if k.isascii():
                    hits += len(re.findall(r"(?<![a-z])" + re.escape(kl) + r"(?![a-z])", low))
                else:
                    hits += low.count(kl)
            if hits >= 2 or (hits == 1 and len(low) < 200):
                out.append(t["id"])
        return out

    def from_collections(self, p: dict) -> list[str]:
        out = []
        for c in p.get("collections") or []:
            for t in self.collection_map.get(c, {}).get("topics", []):
                if t not in out:
                    out.append(t)
        return out


def region_from_collections(cmap: dict, p: dict) -> list[str]:
    out = []
    for c in p.get("collections") or []:
        r = cmap.get(c, {}).get("region")
        if r and r not in out:
            out.append(r)
    return out


def clean_text(v):
    """Drop half emoji (lone surrogates) left by cut captions; they cannot be written as UTF-8."""
    if isinstance(v, str):
        return re.sub("[\ud800-\udfff]", "", v)
    if isinstance(v, list):
        return [clean_text(x) for x in v]
    if isinstance(v, dict):
        return {k: clean_text(x) for k, x in v.items()}
    return v


def read_posts(path: Path) -> list[dict]:
    raw = load_json(path)
    posts = clean_text(raw["posts"] if isinstance(raw, dict) else raw)
    seen, out = set(), []
    for i, p in enumerate(posts):
        pid = str(p.get("id") or p.get("url") or i)
        if pid in seen:
            continue
        seen.add(pid)
        p["id"] = pid
        out.append(p)
    return out


def cmd_rules(a) -> None:
    cfg = load_json(a.config) if a.config else {}
    cmap = cfg.get("collections", {})
    places = cfg.get("places", {})
    gz, tp = Gazetteer(extra=places), Topics(collection_map=cmap)
    posts = read_posts(a.posts)
    for i, p in enumerate(posts):
        p["n"] = i
        p["rule_regions"] = region_candidates(gz, p)
        p["rule_topics"] = tp.candidates(p)
        p["box_topics"] = tp.from_collections(p)
        p["box_regions"] = region_from_collections(cmap, p)
    out = Path(a.out)
    dump_json(out / "rules.json", {"posts": posts, "collections": cmap, "places": places})
    c = Counter(r["evidence"] for p in posts for r in p["rule_regions"])
    print(f"{len(posts)} posts, with a region candidate {sum(bool(p['rule_regions']) for p in posts)}, "
          f"without any topic {sum(not (p['rule_topics'] or p['box_topics']) for p in posts)}")
    print(dict(c))


def clip(text: str, head: int, tail: int) -> str:
    text = re.sub(r"[ \t]+", " ", norm(text))
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    if len(text) <= head + tail:
        return text.replace("\n", " / ")
    # keep address-looking lines from the part that is cut out
    pattern = r"[^\n]*(?:📍|주소 ?:|위치 ?:|" + CITY_PREFIX + r"(?:특별시|광역시|시)? ?[가-힣]{1,4}[구군] )[^\n]*"
    lines = [m.group(0)[:160] for m in re.finditer(pattern, text[head:-tail])][:6]
    parts = [text[:head], *([" / ".join(lines)] if lines else []), text[-tail:]]
    return " … ".join(parts).replace("\n", " / ")


def view(p: dict, head: int, tail: int) -> dict:
    v = {"n": p["n"], "who": f"@{p.get('author', '')} {p.get('author_name', '')}".strip(),
         "text": clip(p.get("caption") or "", head, tail)}
    loc = p.get("location") or {}
    if loc.get("name") or loc.get("address"):
        v["tag"] = norm(" | ".join(x for x in (loc.get("name"), loc.get("address")) if x))
    if len(v["text"]) < 80 and p.get("alt"):
        v["alt"] = norm(p["alt"])[:200]
    if p.get("extra_locations"):
        v["slide_tags"] = p["extra_locations"][:6]
    if p.get("collections"):
        v["saved_in"] = p["collections"]
    hint = [f"{r['region']}({r['evidence']}:{r['quote']})" for r in p["rule_regions"][:6]]
    if hint:
        v["rule_region"] = hint
    if p["rule_topics"]:
        v["rule_topic"] = p["rule_topics"]
    return v


def cmd_batches(a) -> None:
    d = load_json(a.rules)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    posts = d["posts"]
    count = 0
    for k in range(0, len(posts), a.size):
        lines = [json.dumps(view(p, a.head, a.tail), ensure_ascii=False) for p in posts[k:k + a.size]]
        (out / f"batch_{k // a.size:03d}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        count += 1
    print(f"{count} batches in {out}")


def read_reviews(folder: Path) -> tuple[dict, list[str]]:
    reviews, bad = {}, []
    for f in sorted(Path(folder).glob("*.jsonl")):
        for ln, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("```"):
                continue
            try:
                r = json.loads(line)
                reviews[int(r["n"])] = r
            except (ValueError, KeyError, TypeError):
                bad.append(f"{f.name}:{ln}")
    return reviews, bad


def haystack(p: dict) -> str:
    loc = p.get("location") or {}
    return squash(" ".join([p.get("caption") or "", p.get("author") or "", p.get("author_name") or "",
                            p.get("alt") or "", loc.get("name") or "", loc.get("address") or "",
                            loc.get("city") or "", " ".join(p.get("extra_locations") or []),
                            " ".join(p.get("tagged") or [])]))


def merge_one(gz: Gazetteer, tp: Topics, p: dict, r: dict | None, stats: Counter) -> None:
    """Combine rules, existing collections and an optional model review."""
    found: dict = {}
    if r is None:
        topics = list(dict.fromkeys(p["box_topics"] + p["rule_topics"]))
        place = bool(set(topics) & tp.place)
        for item in p["rule_regions"]:
            # a tag that only says "Seoul" is often the creator's home town, not the subject
            if place or (item["evidence"] in STRONG and item["region"] != SEOUL_UNKNOWN):
                found[item["region"]] = item
        stats["not_reviewed"] += 1
    else:
        topics = [t for t in r.get("topics", []) if t in tp.ids]
        stats["unknown_topic"] += len(r.get("topics", [])) - len(topics) - r.get("topics", []).count(tp.other)
        for t in p["box_topics"]:  # what the owner filed stays
            if t not in topics:
                topics.append(t)
        place = bool(r.get("place"))
        hay = haystack(p)
        rule = {x["region"]: x for x in p["rule_regions"]}
        for item in r.get("regions", []):
            label = str(item.get("r", "")).strip()
            quote = str(item.get("q", "")).strip()
            ev = item.get("e") if item.get("e") in EV_ORDER else EV_GUESS
            raw = label
            label = gz.canonical(raw)
            if label == "서울":
                label = SEOUL_UNKNOWN
            if not label or label == UNKNOWN:
                continue
            # a region is accepted only with words that are really in the post
            # (batches show line breaks as " / ", handles with "@" and join tag parts with "|")
            variants = (quote, quote.replace(" / ", " ").replace("|", " ").replace("@", ""))
            if not quote or not any(squash(v) in hay for v in variants if v.strip()):
                stats["quote_not_found"] += 1
                if label in rule:
                    found[label] = rule[label]
                continue
            if label not in gz.labels() and squash(raw) not in hay:
                stats["unknown_region"] += 1
                continue
            if label in rule and EV_ORDER.index(rule[label]["evidence"]) < EV_ORDER.index(ev):
                ev = rule[label]["evidence"]
            found[label] = {"region": label, "evidence": ev, "quote": quote[:60]}
    # a model that could only say "Seoul" or nothing does not override an address or a place tag
    # (coordinates alone are left out: tags are often pinned to the wrong spot)
    strong = [x for x in p["rule_regions"] if x["evidence"] in (EV_ADDRESS, EV_TAG) and x["region"] != SEOUL_UNKNOWN]
    if r is not None:
        if SEOUL_UNKNOWN in found:
            for x in strong:
                if x["region"] in gz.gu:
                    found.setdefault(x["region"], x)
        elif place and not found:
            for x in strong:
                found[x["region"]] = x
    # the owner's region folder is a fallback: it counts only when the post itself names no place
    if not found:
        for label in p["box_regions"]:
            key = SEOUL_UNKNOWN if label == "서울" else label
            found[key] = {"region": key, "evidence": "기존 모음", "quote": ""}
            place = True
    if any(x in gz.gu for x in found):
        found.pop(SEOUL_UNKNOWN, None)
    p["regions"] = list(found.values())
    p["is_place"] = place or bool(found)
    if p["is_place"] and not found:
        p["regions"] = [{"region": UNKNOWN, "evidence": "", "quote": ""}]
    p["topics"] = topics or [tp.other]


def cmd_merge(a) -> None:
    d = load_json(a.rules)
    gz, tp = Gazetteer(extra=d.get("places")), Topics(collection_map=d.get("collections", {}))
    reviews, bad = read_reviews(a.reviews) if a.reviews else ({}, [])
    stats: Counter = Counter()
    for p in d["posts"]:
        merge_one(gz, tp, p, reviews.get(p["n"]), stats)
    dump_json(a.out, d)
    print(f"reviewed {len(reviews)}/{len(d['posts'])}, unreadable lines {len(bad)}")
    print({k: v for k, v in stats.items() if v})
    for b in bad[:20]:
        print("  bad line", b)


def summary(p: dict, limit: int = 90) -> str:
    for line in norm(p.get("caption")).splitlines():
        line = line.strip(" .·-–—|_~*")
        if len(re.sub(r"[#@]\S+", "", line).strip()) >= 4:
            return line[:limit]
    return norm(p.get("alt"))[:limit]


def posted(p: dict) -> str:
    v = p.get("posted_at")
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v, KST).strftime("%Y-%m-%d")
    return str(v or "")[:10]


def rows(posts: list[dict]) -> list[dict]:
    out = []
    for p in posts:
        out.append({
            "id": p["id"], "url": p.get("url", ""), "author": p.get("author", ""),
            "posted": posted(p), "summary": summary(p),
            "regions": [r["region"] for r in p["regions"]],
            "evidence": [f"{r['region']}: {r['evidence']}" + (f" '{r['quote']}'" if r["quote"] else "")
                         for r in p["regions"] if r["evidence"]],
            "topics": p["topics"], "collections": p.get("collections") or [],
            "place": p["is_place"],
        })
    return out


def region_group(gz: Gazetteer, label: str) -> str:
    if label in gz.gu or label == SEOUL_UNKNOWN:
        return "서울"
    if label == UNKNOWN:
        return "모름"
    if label in gz.abroad or label in gz.abroad_other:
        return "해외"
    return "서울 밖"


def counts(gz: Gazetteer, data: list[dict]):
    reg = Counter(r for x in data for r in x["regions"])
    top = Counter(t for x in data for t in x["topics"])
    cross = defaultdict(Counter)
    for x in data:
        for r in x["regions"]:
            for t in x["topics"]:
                cross[r][t] += 1
    return reg, top, cross


def counts_md(gz: Gazetteer, data: list[dict]) -> str:
    reg, top, cross = counts(gz, data)
    out = ["# 칸별 개수", "",
           f"게시물 {len(data)}개. 한 게시물이 여러 칸에 들어가므로 칸의 합은 게시물 수보다 큽니다.", ""]
    out += [f"- 지역 칸이 있는 게시물 {sum(bool(x['regions']) for x in data)}개",
            f"- 그중 지역 모름 {reg.get(UNKNOWN, 0)}개",
            f"- 장소가 아닌 게시물 {sum(not x['place'] for x in data)}개", ""]
    for group in ("서울", "서울 밖", "해외", "모름"):
        items = [(r, n) for r, n in reg.most_common() if region_group(gz, r) == group]
        if not items:
            continue
        out += [f"## 지역: {group}", "", "| 칸 | 개수 | 많은 주제 |", "|---|---:|---|"]
        for r, n in items:
            main = ", ".join(f"{t} {c}" for t, c in cross[r].most_common(3))
            out.append(f"| {r} | {n} | {main} |")
        out.append("")
    out += ["## 주제", "", "| 칸 | 개수 |", "|---|---:|"]
    out += [f"| {t} | {n} |" for t, n in top.most_common()]
    out.append("")
    ev = Counter(e.split(": ", 1)[1].split(" '")[0] for x in data for e in x["evidence"])
    out += ["## 지역 근거", "", "| 근거 | 칸에 들어간 횟수 |", "|---|---:|"]
    out += [f"| {k} | {v} |" for k, v in ev.most_common()]
    return "\n".join(out) + "\n"


def cmd_report(a) -> None:
    d = load_json(a.sorted)
    gz = Gazetteer(extra=d.get("places"))
    data = rows(d["posts"])
    data.sort(key=lambda x: x["posted"], reverse=True)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    dump_json(out / "posts.json", data)
    with (out / "posts.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["링크", "계정", "게시일", "요약", "지역", "주제", "기존 모음", "지역 근거"])
        for x in data:
            w.writerow([safe_cell(c) for c in (
                x["url"], x["author"], x["posted"], x["summary"], " / ".join(x["regions"]),
                " / ".join(x["topics"]), " / ".join(x["collections"]), " / ".join(x["evidence"]))])
    (out / "counts.md").write_text(counts_md(gz, data), encoding="utf-8")
    reg, top, _ = counts(gz, data)
    boxes = {"regions": {r: [x["url"] for x in data if r in x["regions"]] for r, _ in reg.most_common()},
             "topics": {t: [x["url"] for x in data if t in x["topics"]] for t, _ in top.most_common()}}
    dump_json(out / "boxes.json", boxes)
    groups = {r: region_group(gz, r) for r in reg}
    template = (HERE.parent / "assets" / "browse.html").read_text(encoding="utf-8")
    payload = json.dumps({"posts": data, "groups": groups, "title": a.title},
                         ensure_ascii=False).replace("</", "<\\/")
    (out / "browse.html").write_text(
        template.replace("__TITLE__", html.escape(a.title)).replace("__DATA__", payload), encoding="utf-8")
    print(f"wrote posts.json, posts.csv, counts.md, boxes.json, browse.html to {out}")


def safe_cell(v: str) -> str:
    """Keep spreadsheet programs from running a caption as a formula."""
    return "'" + v if v[:1] in ("=", "+", "-", "@") else v


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("rules")
    s.add_argument("posts", type=Path)
    s.add_argument("-o", "--out", required=True)
    s.add_argument("--config", type=Path, help="JSON with a 'collections' mapping")
    s = sub.add_parser("batches")
    s.add_argument("rules", type=Path)
    s.add_argument("-o", "--out", required=True)
    s.add_argument("--size", type=int, default=150)
    s.add_argument("--head", type=int, default=300)
    s.add_argument("--tail", type=int, default=150)
    s = sub.add_parser("merge")
    s.add_argument("rules", type=Path)
    s.add_argument("reviews", type=Path, nargs="?")
    s.add_argument("-o", "--out", required=True)
    s = sub.add_parser("report")
    s.add_argument("sorted", type=Path)
    s.add_argument("-o", "--out", required=True)
    s.add_argument("--title", default="저장한 게시물")
    a = ap.parse_args()
    {"rules": cmd_rules, "batches": cmd_batches, "merge": cmd_merge, "report": cmd_report}[a.cmd](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
