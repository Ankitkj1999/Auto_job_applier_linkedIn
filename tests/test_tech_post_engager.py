import os
import csv
import pytest
from tech_post_engager import (
    is_suitable_technical_post,
    build_tech_search_url,
    init_tech_commented_posts_csv,
    load_previously_commented_ids,
    record_tech_comment,
    parse_count_text,
    passes_engagement_thresholds,
    TECH_COMMENTED_POSTS_CSV,
)


def test_parse_count_text():
    assert parse_count_text("42") == 42
    assert parse_count_text("1,245") == 1245
    assert parse_count_text("1.5K") == 1500
    assert parse_count_text("2.1M") == 2100000
    assert parse_count_text("14 comments") == 14
    assert parse_count_text("1 comment") == 1
    assert parse_count_text("0") == 0
    assert parse_count_text("") == 0
    assert parse_count_text(None) == 0


def test_passes_engagement_thresholds():
    # Obscure post (0 reactions, 0 comments) -> Should fail
    ok, reason = passes_engagement_thresholds(reactions=0, comments=0, min_reactions=5, min_comments=2)
    assert ok is False
    assert "Low engagement" in reason

    # Low engagement (1 reaction, 0 comments) -> Should fail
    ok, reason = passes_engagement_thresholds(reactions=1, comments=0, min_reactions=5, min_comments=2)
    assert ok is False

    # Popular post (25 reactions, 0 comments) -> Passes baseline on reactions
    ok, reason = passes_engagement_thresholds(reactions=25, comments=0, min_reactions=5, min_comments=2)
    assert ok is True

    # Active discussion (2 reactions, 4 comments) -> Passes baseline on comments
    ok, reason = passes_engagement_thresholds(reactions=2, comments=4, min_reactions=5, min_comments=2)
    assert ok is True

    # Over-saturated viral post (2,500 reactions > 1,000) -> Should fail
    ok, reason = passes_engagement_thresholds(reactions=2500, comments=10, max_reactions=1000)
    assert ok is False
    assert "Over-saturated post" in reason


def test_extract_engagement_metrics_modern_cards():
    """Validates extraction of reactions and comments from modern 2026 LinkedIn search cards."""
    from unittest.mock import MagicMock
    from tech_post_engager import extract_engagement_metrics

    # Create mock container with modern 2026 buttons:
    # 1. Reaction button: aria-label="Reaction button state: no reaction", text="14"
    # 2. Comment button: aria-label="Comment", text="7"
    rx_btn = MagicMock()
    rx_btn.get_attribute.side_effect = lambda attr: "Reaction button state: no reaction" if attr == "aria-label" else ""
    rx_btn.text = "14"

    cm_btn = MagicMock()
    cm_btn.get_attribute.side_effect = lambda attr: "Comment" if attr == "aria-label" else ""
    cm_btn.text = "7"

    container = MagicMock()
    container.find_elements.side_effect = lambda by, xpath: (
        [rx_btn] if "Reaction button state:" in xpath else (
            [cm_btn] if "Comment" in xpath else []
        )
    )

    reactions, comments = extract_engagement_metrics(container)
    assert reactions == 14
    assert comments == 7

    # Over-crowded discussion (120 comments > 80) -> Should fail
    ok, reason = passes_engagement_thresholds(reactions=50, comments=120, max_comments_on_post=80)
    assert ok is False
    assert "Over-saturated comments" in reason


def test_build_tech_search_url_sorting():
    # Default: relevance (Top match) omits sortBy
    url_rel = build_tech_search_url('"PySpark"', sort_by="relevance")
    assert "sortBy" not in url_rel
    assert "datePosted" in url_rel

    # Date posted: explicitly includes sortBy="date_posted"
    url_date = build_tech_search_url('"PySpark"', sort_by="date_posted")
    assert "sortBy=%22date_posted%22" in url_date


