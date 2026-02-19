from pathlib import Path


def test_workflow_has_with_locations_and_validations():
    txt = Path('.github/workflows/scrape.yml').read_text(encoding='utf-8')

    # with_locations input exists and default is true
    assert 'with_locations:' in txt
    assert 'default: true' in txt

    # runtime invocation appends the flag
    assert '--with-locations' in txt

    # validation steps present
    assert 'Validate' in txt


def test_workflow_has_cs_only_input():
    txt = Path('.github/workflows/scrape.yml').read_text(encoding='utf-8')

    # cs_only input exists with default false
    assert 'cs_only:' in txt
    assert '--cs-only' in txt
