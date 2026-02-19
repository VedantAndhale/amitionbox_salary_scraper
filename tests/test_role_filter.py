import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import CS_IT_DATA_ROLE_KEYWORDS
from src.scraper.parser import matches_role_filter


class TestMatchesRoleFilter:
    """Unit tests for the CS/IT/Data role keyword filter."""

    # --- Roles that SHOULD match ---

    def test_software_engineer(self):
        assert matches_role_filter("Senior Software Engineer", CS_IT_DATA_ROLE_KEYWORDS)

    def test_software_developer(self):
        assert matches_role_filter("Software Developer", CS_IT_DATA_ROLE_KEYWORDS)

    def test_data_analyst(self):
        assert matches_role_filter("Data Analyst", CS_IT_DATA_ROLE_KEYWORDS)

    def test_data_engineer(self):
        assert matches_role_filter("Data Engineer", CS_IT_DATA_ROLE_KEYWORDS)

    def test_devops_engineer(self):
        assert matches_role_filter("Devops Engineer", CS_IT_DATA_ROLE_KEYWORDS)

    def test_it_analyst(self):
        assert matches_role_filter("IT Analyst", CS_IT_DATA_ROLE_KEYWORDS)

    def test_java_developer(self):
        assert matches_role_filter("Java Developer", CS_IT_DATA_ROLE_KEYWORDS)

    def test_system_engineer(self):
        assert matches_role_filter("System Engineer", CS_IT_DATA_ROLE_KEYWORDS)

    def test_technical_lead(self):
        assert matches_role_filter("Technical Lead", CS_IT_DATA_ROLE_KEYWORDS)

    def test_test_engineer(self):
        assert matches_role_filter("Test Engineer", CS_IT_DATA_ROLE_KEYWORDS)

    def test_product_manager(self):
        assert matches_role_filter("Product Manager", CS_IT_DATA_ROLE_KEYWORDS)

    def test_sap_consultant(self):
        assert matches_role_filter("SAP Consultant", CS_IT_DATA_ROLE_KEYWORDS)

    def test_technology_analyst(self):
        assert matches_role_filter("Technology Analyst", CS_IT_DATA_ROLE_KEYWORDS)

    def test_machine_learning_engineer(self):
        assert matches_role_filter("Machine Learning Engineer", CS_IT_DATA_ROLE_KEYWORDS)

    def test_case_insensitive(self):
        assert matches_role_filter("software ENGINEER", CS_IT_DATA_ROLE_KEYWORDS)

    # --- Roles that should NOT match ---

    def test_branch_manager_excluded(self):
        assert not matches_role_filter("Branch Manager", CS_IT_DATA_ROLE_KEYWORDS)

    def test_sales_executive_excluded(self):
        assert not matches_role_filter("Sales Executive", CS_IT_DATA_ROLE_KEYWORDS)

    def test_teller_excluded(self):
        assert not matches_role_filter("Teller", CS_IT_DATA_ROLE_KEYWORDS)

    def test_personal_banker_excluded(self):
        assert not matches_role_filter("Personal Banker", CS_IT_DATA_ROLE_KEYWORDS)

    def test_relationship_manager_excluded(self):
        assert not matches_role_filter("Relationship Manager", CS_IT_DATA_ROLE_KEYWORDS)

    def test_credit_manager_excluded(self):
        assert not matches_role_filter("Credit Manager", CS_IT_DATA_ROLE_KEYWORDS)

    def test_process_associate_excluded(self):
        assert not matches_role_filter("Process Associate", CS_IT_DATA_ROLE_KEYWORDS)

    # --- Edge cases ---

    def test_empty_role_returns_false(self):
        assert not matches_role_filter("", CS_IT_DATA_ROLE_KEYWORDS)

    def test_empty_keywords_returns_false(self):
        assert not matches_role_filter("Software Engineer", frozenset())

    def test_none_role_returns_false(self):
        assert not matches_role_filter(None, CS_IT_DATA_ROLE_KEYWORDS)
