"""Exercise the running local_demo.py instance over HTTP, one stage at a time."""

import json
import sys
import time

import httpx
from docx import Document
from local_demo import ADMIN, EMAIL, HOME
from PIL import Image, ImageDraw, ImageFont

stage = int(sys.argv[1])
state = HOME / "run.json"
s = json.loads(state.read_text()) if state.exists() else {}
client = httpx.Client(base_url="http://127.0.0.1:8000/api/", timeout=120, trust_env=False)


def call(route, method="GET", **kw):
    response = client.request(method, route, **kw)
    if not response.is_success:
        raise RuntimeError(f"{route}: {response.status_code} {response.text[:650]}")
    return response.json()


def post(route, **kw):
    return call(route, "POST", **kw)


def save(**kw):
    s.update(kw)
    state.write_text(json.dumps(s))


assert call("system/ready")["ready"]
assert call("system/health")["degraded_mode"]
auth = post("auth/login", json={"email": EMAIL, "password": (HOME / "password.txt").read_text()})
client.headers["Authorization"] = "Bearer " + auth["access_token"]
assert call("auth/me")["email"] == EMAIL
if stage == 1:
    assert httpx.get("http://127.0.0.1:5173/", trust_env=False).is_success
    s.clear()
    save(pid=post("projects", json={"name": "River Festival 2027 - end-to-end review"})["id"])
    image = Image.new("RGB", (1100, 280), "white")
    ImageDraw.Draw(image).text(
        (45, 70), "RIVER FESTIVAL 2027", font=ImageFont.load_default(size=78), fill="#14274C"
    )
    path = HOME / "festival.png"
    image.save(path)
    asset = post(
        "media/upload",
        data=dict(
            project_id=s["pid"],
            title="River Festival",
            release_date="2027-02-10",
            territories="India",
            platforms="YouTube",
        ),
        files={"file": (path.name, path.read_bytes(), "image/png")},
    )
    save(aid=asset["id"])
    for _ in range(60):
        media = call("media/" + s["aid"])
        if media.get("content_profile"):
            break
        time.sleep(1)
    profile = media["content_profile"]
    elements = profile["detected_elements"]
    print(media["status"], str(elements)[:480])
    assert "RIVER FESTIVAL" in str(elements).upper()
    save(element=elements[0]["asset_id"])
    assert call("projects/" + s["pid"])["media_count"] == 1
    print("PASS 1", s["pid"])

if stage == 2:
    terms = (
        "Owner: River Studio. Grant of license. River Studio grants "
        "the right to display RIVER FESTIVAL 2027 on YouTube. Territory: Canada. "
        "From 2027-01-01 to 2027-12-31. Commercial use permitted."
    )
    if "cid" not in s or s.get("terms") != terms:
        doc = Document()
        doc.add_paragraph(terms)
        path = HOME / "license.docx"
        doc.save(path)
        contract = post(
            "contracts/upload",
            data=dict(project_id=s["pid"], title="River Studio license"),
            files={"file": (path.name, path.read_bytes())},
        )
        save(cid=contract["id"], terms=terms)
    base = "contracts/" + s["cid"]
    analysis = post(base + "/analyze")
    clause = analysis["clauses"][0]
    print(clause['owner'],clause['territory'],clause['end_date'])
    assert clause["territory"] == "Canada" and "youtube" in str(clause["permitted_media"]).lower()
    assert clause["end_date"] == "2027-12-31"
    save(clause=clause["clause_id"])
    assert clause["owner"] == "River Studio"
    assert client.post(base + "/confirm", json={"confirm_all_remaining": True}).status_code == 403
    approver = post(
        "auth/login", json={"email": ADMIN, "password": (HOME / "approver.txt").read_text()}
    )
    client.headers["Authorization"] = "Bearer " + approver["access_token"]
    confirmed = post(base + "/confirm", json={"confirm_all_remaining": True})
    print(confirmed.get("kb_sync_status"))
    assert confirmed["kb_sync_status"] == "synced"
    print("PASS 2")

