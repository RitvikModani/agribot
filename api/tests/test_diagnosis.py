from __future__ import annotations

import base64
import json

import httpx
import pytest

from app.diagnosis import DIAGNOSIS_SCHEMA, DiagnosisError, GeminiDiagnosis, build_diagnosis_prompt, parse_diagnosis

FINDING = {"problem": "Leaf curl virus", "kind": "disease", "severity": "moderate", "box_2d": [120, 340, 410, 620],
           "advice": "Remove curled leaves and control whitefly.", "active_ingredient": "imidacloprid"}
RESULT = {"plant_present": True, "common_name": "Chilli", "scientific_name": "Capsicum annuum", "health": "diseased",
          "summary": "Upper leaves curled.", "findings": [FINDING]}


def interaction(payload) -> dict:
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return {"status": "completed", "steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}]}


def test_schema_requires_every_field():
    assert set(DIAGNOSIS_SCHEMA["required"]) == set(DIAGNOSIS_SCHEMA["properties"])
    finding = DIAGNOSIS_SCHEMA["properties"]["findings"]["items"]
    assert set(finding["required"]) == set(finding["properties"])


def test_prompt_carries_place_month_and_box_format():
    prompt = build_diagnosis_prompt("Kazipet, Telangana, India", 10)
    assert "Kazipet" in prompt and "Oct" in prompt and "[ymin, xmin, ymax, xmax]" in prompt and "0-1000" in prompt


def test_parse_valid_result():
    out = parse_diagnosis(interaction(RESULT))
    assert out["common_name"] == "Chilli" and out["findings"][0]["box_2d"] == [120, 340, 410, 620]


def test_parse_rejects_missing_fields():
    with pytest.raises(DiagnosisError, match="missing findings"):
        parse_diagnosis(interaction({k: v for k, v in RESULT.items() if k != "findings"}))


def test_parse_rejects_bad_health():
    with pytest.raises(DiagnosisError, match="bad plant_present, health"):
        parse_diagnosis(interaction({**RESULT, "health": "sick"}))


def test_parse_skips_findings_with_bad_enums():
    out = parse_diagnosis(interaction({**RESULT, "findings": [{**FINDING, "severity": "awful"}, FINDING]}))
    assert len(out["findings"]) == 1


def test_parse_clamps_boxes():
    out = parse_diagnosis(interaction({**RESULT, "findings": [{**FINDING, "box_2d": [-5, 10, 1200, 900]}]}))
    assert out["findings"][0]["box_2d"] == [0, 10, 1000, 900]


@pytest.mark.parametrize("box", [[400, 100, 300, 200], [1, 2, 3], "nope", [0, 0, 0, 0]])
def test_parse_drops_unusable_boxes_but_keeps_finding(box):
    out = parse_diagnosis(interaction({**RESULT, "findings": [{**FINDING, "box_2d": box}]}))
    assert out["findings"][0]["box_2d"] is None and out["findings"][0]["problem"] == "Leaf curl virus"


def test_parse_caps_findings_and_text():
    long = {**FINDING, "advice": "x" * 500}
    out = parse_diagnosis(interaction({**RESULT, "findings": [long] * 9}))
    assert len(out["findings"]) == 6 and len(out["findings"][0]["advice"]) == 200


def test_parse_no_plant_empties_findings():
    out = parse_diagnosis(interaction({**RESULT, "plant_present": False, "health": "unclear"}))
    assert out["plant_present"] is False and out["findings"] == []


def test_parse_names_unfinished_and_empty_replies():
    with pytest.raises(DiagnosisError, match="in_progress"):
        parse_diagnosis({"status": "in_progress", "steps": []})
    with pytest.raises(DiagnosisError, match="no text"):
        parse_diagnosis({"status": "completed", "steps": []})


def client(handler, slept: list | None = None) -> GeminiDiagnosis:
    return GeminiDiagnosis("test-key", "gemini-x", timeout=1, transport=httpx.MockTransport(handler),
                           sleep=(slept if slept is not None else []).append)


def counting(*responses):
    """A handler that answers with each response in turn (the last one repeats) and counts the calls."""
    calls = []

    def handler(request):
        calls.append(request)
        r = responses[min(len(calls), len(responses)) - 1]
        if isinstance(r, Exception):
            raise r
        return r
    return handler, calls


OVERLOADED = httpx.Response(503, json={"error": {"code": 503, "status": "UNAVAILABLE", "message": "overloaded"}})


def test_diagnose_retries_once_when_gemini_is_overloaded():
    handler, calls = counting(OVERLOADED, httpx.Response(200, json=interaction(RESULT)))
    slept = []
    assert client(handler, slept).diagnose(b"x", "Kazipet", 10)["common_name"] == "Chilli"
    assert len(calls) == 2 and slept == [1.5]


def test_diagnose_gives_up_after_one_retry():
    handler, calls = counting(OVERLOADED)
    with pytest.raises(DiagnosisError, match="HTTP 503"):
        client(handler).diagnose(b"x", "Kazipet", 10)
    assert len(calls) == 2


def test_diagnose_does_not_retry_quota_errors_or_timeouts():
    quota, quota_calls = counting(httpx.Response(429, json={"error": {"code": 429}}))
    with pytest.raises(DiagnosisError, match="HTTP 429"):
        client(quota).diagnose(b"x", "Kazipet", 10)
    hang, hang_calls = counting(httpx.ReadTimeout("timed out"))
    with pytest.raises(DiagnosisError, match="didn't answer"):
        client(hang).diagnose(b"x", "Kazipet", 10)
    assert len(quota_calls) == 1 and len(hang_calls) == 1


def test_diagnose_sends_image_and_key_in_header():
    seen = {}

    def reply(request):
        seen["key"] = request.headers["x-goog-api-key"]
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=interaction(RESULT))

    out = client(reply).diagnose(b"\xff\xd8jpeg", "Kazipet", 10)
    image = seen["body"]["input"][1]
    assert out["common_name"] == "Chilli"
    assert image == {"type": "image", "data": base64.b64encode(b"\xff\xd8jpeg").decode(), "mime_type": "image/jpeg"}
    assert seen["body"]["generation_config"] == {"thinking_level": "minimal"}
    assert seen["key"] == "test-key" and "test-key" not in seen["url"]