def test_is_suitable_technical_post_filters_recruitment_and_foreign_languages():
    # Recruiter "job opportunity"
    recruiter_post = (
        "Hello everyone, we have a job opportunity for Senior Data Engineer in Santa Monica, CA. "
        "Must have 5+ years of experience with Python and Databricks. Reach out to apply."
    )
    ok, reason = is_suitable_technical_post(recruiter_post)
    assert ok is False
    assert "hiring" in reason.lower()

    # Non-Latin script (Arabic)
    arabic_post = (
        "ليش تعلم الـ Database مش رفاهية لأي Software Engineer بستغرب من فكرة إنه الـ ORM بيكفي وإنه ما في داعي تفهم شو بيصير تحت."
    )
    ok, reason = is_suitable_technical_post(arabic_post)
    assert ok is False
    assert "non-latin" in reason.lower() or "non-english" in reason.lower()

    # Non-English Romance content
    romance_post = (
        "A Decision está com oportunidade para Desenvolvedor Python Sênior. Arquiteto de Software Generativa e Agentes de IA."
    )
    ok, reason = is_suitable_technical_post(romance_post)
    assert ok is False
    assert "non-english" in reason.lower()


def test_is_suitable_technical_post_valid():
    snippet = (
        "PostgreSQL 16 query optimization: B-tree indexes on random UUID columns "
        "can lead to severe cache churn and random I/O bottlenecks under high write volume. "
        "Switching to sequential UUIDv7 helps maintain index locality and improves buffer cache hit rates."
    )
    suitable, reason = is_suitable_technical_post(snippet)
    assert suitable is True
    assert "Substantive technical post" in reason


def test_is_suitable_technical_post_too_short():
    snippet = "Check out this great tool! https://example.com"
    suitable, reason = is_suitable_technical_post(snippet)
    assert suitable is False
    assert "too brief" in reason.lower()


def test_is_suitable_technical_post_filters_hiring():
    snippet = (
        "We are hiring a Lead Data Engineer! Join our team to build scalable PySpark pipelines on AWS. "
        "Send resume to careers@example.com or DM me directly for immediate interview scheduling."
    )
    suitable, reason = is_suitable_technical_post(snippet)
    assert suitable is False
    assert "hiring" in reason.lower()

    # Test Unicode curly quote hiring and direct referral
    curly_hiring = "We’re Hiring: Senior Data Solution Engineer Experience: 4+ Years Location: Indore | Mumbai | Pune | Bangalore Mandatory Skills: PySpark, Scala & GCP"
    s1, r1 = is_suitable_technical_post(curly_hiring)
    assert s1 is False

    referral_post = "🔥 DIRECT EMPLOYEE REFERRAL 🔥 Check global roles at: https://lnkd.in/gT-d25pA Test Lead 5-8 Yrs Automation QA"
    s2, r2 = is_suitable_technical_post(referral_post)
    assert s2 is False


def test_is_suitable_technical_post_filters_job_seekers_and_certificates():
    snippet = (
        "I am thrilled to announce that I completed the AWS Certified Data Engineer associate exam! "
        "Earned the certificate today and looking for new opportunities as an open to work professional."
    )
    suitable, reason = is_suitable_technical_post(snippet)
    assert suitable is False


def test_build_tech_search_url():
    url = build_tech_search_url('"PySpark" "optimization"', freshness="past-week", page=1)
    assert "https://www.linkedin.com/search/results/content/?" in url
    assert "datePosted" in url
    assert "past-week" in url
    assert "keywords=%22PySpark%22%20%22optimization%22" in url


def test_csv_init_and_recording(tmp_path, monkeypatch):
    test_csv = str(tmp_path / "test_tech_comments.csv")
    import tech_post_engager
    monkeypatch.setattr(tech_post_engager, "TECH_COMMENTED_POSTS_CSV", test_csv)

    tech_post_engager.init_tech_commented_posts_csv()
    assert os.path.exists(test_csv)

    # Initial empty load
    initial_ids = tech_post_engager.load_previously_commented_ids()
    assert len(initial_ids) == 0

    # Record a preview comment
    tech_post_engager.record_tech_comment(
        post_id="urn:li:activity:999888777",
        author="Jane Architect",
        headline="Principal Cloud Architect",
        query='"AWS" "outage"',
        snippet="Cross-region replication queues swelled during multi-AZ routing failover...",
        comment="Replication lag during network split is always the hardest failure mode.",
        status="PREVIEW",
        url="https://www.linkedin.com/feed/update/urn:li:activity:999888777"
    )

    # Reload and verify
    updated_ids = tech_post_engager.load_previously_commented_ids()
    assert "urn:li:activity:999888777" in updated_ids

    # Read CSV row
    with open(test_csv, "r", encoding="utf-8") as f:
        reader = list(csv.DictReader(f))
        assert len(reader) == 1
        assert reader[0]["Author"] == "Jane Architect"
        assert reader[0]["Status"] == "PREVIEW"
        assert "Jane Architect" in reader[0]["Author"]