if stage == 3:
    result = post(
        "rights/verify",
        json=dict(
            project_id=s["pid"], asset_id=s["aid"], element_clauses={s["element"]: [s["clause"]]}
        ),
    )
    print(result['overall_status'])
    save(request=result["request_id"])
    rights = call("rights/" + s["request"])
    assert "territor" in str(rights["flags"]).lower()
    assert s["clause"] in str(rights["flags"])
    summary = call("projects/" + s["pid"])
    print(summary["clearance_status"], summary["open_flags_count"])
    assert summary["open_flags_count"] > 0 and not rights["outdated"]
    print("PASS 3")

if stage == 4:
    path = HOME / "comments.csv"
    path.write_text(
        "id,text,timestamp,likes\n1,Great music,2027-02-10,12\n"
        "2,Love the music,2027-02-10,6\n3,Bad audio,2027-02-11,3\n"
        "4,Terrible audio,2027-02-11,1\n5,Festival,,0\n",
        encoding="utf8",
    )

    def analyze():
        return post(
            "audience/analyze",
            data=dict(
                project_id=s["pid"], asset_id=s["aid"], source="csv", title="Festival feedback"
            ),
            files={"file": (path.name, path.read_bytes(), "text/csv")},
        )

    a = analyze()
    print(
        {
            k: a.get(k)
            for k in [
                "dataset_size",
                "topics",
                "engagement",
                "sentiment_distribution",
                "trend",
                "suggestions",
                "limitations",
            ]
        }
    )
    save(insight=a["insight_id"])
    assert a["dataset_size"] == 5 and a["engagement"]["comment_likes"] == 22
    assert len(a["trend"]) == 2
    assert (
        a["sentiment_distribution"]["positive"] == 40
        and a["sentiment_distribution"]["negative"] == 40
    )
    assert a["topics"] and a["suggestions"]
    duplicate = analyze()
    assert len(call("audience/" + duplicate["content_id"] + "/history")) == 1
    save(insight=duplicate["insight_id"])
    print("PASS 4")

if stage == 5:
    query = dict(
        project_id=s["pid"],
        query="What territory restrictions apply to India?",
        source_type="rights_verification",
    )
    chat = post("ai/chat", json=query)
    print(chat["answer"][:450], chat.get("retrieval_audit"))
    assert chat["cited_sources"] and chat["recommendations"]
    assert "India" in chat["answer"] and "Canada" in chat["answer"]
    ids = {c["chunk_id"] for c in chat["cited_sources"]}
    assert set(chat["recommendations"][0]["supporting_evidence_ids"]) <= ids
    save(evidence=list(ids))
    missing = post("ai/chat", json={**query, "query": "What are the spacecraft specifications?"})
    assert missing["insufficient_evidence"] and not missing["cited_sources"]
    print("PASS 5")

if stage == 6:
    import pymupdf

    dashboard = call("projects/" + s["pid"])
    assert dashboard["audience_summary"]["dataset_size"] == 5
    assert dashboard["clearance_status"] == "Restricted"
    for fmt in ["docx", "pdf"]:
        report = post(
            "reports/generate",
            json=dict(
                project_id=s["pid"],
                asset_id=s["aid"],
                format=fmt,
                verification_request_id=s["request"],
                insight_id=s["insight"],
            ),
        )
        print(fmt, report["download_url"], report["rag_source_ids"])
        assert s["cid"] in report["contract_ids"] and set(s["evidence"]) <= set(
            report["rag_source_ids"]
        )
        data = client.get(report["download_url"].removeprefix("/api/"))
        data.raise_for_status()
        path = HOME / ("review." + fmt)
        path.write_bytes(data.content)
        if fmt == "docx":
            body = " ".join(p.text for p in Document(path).paragraphs)
        else:
            with pymupdf.open(path) as pdf:
                body = " ".join(page.get_text() for page in pdf)
        body = " ".join(body.lower().split())
        print(len(body), body[:150])
        assert "doc=none" not in body and "intended use: {" not in body
        assert body.count("evidence ids:") == 1
        assert all(cid in body for cid in s["evidence"])
        for term in ["restricted", "canada", "india", "music", "audio", "review"]:
            assert term in body, term
    print("PASS 6")
