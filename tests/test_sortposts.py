"""Run with:  python -m unittest discover -s tests"""
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import sortposts as s  # noqa: E402

GZ = s.Gazetteer()
TOPICS = s.Topics()


def regions(**post):
    return {r["region"]: r["evidence"] for r in s.region_candidates(GZ, post)}


def merged(post, review):
    post = dict(post)
    post.setdefault("collections", [])
    post["rule_regions"] = s.region_candidates(GZ, post)
    post["rule_topics"] = TOPICS.candidates(post)
    post.setdefault("box_topics", [])
    post.setdefault("box_regions", [])
    stats = Counter()
    s.merge_one(GZ, TOPICS, post, review, stats)
    return post, stats


class Regions(unittest.TestCase):
    def test_seoul_address_gives_district(self):
        self.assertEqual(regions(caption="📍 서울 용산구 예시로 12"), {"용산구": "주소"})

    def test_neighborhood_word_gives_district(self):
        self.assertEqual(regions(caption="성수동 골목 국숫집"), {"성동구": "설명글 지명"})

    def test_outside_seoul_keeps_city_only(self):
        self.assertEqual(list(regions(caption="부산광역시 해운대구에 새로 생긴 곳")), ["부산"])

    def test_cod_soup_is_not_a_city(self):
        self.assertNotIn("대구", regions(caption="대구탕 끓이는 법"))

    def test_short_name_inside_another_word_is_ignored(self):
        for text in ("매일산책", "촬영도 편해요", "성수기 요금", "옥수수 수프", "종합정보", "사용인원", "초대전 안내"):
            self.assertEqual(regions(caption=text), {}, text)

    def test_short_name_after_city_or_hash_still_counts(self):
        self.assertIn("용산구", regions(caption="서울용산 새 카페"))
        self.assertIn("성동구", regions(caption="#성수카페"))

    def test_generic_city_tag_does_not_use_coordinates(self):
        got = regions(caption="새 도구 소개", location={"name": "Seoul, South Korea", "lat": 37.5665, "lng": 126.978})
        self.assertEqual(list(got), ["서울(구 모름)"])

    def test_venue_coordinates_give_district(self):
        got = regions(caption="점심", location={"name": "예시 식당", "lat": 37.5326, "lng": 126.9906})
        self.assertEqual(got, {"용산구": "위치 태그 좌표"})

    def test_place_in_caption_beats_pin_coordinates(self):
        got = regions(caption="성수동 국숫집", location={"name": "예시 식당", "lat": 37.5326, "lng": 126.9906})
        self.assertEqual(list(got), ["성동구"])

    def test_long_hashtag_list_is_ignored(self):
        self.assertEqual(regions(caption="안녕 #성수 #홍대 #강남 #잠실 #여의도"), {})


class Merge(unittest.TestCase):
    def test_model_region_needs_words_from_the_post(self):
        post, stats = merged({"caption": "작은 갤러리 전시"},
                             {"place": True, "regions": [{"r": "종로구", "e": "설명글 지명", "q": "삼청동"}],
                              "topics": ["전시·문화"]})
        self.assertEqual([r["region"] for r in post["regions"]], [s.UNKNOWN])
        self.assertEqual(stats["quote_not_found"], 1)

    def test_quote_across_a_line_break_is_accepted(self):
        post, _ = merged({"caption": "서촌\n골목 책방"},
                         {"place": True, "regions": [{"r": "종로구", "e": "추정", "q": "서촌 / 골목"}],
                          "topics": ["전시·문화"]})
        self.assertEqual([r["region"] for r in post["regions"]], ["종로구"])

    def test_variants_and_districts_fold_into_one_box(self):
        for label, want in (("라스베가스", "라스베이거스"), ("수성구", "대구")):
            post, _ = merged({"caption": label + " 여행"},
                             {"place": True, "regions": [{"r": label, "e": "설명글 지명", "q": label}], "topics": []})
            self.assertEqual([r["region"] for r in post["regions"]], [want])

    def test_translated_foreign_name_counts_as_abroad(self):
        post, _ = merged({"caption": "Morning walk in Firenze"},
                         {"place": True, "regions": [{"r": "피렌체", "e": "설명글 지명", "q": "Firenze"}], "topics": []})
        self.assertEqual([r["region"] for r in post["regions"]], ["피렌체"])
        self.assertEqual(s.region_group(GZ, "피렌체"), "해외")
        self.assertEqual(regions(caption="한 칸 남은 선반"), {})

    def test_user_can_add_places(self):
        gz = s.Gazetteer(extra={"abroad": ["예시마을"], "aliases": {"예시 마을": "예시마을"}})
        self.assertEqual(gz.canonical("예시 마을"), "예시마을")
        self.assertEqual(s.region_group(gz, "예시마을"), "해외")

    def test_district_written_with_its_city(self):
        self.assertEqual((GZ.canonical("대구 중구"), GZ.canonical("서울(영등포구)")), ("대구", "영등포구"))

    def test_address_wins_over_a_model_that_only_says_seoul(self):
        post, _ = merged({"caption": "📍 서울 용산구 예시로 12 타코"},
                         {"place": True, "regions": [{"r": "서울", "e": "주소", "q": "서울 용산구"}], "topics": ["맛집"]})
        self.assertEqual([r["region"] for r in post["regions"]], ["용산구"])

    def test_non_place_post_has_no_region_box(self):
        post, _ = merged({"caption": "프롬프트 모음", "location": {"name": "Seoul, South Korea"}},
                         {"place": False, "regions": [], "topics": ["AI"]})
        self.assertEqual(post["regions"], [])

    def test_region_folder_is_only_a_fallback(self):
        review = {"place": True, "regions": [{"r": "부산", "e": "설명글 지명", "q": "광안리"}], "topics": ["맛집"]}
        post, _ = merged({"caption": "광안리 국밥", "box_regions": ["서울"]}, review)
        self.assertEqual([r["region"] for r in post["regions"]], ["부산"])
        post, _ = merged({"caption": "국밥", "box_regions": ["서울"]},
                         {"place": True, "regions": [], "topics": ["맛집"]})
        self.assertEqual([r["region"] for r in post["regions"]], [s.SEOUL_UNKNOWN])

    def test_one_post_many_boxes(self):
        post, _ = merged({"caption": "📍 서울 용산구 예시로 12 천장이 좋은 카페"},
                         {"place": True, "regions": [{"r": "용산구", "e": "주소", "q": "서울 용산구"}],
                          "topics": ["카페·디저트", "건축·공간"]})
        self.assertEqual([r["region"] for r in post["regions"]], ["용산구"])
        self.assertEqual(post["topics"], ["카페·디저트", "건축·공간"])


class Output(unittest.TestCase):
    def test_half_emoji_is_removed(self):
        self.assertEqual(s.clean_text({"caption": "카페 \ud83d"}), {"caption": "카페 "})

    def test_spreadsheet_formula_is_quoted(self):
        self.assertEqual(s.safe_cell("=1+1"), "'=1+1")

    def test_clip_keeps_address_line_from_the_middle(self):
        text = "가" * 400 + "\n📍 서울 마포구 예시로 3\n" + "나" * 400
        self.assertIn("서울 마포구 예시로 3", s.clip(text, 100, 100))


if __name__ == "__main__":
    unittest.main()
