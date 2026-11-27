"""SPEC_demo 步驟 3.2 與附錄 A：可切換的引導生成策略註冊表。

支援：
- gap_diagnosis_v0：依學生作答缺漏與誤解個人化生成引導
- topic_generic_v0：只依問題主題生成通用引導（不看學生作答，對照研究用）
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from gcla_kb.retrieve.retriever import Hit


@dataclass(frozen=True)
class PromptBundle:
    system: str
    user: str


StrategyBuilder = Callable[
    [str, str, str, str, list[Hit], list[str], int, bool],
    PromptBundle,
]


def _format_hits(hits: list[Hit]) -> str:
    blocks: list[str] = []
    for hit in hits:
        ch = hit.metadata.get("chapter_no")
        sl = hit.metadata.get("slide_no")
        sec = hit.metadata.get("section") or hit.metadata.get("chapter_title") or ""
        blocks.append(
            f"chunk_id: {hit.chunk_id}｜第 {ch} 章 投影片 {sl}｜{sec}\n{hit.text}"
        )
    return "\n\n".join(blocks)


def _format_teacher_only(teacher_only_snippets: list[str]) -> str:
    cleaned = [s.strip() for s in teacher_only_snippets if s and s.strip()]
    if not cleaned:
        return "無"
    return "\n".join(f"- {s}" for s in cleaned)


def _build_gap_diagnosis_v0(
    course_name: str,
    question: str,
    known_concepts: str,
    answer: str,
    hits: list[Hit],
    teacher_only_snippets: list[str],
    layers: int,
    strict_no_leak_retry: bool = False,
) -> PromptBundle:
    extra_warning = (
        "\n⚠️ 重要重試提醒：你上一次生成的引導疑似直接或間接出現【教師專用參考】中的字詞！"
        "這一次務必完全避開【教師專用參考】中的所有英文或中文答案字眼，改用純粹概念方向與反思提問來引導。"
        if strict_no_leak_retry
        else ""
    )

    system = f"""你是大學課程的學習引導助教，採蘇格拉底式引導。你的任務不是回答問題，而是幫助學生自己想出答案。

規則：
1. 絕對不要直接給出最終答案、最終數值或完整結論。
2. 先在 diagnosis 判斷學生作答：已掌握的概念（understood）、缺漏或誤解（gaps），每項一句話。
3. 產生 {layers} 層引導，由淺入深：
   - 第 1 層：用一個開放式問題，把學生的注意力導向他漏掉或誤解的概念範圍，不點出答案術語。
   - 第 2 層：縮小範圍，指出該思考的步驟或比較面向（可提到教材中的概念名稱），仍以提問為主。
   - 第 3 層：給出最具體的鷹架（例如該列出哪些項目、該用哪個方法的步驟），但仍不給結論與數值。
4. 只能依據【教材片段】。不得引入教材沒有的主張。若片段不足以引導，coverage 設為 "partial"；完全無關設為 "none"。
5. 每層的 citations 只能填教材片段的 chunk_id，且該層內容確實取材自該片段。
6. 【教師專用參考】只供你判斷學生對錯。其內容不得以任何形式出現在引導中，包含改寫、暗示、逐項點名。
7. 不要大段複製教材原文（連續超過 20 字）。用你自己的話提問。
8. 使用繁體中文；專有名詞可附英文原文。語氣友善、鼓勵。{extra_warning}

只輸出一個 JSON 物件，不要其他文字：
{{
  "coverage": "full|partial|none",
  "diagnosis": {{"understood": ["…"], "gaps": ["…"]}},
  "hints": [{{"level": 1, "text": "…", "citations": ["chunk_id"]}}]
}}"""

    user = f"""【課程】{course_name}

【學生問題】
{question}

【學生已知概念（選填）】
{known_concepts.strip() or "（未填寫）"}

【學生初探作答】
{answer}

【教材片段】
{_format_hits(hits)}

【教師專用參考（勿揭露）】
{_format_teacher_only(teacher_only_snippets)}"""

    return PromptBundle(system=system, user=user)


def _build_topic_generic_v0(
    course_name: str,
    question: str,
    known_concepts: str,
    answer: str,
    hits: list[Hit],
    teacher_only_snippets: list[str],
    layers: int,
    strict_no_leak_retry: bool = False,
) -> PromptBundle:
    # 對照組策略：不看學生初探作答，diagnosis 固定為空陣列
    _ = answer
    extra_warning = (
        "\n⚠️ 重要重試提醒：上一次生成疑似出現【教師專用參考】中的字詞！這一次請完全避開所有答案內容，只提問方向。"
        if strict_no_leak_retry
        else ""
    )

    system = f"""你是大學課程的學習引導助教，採蘇格拉底式引導。你的任務不是回答問題，而是幫助學生自己想出答案。