def test_generate_tech_comment_sanitizes_opener_and_quotes(monkeypatch):
    import tech_post_engager
    import subprocess

    class DummyCompletedProcess:
        returncode = 0
        stdout = '"Great post, how fast does Karpenter add new nodes during sudden spikes?"'

    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: DummyCompletedProcess())

    comment = tech_post_engager.generate_tech_comment(
        author="Piyush Bhosale",
        headline="Platform Engineer",
        snippet="Karpenter scaling on EKS",
        topic='"PySpark" "optimization"'
    )
    assert not comment.startswith("Great post")
    assert comment.startswith("How fast does Karpenter")
    assert 6 <= len(comment.split()) <= 35


def test_generate_tech_comment_rejects_overly_long(monkeypatch):
    import tech_post_engager
    import subprocess

    long_comment = " " .join(["word"] * 45)
    class DummyCompletedProcess:
        returncode = 0
        stdout = long_comment

    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: DummyCompletedProcess())

    comment = tech_post_engager.generate_tech_comment(
        author="Piyush Bhosale",
        headline="Platform Engineer",
        snippet="Karpenter scaling on EKS",
        topic='"PySpark" "optimization"'
    )
    assert comment == ""


def test_extract_engagement_metrics_ignores_actor_mutual_connections():
    from tech_post_engager import extract_engagement_metrics

    class MockElem:
        def __init__(self, text="", aria_label="", class_name=""):
            self.text = text
            self.aria_label = aria_label
            self.class_name = class_name

        def get_attribute(self, attr):
            if attr == "aria-label":
                return self.aria_label
            if attr == "class":
                return self.class_name
            return ""

    # Container with NO post reactions, but actor has "39 mutual connections"
    class MockZeroPostContainer:
        def find_elements(self, by, xpath):
            # If xpath is for reactions
            if "reactions" in xpath or "social-details" in xpath:
                return []
            return []

    r, c = extract_engagement_metrics(MockZeroPostContainer())
    assert r == 0
    assert c == 0

    # Container with valid reactions and comments
    class MockValidPostContainer:
        def find_elements(self, by, xpath):
            if "reactions" in xpath:
                return [
                    MockElem(text="49", aria_label="49 reactions", class_name="social-details-social-counts__reactions-count")
                ]
            if "comments" in xpath:
                return [
                    MockElem(text="5 comments", aria_label="5 comments", class_name="social-details-social-counts__comments")
                ]
            return []

    r_val, c_val = extract_engagement_metrics(MockValidPostContainer())
    assert r_val == 49
    assert c_val == 5

    # Container with "Souaib ansari and 38 others" social proof text
    class MockSocialProofTextContainer:
        def find_elements(self, by, xpath):
            if "reactions" in xpath:
                return [
                    MockElem(text="Souaib ansari and 38 others", aria_label="", class_name="social-details-social-counts__social-proof-text")
                ]
            return []

    r_sp, _ = extract_engagement_metrics(MockSocialProofTextContainer())
    assert r_sp == 39

    # Container where counts are in ancestor (typical search result where container is inner fie-impression-container)
    class MockInnerContainer:
        def __init__(self, ancestor):
            self.ancestor = ancestor

        def find_elements(self, by, xpath):
            if "ancestor" in xpath:
                return [self.ancestor]
            return []

    class MockAncestorContainer:
        def find_elements(self, by, xpath):
            if "reactions" in xpath:
                return [
                    MockElem(text="65", aria_label="65 reactions", class_name="social-details-social-counts__reactions-count")
                ]
            if "comments" in xpath:
                return [
                    MockElem(text="8 comments", aria_label="8 comments", class_name="social-details-social-counts__comments")
                ]
            return []

    ancestor = MockAncestorContainer()
    inner = MockInnerContainer(ancestor)
    r_anc, c_anc = extract_engagement_metrics(inner)
    assert r_anc == 65
    assert c_anc == 8

    # Container with count-value class and "42 people reacted" aria label
    class MockCountValueContainer:
        def find_elements(self, by, xpath):
            if "reactions" in xpath or "count-value" in xpath:
                return [
                    MockElem(text="42", aria_label="42 people reacted to this", class_name="social-details-social-counts__count-value")
                ]
            if "comments" in xpath:
                return [
                    MockElem(text="12", aria_label="12 comments", class_name="comments-count")
                ]
            return []

    r_cv, c_cv = extract_engagement_metrics(MockCountValueContainer())
    assert r_cv == 42
    assert c_cv == 12


