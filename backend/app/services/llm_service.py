import threading
import time
import json
import re
import httpx
import openai
from openai import OpenAI
from app.config import settings


class LLMUnavailableError(Exception):
    """Raised when LM Studio is unreachable or misconfigured.
    Message is plain Vietnamese, safe to show directly to the user."""
    pass


def _wrap_llm_call(fn):
    """Translate low-level OpenAI SDK errors (from calling LM Studio) into a
    clear, actionable message — instead of a raw connection traceback."""
    try:
        return fn()
    except openai.APIConnectionError:
        raise LLMUnavailableError(
            "Không thể kết nối tới LM Studio (http://localhost:1234). "
            "Kiểm tra LM Studio đã mở, đã load model và đã bấm Start Server chưa."
        )
    except (openai.NotFoundError, openai.BadRequestError) as e:
        raise LLMUnavailableError(
            f"LM Studio không nhận model '{settings.lmstudio_model}'. "
            f"Kiểm tra tên model đang load trong LM Studio có khớp với LMSTUDIO_MODEL trong file .env không. "
            f"(Chi tiết: {e})"
        )


class LLMService:
    def __init__(self):
        self.client = OpenAI(
            base_url=settings.lmstudio_base_url,
            api_key=settings.lmstudio_api_key,
            # Fail fast if LM Studio isn't reachable (connect=5s) instead of the SDK's
            # default ~10min timeout; read=120s stays generous for slow/CPU generation.
            # max_retries=0 — retrying a refused local connection only adds delay, no benefit.
            timeout=httpx.Timeout(connect=5.0, read=120.0, write=10.0, pool=5.0),
            max_retries=0,
        )
        # Serialize all LLM calls: local models (LM Studio) process one request
        # at a time anyway. Without this lock, concurrent background graph extractions
        # submit multiple requests simultaneously and overflow the model's KV cache,
        # causing "Context size has been exceeded" errors.
        self._lock = threading.Lock()

    def _chat_messages(self, question: str, context: str) -> list[dict]:
        system_prompt = (
            "Bạn là trợ lý AI trả lời dựa trên tài liệu được cung cấp.\n\n"
            "Quy tắc:\n"
            "- Chỉ sử dụng thông tin trong Context.\n"
            "- Nếu Context không đủ thông tin, nói rõ: \"Tôi chưa tìm thấy thông tin này trong tài liệu.\"\n"
            "- Không tự bịa thông tin ngoài tài liệu.\n"
            "- Trả lời bằng tiếng Việt, rõ ràng, ngắn gọn.\n"
            "- Chỉ dùng LaTeX inline ($...$) khi đơn vị có ký hiệu mũ hoặc ký tự đặc biệt "
            "(ví dụ: $x10^3/ml$, $x10^{12}/L$, $\\mu mol/L$). "
            "KHÔNG dùng LaTeX cho ngày giờ, số kết quả thông thường, hoặc đơn vị đơn giản như mmol/L, g/L, %.\n"
            "- Khi trả lời về kết quả xét nghiệm, luôn bao gồm ĐẦY ĐỦ: thời gian, tên xét nghiệm, kết quả, đơn vị, "
            "và khoảng tham chiếu bình thường nếu có trong Context."
        )
        user_prompt = f"Context:\n{context}\n\nCâu hỏi:\n{question}"
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_prompt},
        ]

    def generate(self, question: str, context: str) -> tuple[str, float]:
        start_time = time.perf_counter()
        with self._lock:
            response = _wrap_llm_call(lambda: self.client.chat.completions.create(
                model=settings.lmstudio_model,
                messages=self._chat_messages(question, context),
                temperature=0.0,
                max_tokens=1024
            ))
        elapsed_time = time.perf_counter() - start_time
        answer = response.choices[0].message.content
        print(f"[LLM] generation_time={elapsed_time:.2f}s", flush=True)
        return answer, elapsed_time

    def generate_stream(self, question: str, context: str):
        """Yield (token: str, elapsed: float|None).
        Each token chunk has elapsed=None; the final sentinel has token='' and elapsed=total_sec.
        Raises LLMUnavailableError immediately if LM Studio is unreachable or
        misconfigured — before any token is yielded.
        """
        start_time = time.perf_counter()
        with self._lock:
            response = _wrap_llm_call(lambda: self.client.chat.completions.create(
                model=settings.lmstudio_model,
                messages=self._chat_messages(question, context),
                temperature=0.0,
                max_tokens=1024,
                stream=True
            ))
            for chunk in response:
                delta = chunk.choices[0].delta.content
                if delta:
                    yield delta, None
        elapsed = time.perf_counter() - start_time
        print(f"[LLM] stream generation_time={elapsed:.2f}s", flush=True)
        yield "", elapsed


    _EXTRACT_SYSTEM = None  # cached after first build

    def _build_extract_system(self) -> str:
        if self._EXTRACT_SYSTEM:
            return self._EXTRACT_SYSTEM
        from app.vocab import ENTITY_TYPES, RELATION_TYPES
        LLMService._EXTRACT_SYSTEM = (
            "Bạn là hệ thống trích xuất thông tin y tế từ văn bản tiếng Việt.\n"
            "Nhiệm vụ: Trích xuất các thực thể (entities) và mối quan hệ (relations) từ đoạn văn bản.\n\n"
            f"LOẠI THỰC THỂ được phép:\n{', '.join(ENTITY_TYPES)}\n\n"
            f"LOẠI MỐI QUAN HỆ được phép:\n{', '.join(RELATION_TYPES)}\n\n"
            'Định dạng trả về JSON:\n'
            '{"entities": [{"name": "<tên>", "type": "<loại>"}], '
            '"relations": [{"subject": "<tên>", "relation": "<loại>", "object": "<tên>", '
            '"evidence": "<câu bằng chứng>", "confidence": 0.9}]}\n\n'
            "Quy tắc:\n"
            "- Chỉ dùng entity type và relation type đã liệt kê\n"
            "- subject và object PHẢI là TÊN CHÍNH XÁC của entity đã có trong danh sách entities\n"
            "- confidence: 0.9 nếu quan hệ nêu trực tiếp, 0.7 nếu ngụ ý rõ, 0.5 nếu suy luận\n"
            "- Mỗi cặp entity chỉ cần 1 relation mạnh nhất\n"
            "- Nếu không có thực thể hoặc quan hệ, trả về danh sách rỗng\n"
            "- Trả về JSON hợp lệ, KHÔNG có markdown, KHÔNG có giải thích"
        )
        return LLMService._EXTRACT_SYSTEM

    def extract_entities(self, chunk_text: str, chunk_id: str = "") -> dict:
        """Extract medical entities and relations from text. Returns {entities, relations}.

        Retries up to 3 times on JSON parse failure.  After a successful parse,
        relations whose subject/object do not match any extracted entity name are
        dropped — this prevents phantom nodes caused by LLM naming inconsistencies.
        """
        system_prompt = self._build_extract_system()
        empty = {"entities": [], "relations": []}

        # Each retry cuts the input by a third to avoid context overflow.
        # Limits: attempt 0 → 3000 chars, attempt 1 → 2000, attempt 2 → 1200.
        char_limits = [3000, 2000, 1200]

        for attempt in range(3):
            limit = char_limits[attempt]
            try:
                with self._lock:
                    response = self.client.chat.completions.create(
                        model=settings.lmstudio_model,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user",   "content": f"Văn bản:\n{chunk_text[:limit]}"}
                        ],
                        temperature=0.0,
                        max_tokens=2000,
                    )
                content = response.choices[0].message.content or ""
                parsed = self._parse_json_response(content, default=None)

                if parsed is None:
                    print(
                        f"[LLM] extract_entities JSON parse failed "
                        f"(chunk={chunk_id}, attempt={attempt + 1}/3)",
                        flush=True
                    )
                    continue  # retry

                entities  = [e for e in parsed.get("entities",  []) if e.get("name") and e.get("type")]
                relations = parsed.get("relations", [])

                # Drop relations whose endpoints are not in the extracted entity set.
                # This prevents the LLM's naming inconsistencies from creating
                # dangling/phantom nodes in Neo4j.
                known = {str(e["name"]).strip() for e in entities}
                valid_relations = [
                    r for r in relations
                    if str(r.get("subject", "")).strip() in known
                    and str(r.get("object",  "")).strip() in known
                ]
                dropped = len(relations) - len(valid_relations)
                if dropped:
                    print(
                        f"[LLM] extract_entities dropped {dropped} relations "
                        f"with unknown endpoints (chunk={chunk_id})",
                        flush=True
                    )

                return {"entities": entities, "relations": valid_relations}

            except Exception as e:
                print(
                    f"[LLM] extract_entities error "
                    f"(chunk={chunk_id}, attempt={attempt + 1}/3): {e}",
                    flush=True
                )

        print(f"[LLM] extract_entities giving up after 3 attempts (chunk={chunk_id})", flush=True)
        return empty

    def normalize_entities(self, entities_by_type: dict[str, list[str]]) -> list[dict]:
        """Group entity names referring to the same concept. Returns list of {canonical, aliases}."""
        groups: list[dict] = []
        for entity_type, names in entities_by_type.items():
            if len(names) < 3:
                continue
            system_prompt = (
                f"Bạn là chuyên gia y tế tiếng Việt. Nhóm các tên '{entity_type}' sau đây "
                "CHỈ KHI chúng là tên gọi khác nhau của CÙNG MỘT thực thể cụ thể.\n\n"
                'Trả về JSON: {"groups": [{"canonical": "<tên chuẩn>", "aliases": ["<tên khác>"]}]}\n\n'
                "Quy tắc NGHIÊM NGẶT:\n"
                "- Chỉ nhóm khi là CHỮ VIẾT TẮT hoặc TÊN THAY THẾ rõ ràng của cùng một thực thể\n"
                "  Ví dụ hợp lệ: 'T2DM' = 'Đái tháo đường type 2', 'Aspirin' = 'Axit acetylsalicylic'\n"
                "- KHÔNG nhóm các thực thể chỉ cùng nhóm/loại nhưng là thực thể riêng biệt\n"
                "- KHÔNG nhóm khi không chắc chắn 100%\n"
                "- Khi nghi ngờ → KHÔNG nhóm, giữ nguyên hai tên riêng biệt\n"
                '- Nếu không có nhóm nào chắc chắn, trả về {"groups": []}\n'
                "- Trả về JSON hợp lệ, KHÔNG có markdown, KHÔNG có giải thích"
            )
            names_text = "\n".join(f"- {n}" for n in names)
            for attempt in range(2):
                try:
                    with self._lock:
                        response = self.client.chat.completions.create(
                            model=settings.lmstudio_model,
                            messages=[
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": f"Danh sách tên:\n{names_text}"}
                            ],
                            temperature=0.0,
                            max_tokens=800
                        )
                    content = response.choices[0].message.content or ""
                    result = self._parse_json_response(content, default=None)
                    if result is None:
                        print(f"[LLM] normalize_entities JSON parse failed (type={entity_type}, attempt={attempt+1}/2)", flush=True)
                        continue
                    groups.extend(result.get("groups", []))
                    break
                except Exception as e:
                    print(f"[LLM] normalize_entities error (type={entity_type}, attempt={attempt+1}/2): {e}", flush=True)
        return groups

    def extract_entity_names_simple(self, question: str) -> list[str]:
        """Lightweight entity name extraction for query time. Returns list[str]."""
        from app.vocab import ENTITY_TYPES
        system_prompt = (
            "Trích xuất tên các thực thể y tế từ câu hỏi tiếng Việt.\n"
            f"Loại thực thể: {', '.join(ENTITY_TYPES)}\n\n"
            'Trả về JSON: {"entities": ["<tên 1>", "<tên 2>"]}\n'
            'Nếu không có: {"entities": []}\n'
            "Chỉ trả về JSON thuần túy."
        )
        try:
            with self._lock:
                response = self.client.chat.completions.create(
                    model=settings.lmstudio_model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": question}
                    ],
                    temperature=0.0,
                    max_tokens=200
                )
            content = response.choices[0].message.content or ""
            result = self._parse_json_response(content, default={"entities": []})
            return [str(e) for e in result.get("entities", []) if e]
        except Exception as e:
            print(f"[LLM] extract_entity_names_simple error: {e}", flush=True)
            return []

    def _parse_json_response(self, content: str, default):
        """Parse JSON from LLM response, handling markdown code blocks.

        Returns `default` (which callers pass as None to distinguish parse failure
        from an intentionally empty result) when all parse attempts fail.
        """
        # Strip markdown code fences
        match = re.search(r'```(?:json)?\s*([\s\S]*?)```', content)
        if match:
            content = match.group(1)

        # Attempt 1: parse the whole stripped string
        try:
            return json.loads(content.strip())
        except json.JSONDecodeError:
            pass

        # Attempt 2: find outermost { } or [ ] and parse that slice
        for open_ch, close_ch in [('{', '}'), ('[', ']')]:
            start = content.find(open_ch)
            end   = content.rfind(close_ch)
            if start != -1 and end > start:
                try:
                    return json.loads(content[start:end + 1])
                except json.JSONDecodeError:
                    pass

        # Attempt 3: repair truncated {"entities":[...], "relations":[...]} JSON.
        # When max_tokens is hit mid-output, the last object in the array is incomplete.
        # Find the last well-formed inner object (rfind '}') and close the structure.
        repaired = self._repair_truncated_entity_json(content)
        if repaired is not None:
            try:
                return json.loads(repaired)
            except json.JSONDecodeError:
                pass

        # All attempts failed
        preview = content[:120].replace("\n", " ")
        print(f"[LLM] _parse_json_response: could not parse JSON. preview='{preview}'", flush=True)
        return default

    @staticmethod
    def _repair_truncated_entity_json(content: str) -> str | None:
        """Close a truncated {"entities": [...], "relations": [...]} at the last complete object."""
        start = content.find('{')
        if start == -1:
            return None
        fragment = content[start:]
        if '"entities"' not in fragment:
            return None
        last_brace = fragment.rfind('}')
        if last_brace == -1:
            return None
        truncated = fragment[:last_brace + 1].rstrip().rstrip(',')
        rel_pos = fragment.find('"relations"')
        if rel_pos != -1 and rel_pos < last_brace:
            return truncated + ']}'
        return truncated + '], "relations": []}'


llm_service = LLMService()