def test_diagnose_timeout_says_so():
    def hang(request):
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(DiagnosisError, match="didn't answer within 1 s"):
        client(hang).diagnose(b"x", "Kazipet", 10)


def test_diagnose_http_error_is_safe():
    def limited(request):
        return httpx.Response(429, json={"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "quota"}})

    with pytest.raises(DiagnosisError, match="HTTP 429") as caught:
        client(limited).diagnose(b"x", "Kazipet", 10)
    assert "test-key" not in str(caught.value)


# ── Gemini never tells a farmer what to spray (docs/SAFETY.md). It isn't a registered source, and a wrong or
# banned chemical, or a wrong dose, hurts the person spraying as well as the crop.

def test_prompt_forbids_chemicals_and_doses():
    prompt = build_diagnosis_prompt("Warangal, Telangana, India", 10).lower()
    assert "active ingredient" not in prompt.replace("do not name any active ingredient", "")
    assert "do not name any" in prompt and "dose" in prompt


def test_schema_no_longer_asks_for_an_ingredient():
    finding = DIAGNOSIS_SCHEMA["properties"]["findings"]["items"]
    assert "active_ingredient" not in finding["properties"]


def test_parse_drops_the_ingredient_gemini_sends_anyway():
    out = parse_diagnosis(interaction(RESULT))
    assert "active_ingredient" not in out["findings"][0]


@pytest.mark.parametrize("advice", [
    "Spray imidacloprid 0.3 ml per litre.",
    "Apply mancozeb at 2.5 g/l every 10 days.",
    "Use a copper fungicide.",
    "Treat with neem oil.",
    "Spray dicofol to control mites.",
    "Apply Carbendazim 50% WP.",
    "Use any systemic insecticide.",
    "Apply 2 ml/L of a miticide.",
])
def test_chemical_advice_is_replaced_with_a_kvk_line(advice):
    from app.diagnosis import SAFE_ADVICE
    out = parse_diagnosis(interaction({**RESULT, "findings": [{**FINDING, "advice": advice}]}))
    assert out["findings"][0]["advice"] == SAFE_ADVICE
    assert "KVK" in SAFE_ADVICE


def test_non_chemical_advice_is_kept():
    out = parse_diagnosis(interaction(RESULT))
    assert out["findings"][0]["advice"] == "Remove curled leaves and control whitefly."


def test_chemicals_in_the_summary_are_removed_too():
    from app.diagnosis import SAFE_ADVICE
    out = parse_diagnosis(interaction({**RESULT, "summary": "Blight; spray chlorothalonil now."}))
    assert out["summary"] == SAFE_ADVICE
