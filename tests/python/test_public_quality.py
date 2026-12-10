from datetime import date
import json

import jsonschema
import pytest
import yaml

from scripts.check_public_quality import (
    HISTORICAL_PROVENANCE_FILES, ROOT, fences_balanced, historical_provenance_errors, normalize_yaml_dates, validate,
)


@pytest.mark.parametrize('text', ['```python\nx=1\n~~~\n', '````python\nx=1\n```\n'])
def test_mismatched_commonmark_fences_remain_unclosed(text):
    assert not fences_balanced(text)


def test_a_longer_matching_closer_is_valid():
    assert fences_balanced('```python\nx=1\n````\n')


def test_valid_unquoted_cff_date_passes_the_official_schema():
    citation = yaml.safe_load((ROOT / 'CITATION.cff').read_text())
    citation['date-released'] = date(2026, 10, 13)
    schema = json.loads((ROOT / 'schemas/citation-1.2.0.schema.json').read_text())
    jsonschema.Draft7Validator(schema, format_checker=jsonschema.FormatChecker()).validate(normalize_yaml_dates(citation))


def test_removing_a_transient_file_does_not_block_cleanup():
    deleted = ROOT / 'tmp/__pycache__/deleted.pyc'
    assert not deleted.exists()
    assert not any('committed transient' in error for error in validate([deleted]))


def test_sealed_research_reports_require_original_bytes(tmp_path):
    seals = {
        'docs/maintenance/integrity/historical_records.json',
        'research/phase2/manifests/package_sha256.json',
        'research/ppas/evidence_manifest.json',
    }
    for relative in HISTORICAL_PROVENANCE_FILES | seals:
        copy = tmp_path / relative
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes((ROOT / relative).read_bytes())
    assert historical_provenance_errors(tmp_path) == []

    relative = 'research/phase2/reports/STORAGE_AUDIT.md'
    report = tmp_path / relative
    report.write_bytes(report.read_bytes() + b'\n')
    assert historical_provenance_errors(tmp_path) == ['historical provenance content changed: ' + relative]