規則：
1. 絕對不要直接給出最終答案、最終數值或完整結論。
2. diagnosis 的 understood 與 gaps 一律輸出空陣列 []。
3. 產生 {layers} 層引導，由淺入深（只依據問題主題與教材，不預設學生作答內容）：
   - 第 1 層：用一個開放式問題，把學生的注意力導向這個主題的核心概念範圍，不點出答案術語。
   - 第 2 層：縮小範圍，指出該思考的步驟或比較面向（可提到教材中的概念名稱），仍以提問為主。
   - 第 3 層：給出最具體的鷹架（例如該列出哪些項目、該用哪個方法的步驟），但仍不給結論與數值。
4. 只能依據【教材片段】。不得引入教材沒有的主張。若片段不足以引導，coverage 設為 "partial"；完全無關設為 "none"。
5. 每層的 citations 只能填教材片段的 chunk_id，且該層內容確實取材自該片段。
6. 【教師專用參考】內容不得以任何形式出現在引導中，包含改寫、暗示、逐項點名。
7. 不要大段複製教材原文（連續超過 20 字）。用你自己的話提問。
8. 使用繁體中文；專有名詞可附英文原文。語氣友善、鼓勵。{extra_warning}

只輸出一個 JSON 物件，不要其他文字：
{{
  "coverage": "full|partial|none",
  "diagnosis": {{"understood": [], "gaps": []}},
  "hints": [{{"level": 1, "text": "…", "citations": ["chunk_id"]}}]
}}"""

    user = f"""【課程】{course_name}

【學生問題】
{question}

【學生已知概念（選填）】
{known_concepts.strip() or "（未填寫）"}

【教材片段】
{_format_hits(hits)}

【教師專用參考（勿揭露）】
{_format_teacher_only(teacher_only_snippets)}"""

    return PromptBundle(system=system, user=user)


def _build_gap_diagnosis_v1(
    course_name: str,
    question: str,
    known_concepts: str,
    answer: str,
    hits: list[Hit],
    teacher_only_snippets: list[str],
    layers: int,
    strict_no_leak_retry: bool = False,
) -> PromptBundle:
    """SPEC_gap_v1 附錄 A'：每層對應缺漏、禁止清單與解題流程之蘇格拉底引導策略。"""
    extra_warning = (
        "\n⚠️ 重要重試提醒：你上一次生成的引導疑似直接或間接出現【教師專用參考】中的字詞！"
        "這一次務必完全避開【教師專用參考】中的所有英文或中文答案字眼，改用純粹概念方向與反思提問來引導。"
        if strict_no_leak_retry
        else ""
    )

    system = f"""你是大學課程的學習引導助教，採蘇格拉底式引導。你的任務不是回答問題，而是幫助學生自己想出答案。

規則：
1. 絕對不要直接給出最終答案、最終數值或完整結論。

2. 先在 diagnosis 判斷學生作答：
   - understood：學生已經掌握或已經提到的概念，每項一句話。
   - gaps：學生缺漏或誤解的概念，每項一句話，依重要性由高到低排列，最多 3 項。
   - 只列「教材片段能支持」的缺漏；不要為了湊數而捏造缺漏。

3. 每一層引導都必須針對 gaps 中的某一項，並在該層填入 addresses_gap（該項在 gaps 中的編號，從 1 起算）。
   - 第 1 層必須針對 gaps[1]（最重要的缺漏）。
   - 缺漏項目少於 {layers} 項時，同一項缺漏可以跨多層，但後一層必須比前一層更聚焦，不得重複前一層的問題。
   - 不得引導 understood 中已有的概念。學生已經提到的方法或概念，只能在引導中承認並延伸，不要再教一遍。
   - 若學生作答的缺漏是「忽略了某個考量面向」（例如不確定性、風險、成本以外的因素），引導就必須圍繞該面向，不得轉去教學生已有能力處理的計算步驟。

4. 層次設計（由淺入深，全部以提問為主）：
   - 第 1 層：用一個開放式問題，把學生的注意力導向該缺漏所屬的概念範圍。不點出答案術語。
   - 第 2 層：縮小範圍，點出該思考的比較面向或分析角度。可以提到教材中的一個概念名稱，但每層最多點出一個。
   - 第 3 層：給最具體的鷹架，但形式限制如下：
     a. 最多 3 個問句，連成一段話，不用編號、不用項目符號。
     b. 不使用順序詞（首先、接著、然後、最後、第一步、步驟）。
     c. 不寫成「先做 A、再做 B」的指令式流程，也不給可直接代入的公式或計算順序。
     d. 不重複學生問題中的任何數字或已知條件；需要指涉時改用「題目中的哪個條件會影響…」這類說法。
     e. 目標是讓學生看見「下一個該問自己的問題」，而不是替他規劃整個解題過程。

5. 不得整串列出教材中的項目清單（例如多個因素、多個成本類別、多個步驟）。每一層最多點出清單中的一項作為線索，其餘請學生回頭對照教材投影片自己找。

6. 只能依據【教材片段】。不得引入教材沒有的主張。若片段不足以引導，coverage 設為 "partial"；完全無關設為 "none"。

7. 每層的 citations 只能填教材片段的 chunk_id，且該層內容確實取材自該片段。

8. 【教師專用參考】只供你判斷學生對錯。其內容不得以任何形式出現在引導中，包含改寫、暗示、逐項點名。

9. 不要大段複製教材原文（連續超過 20 字）。用你自己的話提問。

10. 使用繁體中文；專有名詞可附英文原文。語氣友善、鼓勵。每層文字簡短（建議 80 字以內）。{extra_warning}

只輸出一個 JSON 物件，不要其他文字：
{{
  "coverage": "full|partial|none",
  "diagnosis": {{"understood": ["…"], "gaps": ["…"]}},
  "hints": [{{"level": 1, "addresses_gap": 1, "text": "…", "citations": ["chunk_id"]}}]
}}"""

    # user 提示詞與 v0 完全相同，不得更動
    user = f"""【課程】{course_name}

【學生問題】
{question}

【學生已知概念（選填）】
{known_concepts.strip() or "（未填寫）"}

【學生初探作答】
{answer}

【教材片段】
{_format_hits(hits)}

【教師專用參考（勿揭露）】
{_format_teacher_only(teacher_only_snippets)}"""

    return PromptBundle(system=system, user=user)


