"""Release coverage must be supported by applicable reviewed grants."""

from typing import Any

import pytest

from app.agents.rights_verify import RightsVerificationAgent

GRANT = dict(
    clause_id="g",
    document_id="doc",
    owner="Studio",
    territory="India",
    permitted_media=["YouTube"],
    text_span="Licence",
    source_page=2,
    start_date="2025-01-01",
    end_date="2027-01-01",
    commercial_rights=True,
    review_status="confirmed",
)
PLAN = dict(
    request_id="r",
    asset_id="a",
    detected_assets=[dict(asset_id="clip", asset_type="footage", timestamp_range="0-5")],
    element_clauses={"clip": ["g"]},
    territories=["India"],
    platforms=["YouTube"],
    publication_date="2026-01-01",
    commercial=True,
    modification_planned=False,
    inventory_complete=True,
)


async def verify(terms: dict[str, Any], **plan: Any) -> dict[str, Any]:
    agent = object.__new__(RightsVerificationAgent)
    return await agent._node_rule_verification({**PLAN, "clauses": [GRANT | terms], **plan})


@pytest.mark.parametrize(
    ("terms", "plan", "expected"),
    [
        ({}, {}, "Clear based on available records"),
        ({}, {"clauses": [], "element_clauses": {}}, "Missing information"),
        ({"end_date": "2025-12-31"}, {}, "Expired licence"),
        ({"start_date": "2026-01-02"}, {}, "Restricted"),
        (
            {"start_date": "2026-01-01", "end_date": "2026-01-01"},
            {},
            "Clear based on available records",
        ),
        ({}, {"territories": ["India", "Canada"]}, "Restricted"),
        ({}, {"platforms": ["YouTube", "TV"]}, "Restricted"),
        ({"territory": "Russia"}, {"territories": ["US"]}, "Restricted"),
        ({"territory": "Worldwide except India"}, {}, "Restricted"),
        ({"text_span": "Music only"}, {"element_clauses": {}}, "Missing information"),
        ({"commercial_rights": False}, {}, "Restricted"),
        ({"modification_rights": False}, {"modification_planned": True}, "Restricted"),
        ({"commercial_rights": None}, {}, "Missing information"),
        ({}, {"commercial": None}, "Missing information"),
        ({"exclusivity": "exclusive"}, {}, "Potential conflict"),
        ({"territory": "Worldwide, excluding India"}, {}, "Restricted"),
        ({"owner": None}, {}, "Missing information"),
        ({"territory": None}, {}, "Missing information"),
        ({"permitted_media": []}, {}, "Missing information"),
        ({"review_status": "extracted"}, {}, "Missing information"),
        ({"restrictions": "Prior approval required"}, {}, "Potential conflict"),
        ({}, {"inventory_complete": False}, "Missing information"),
        ({}, {"detected_assets": []}, "Missing information"),
        ({}, {"publication_date": None}, "Missing information"),
        ({}, {"territories": []}, "Missing information"),
        ({}, {"platforms": []}, "Missing information"),
    ],
)
async def test_release(terms: dict[str, Any], plan: dict[str, Any], expected: str) -> None:
    result = await verify(terms, **plan)
    assert result["overall_status"] == expected
    if expected == "Restricted":
        assert result["flags"][0]["evidence"]["page"] == 2
        assert result["flags"][0]["evidence"]["media_timestamp"] == "0-5"


async def test_complementary_grants_do_not_create_cross_product_rights() -> None:
    plan = dict(
        clauses=[
            GRANT,
            GRANT | dict(clause_id="b", territory="Canada"),
            GRANT | dict(clause_id="old", end_date="2025-03-01"),
        ],
        territories=["India", "Canada"],
        element_clauses={"clip": ["g", "b"]},
    )
    assert (await verify({}, **plan))["flags"] == []
    plan["clauses"][1]["permitted_media"] = ["TV"]
    result = await verify({}, **plan, platforms=["YouTube", "TV"])
    assert result["overall_status"] == "Restricted"
    assert "Canada" in str(result["flags"])
    assert "India" in str(result["flags"])
    assert "old" not in str(result["flags"])


async def test_unlinked_element_needs_review() -> None:
    result = await verify({}, detected_assets=[*PLAN["detected_assets"], dict(asset_id="other")])
    assert [f["asset_id"] for f in result["flags"]] == ["other"]