def test_extract_tech_posts_with_fie_impression_containers():
    from tech_post_engager import extract_tech_posts

    class MockCard:
        def __init__(self, author="Test Author", snippet="Test post content about PySpark", reactions=45, comments=3, data_urn="urn:li:activity:1"):
            self._author = author
            self._snippet = snippet
            self._reactions = reactions
            self._comments = comments
            self._data_urn = data_urn

        def is_displayed(self):
            return True

        def get_attribute(self, attr):
            if attr == "data-urn":
                return self._data_urn
            if attr == "class":
                return "fie-impression-container"
            return ""

        def find_element(self, by, xpath):
            class TextNode:
                def __init__(self, t):
                    self.text = t
                def get_attribute(self, a):
                    return ""
            if "actor__name" in xpath:
                return TextNode(self._author)
            if "expandable-text-box" in xpath:
                return TextNode(self._snippet)
            raise Exception("not found")

        def find_elements(self, by, xpath):
            class ElemNode:
                def __init__(self, t, aria="", cls=""):
                    self.text = t
                    self.aria = aria
                    self.cls = cls
                def get_attribute(self, a):
                    if a == "aria-label":
                        return self.aria
                    if a == "class":
                        return self.cls
                    return ""
            if "reactions" in xpath:
                return [ElemNode(str(self._reactions), aria=f"{self._reactions} reactions", cls="social-details-social-counts__reactions-count")]
            if "comments" in xpath:
                return [ElemNode(f"{self._comments} comments", aria=f"{self._comments} comments", cls="social-details-social-counts__comments")]
            return []

    class MockDriver:
        def find_elements(self, by, xpath):
            if "fie-impression-container" in xpath:
                return [
                    MockCard(author="Elena Rostova", snippet="PostgreSQL indexing internals and WAL performance", reactions=55, comments=6, data_urn="urn:li:activity:111"),
                    MockCard(author="Souaib Ansari", snippet="Kafka streaming real-time latency optimization", reactions=49, comments=0, data_urn="urn:li:activity:222"),
                ]
            return []

    posts = extract_tech_posts(MockDriver())
    assert len(posts) == 2
    assert posts[0]["author"] == "Elena Rostova"
    assert posts[0]["reactions"] == 55
    assert posts[0]["comments_count"] == 6
    assert posts[1]["author"] == "Souaib Ansari"
    assert posts[1]["reactions"] == 49


def test_execute_comment_preview_mode():
    from tech_post_engager import execute_comment
    ok, status = execute_comment(None, None, "Great engineering insight.", preview=True)
    assert ok is True
    assert status == "PREVIEW"


def test_preview_mode_resolution():
    cfg = {"tech_engagement": {"preview_mode": False}}
    # When preview_override is False, it should be False (Live)
    override = False
    resolved = override if override is not None else cfg["tech_engagement"].get("preview_mode", True)
    assert resolved is False

    # When preview_override is True, it should be True (Preview)
    override = True
    resolved = override if override is not None else cfg["tech_engagement"].get("preview_mode", True)
    assert resolved is True

    # When preview_override is None, it should fall back to config (False)
    override = None
    resolved = override if override is not None else cfg["tech_engagement"].get("preview_mode", True)
    assert resolved is False