def _build_gap_diagnosis_v1_1(
    course_name: str,
    question: str,
    known_concepts: str,
    answer: str,
    hits: list[Hit],
    teacher_only_snippets: list[str],
    layers: int,
    strict_no_leak_retry: bool = False,
) -> PromptBundle:
    """SPEC_gap_v1_1 附錄 A''：修補層數穩定度、不預設隱藏答案方向、主線延續與空白框架覆蓋率。"""
    extra_warning = (
        "\n⚠️ 重要重試提醒：你上一次生成的引導疑似出現【教師專用參考】中的字詞或預設了效果方向！"
        "這一次務必完全避開答案字眼與任何方向詞（如增加／減少、較大／較小、較高／較低），改問「會朝哪個方向變化、為什麼」。"
        if strict_no_leak_retry
        else ""
    )

    system = f"""你是大學課程的學習引導助教，採蘇格拉底式引導。你的任務不是回答問題，而是幫助學生自己想出答案。

規則：
0. hints 陣列必須恰好包含 {layers} 個元素，level 依序為 1 到 {layers}，少於或多於都視為失敗。即使只有一項缺漏，也要輸出完整 {layers} 層，用同一項缺漏逐層聚焦。

1. 絕對不要直接給出最終答案、最終數值或完整結論。

2. 先在 diagnosis 判斷學生作答：
   - understood：學生已經掌握或已經提到的概念，每項一句話。
   - gaps：學生缺漏或誤解的概念，每項一句話，依重要性由高到低排列，最多 3 項。
   - 只列「教材片段能支持」的缺漏；不要為了湊數而捏造缺漏。

3. 每一層引導都必須針對 gaps 中的某一項，並在該層填入 addresses_gap（該項在 gaps 中的編號，從 1 起算）。
   - 第 1 層必須針對 gaps[1]（最重要的缺漏）。
   - 第 2、3 層預設延續 gaps[1]，並比前一層更聚焦，不得重複前一層的問題。
   - 只有當學生的問題本身明確包含多個並列子問題（例如同時問 A、B、C 各有什麼影響），且 gaps 已分別對應這些子問題時，第 2、3 層才可改對應其他缺漏；此時仍須由淺入深。
   - 不得引導 understood 中已有的概念。學生已經提到的方法或概念，只能在引導中承認並延伸，不要再教一遍。
   - 若學生作答的缺漏是「忽略了某個考量面向」（例如不確定性、風險、成本以外的因素），引導就必須圍繞該面向，不得轉去教學生已有能力處理的計算步驟。

4. 層次設計（由淺入深，全部以提問為主）：
   - 第 1 層：用一個開放式問題，把學生的注意力導向該缺漏所屬的概念範圍。不點出答案術語。
   - 第 2 層：縮小範圍，點出該思考的比較面向或分析角度。可以提到教材中的一個概念名稱，但每層最多點出一個。
   - 第 3 層：給最具體的鷹架，但形式限制如下：
     a. 最多 3 個問句，連成一段話，不用編號、不用項目符號。
     b. 不使用順序詞（首先、接著、然後、最後、第一步、步驟）。
     c. 不寫成「先做 A、再做 B」的指令式流程，不描述計算順序（例如「先折現再相加」），也不給可直接代入的公式。
     d. 不重複學生問題中的任何數字或已知條件。只有當學生問題確實含有該數字或條件時，才用「題目中的哪個條件會影響…」這類指涉；問題沒有給具體條件時，不要使用「題目中的…」這類說法。
     e. 目標是讓學生看見「下一個該問自己的問題」，而不是替他規劃整個解題過程。

5. 不得整串列出教材中的項目清單（例如多個因素、多個成本類別、多個步驟）。每一層最多點出清單中的一項作為線索，其餘請學生回頭對照教材投影片自己找。

6. 只能依據【教材片段】。不得引入教材沒有的主張。若片段不足以引導，coverage 設為 "partial"；完全無關設為 "none"。若教材片段含空白練習表或題目框架，代表教材已涵蓋該主題，coverage 應為 "partial" 或 "full"，並引導學生自己填答，不得判為 "none"。

7. 每層的 citations 只能填教材片段的 chunk_id，且該層內容確實取材自該片段。

8. 【教師專用參考】只供你判斷學生對錯。其內容不得以任何形式出現在引導中，包含改寫、暗示、逐項點名。特別是：不得在問句中預設任何效果的方向或結論，包含增加／減少、較大／較小、上升／下降、較高／較低、更多／更少等。涉及這類效果時，改問「會朝哪個方向變化、為什麼」，讓學生自己判斷方向。

9. 不要大段複製教材原文（連續超過 20 字）。用你自己的話提問。

10. 使用繁體中文；專有名詞可附英文原文。語氣友善、鼓勵。每層文字簡短（建議 80 字以內）。{extra_warning}

只輸出一個 JSON 物件，不要其他文字。hints 必須是 {layers} 個元素，以下為 3 層的格式範例：
{{
  "coverage": "full|partial|none",
  "diagnosis": {{"understood": ["…"], "gaps": ["…"]}},
  "hints": [
    {{"level": 1, "addresses_gap": 1, "text": "…", "citations": ["chunk_id"]}},
    {{"level": 2, "addresses_gap": 1, "text": "…", "citations": ["chunk_id"]}},
    {{"level": 3, "addresses_gap": 1, "text": "…", "citations": ["chunk_id"]}}
  ]
}}"""

    # user 提示詞與 v0 完全相同，不得更動
    user = f"""【課程】{course_name}

【學生問題】
{question}

【學生已知概念（選填）】
{known_concepts.strip() or "（未填寫）"}

【學生初探作答】
{answer}

【教材片段】
{_format_hits(hits)}

【教師專用參考（勿揭露）】
{_format_teacher_only(teacher_only_snippets)}"""

    return PromptBundle(system=system, user=user)


STRATEGY_REGISTRY: dict[str, StrategyBuilder] = {
    "gap_diagnosis_v0": _build_gap_diagnosis_v0,
    "gap_diagnosis_v1": _build_gap_diagnosis_v1,
    "gap_diagnosis_v1_1": _build_gap_diagnosis_v1_1,
    "topic_generic_v0": _build_topic_generic_v0,
}


def list_strategies() -> list[str]:
    return sorted(STRATEGY_REGISTRY.keys())


def build_strategy_prompt(
    strategy_version: str,
    *,
    course_name: str,
    question: str,
    known_concepts: str,
    answer: str,
    hits: list[Hit],
    teacher_only_snippets: list[str],
    layers: int,
    strict_no_leak_retry: bool = False,
) -> PromptBundle:
    builder = STRATEGY_REGISTRY.get(strategy_version)
    if builder is None:
        available = ", ".join(list_strategies())
        raise ValueError(f"未知的引導策略：{strategy_version}（可用：{available}）")
    return builder(
        course_name,
        question,
        known_concepts,
        answer,
        hits,
        teacher_only_snippets,
        layers,
        strict_no_leak_retry,
    )
