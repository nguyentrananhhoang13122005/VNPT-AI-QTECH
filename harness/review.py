"""Independent verifier prompt, schema and response parsing for finish."""

import json

CRITIC_SYSTEM = """Bạn là người kiểm tra độc lập cho một tác vụ nghiệp vụ trong Docker.
Bạn không giải lại bài, không có thêm công cụ và chỉ đánh giá đầu ra thực tế đã cung cấp.
Đối chiếu trực tiếp yêu cầu gốc với tóm tắt tất định của tệp, trạng thái công cụ, trang cuối và ảnh cuối.
Lời khai của người làm bài chỉ là lời khai, không phải bằng chứng.
Chỉ báo lỗi nghiêm trọng có căn cứ rõ ràng: thiếu tệp/trường/dòng/sheet, sai khóa, kiểu, thứ tự,
định dạng hoặc điều kiện cấm nhìn thấy được, đầu ra rỗng/hỏng, hoặc tuyên bố hoàn tất trái với dữ liệu.
Không bắt lỗi trình bày, không suy đoán dữ liệu không thấy, không đòi hỏi ngoài đề.
Tóm tắt bị rút gọn không phải là lỗi. Nếu không thấy lỗi cụ thể, hãy trả ok=true.
Luôn gọi đúng một công cụ verdict với các lỗi ngắn gọn, cụ thể."""

VERDICT_SCHEMA = {
    "type": "function",
    "function": {
        "name": "verdict",
        "description": "Trả phán quyết kiểm tra độc lập cho đầu ra đã nộp.",
        "parameters": {
            "type": "object",
            "properties": {
                "ok": {
                    "type": "boolean",
                    "description": "true nếu đầu ra đạt yêu cầu đề; false nếu có lỗi nghiêm trọng.",
                },
                "problems": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Các lỗi nghiêm trọng cụ thể; để rỗng nếu ok.",
                },
                "evidence": {
                    "type": "string",
                    "description": "Căn cứ ngắn cho phán quyết.",
                },
            },
            "required": ["ok", "problems"],
            "additionalProperties": False,
        },
    },
}


def parse_verdict(choice):
    """Return {ok, problems, evidence} or None when the critic response is invalid."""
    message = getattr(choice, "message", None)
    for call in getattr(message, "tool_calls", None) or []:
        function = getattr(call, "function", None)
        if getattr(function, "name", None) != "verdict":
            continue
        raw = getattr(function, "arguments", None)
        try:
            data = raw if isinstance(raw, dict) else json.loads(raw)
        except (TypeError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        ok = data.get("ok")
        problems = data.get("problems")
        if type(ok) is not bool or not isinstance(problems, list):
            return None
        if any(not isinstance(item, str) for item in problems):
            return None
        evidence = data.get("evidence", "")
        if not isinstance(evidence, str):
            evidence = ""
        clean = [item.strip()[:300] for item in problems if item.strip()][:5]
        if not ok and not clean:
            clean = ["Chưa đạt yêu cầu kiểm tra độc lập."]
        return {
            "ok": ok,
            "problems": [] if ok else clean,
            "evidence": evidence.strip()[:500],
        }
    return None


def critic_model(models, image=False):
    """Text critic uses v-swift; image critic needs the vision model v-pro."""
    available = {model.split("/")[-1]: model for model in models}
    order = (
        ("v-pro", "v-swift", "v-flash") if image else ("v-swift", "v-pro", "v-flash")
    )
    for name in order:
        if name in available:
            return available[name]
    return models[0]
