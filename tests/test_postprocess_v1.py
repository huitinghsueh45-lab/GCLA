"""SPEC_gap_v1 步驟 2 單元測試：4 項 v1 軟性後處理旗標的觸發與不觸發案例。"""

from __future__ import annotations

from gcla_kb.gen.postprocess import (
    check_bad_gap_mapping,
    check_procedural_hint,
    check_repeats_question_numbers,
    check_too_many_questions,
    evaluate_v1_soft_flags,
)


def _hints(l1: str, l2: str, l3: str, gaps_idx: tuple = (1, 1, 2)) -> list[dict]:
    return [
        {"level": 1, "addresses_gap": gaps_idx[0], "text": l1, "citations": []},
        {"level": 2, "addresses_gap": gaps_idx[1], "text": l2, "citations": []},
        {"level": 3, "addresses_gap": gaps_idx[2], "text": l3, "citations": []},
    ]


# 1. bad_gap_mapping
def test_bad_gap_mapping_triggers_and_passes() -> None:
    gaps = ["忽略不確定性", "未考量彈性價值"]
    # 合法映射（第 1 層=1，其餘在 1..2）-> 不觸發
    assert check_bad_gap_mapping(_hints("a", "b", "c", (1, 1, 2)), gaps) is False
    # 缺漏為空且沒有 addresses_gap -> 不觸發
    assert check_bad_gap_mapping(_hints("a", "b", "c", (None, None, None)), []) is False

    # 第 1 層不是 1 -> 觸發
    assert check_bad_gap_mapping(_hints("a", "b", "c", (2, 1, 2)), gaps) is True
    # 超出範圍（3 > len(gaps)）-> 觸發
    assert check_bad_gap_mapping(_hints("a", "b", "c", (1, 2, 3)), gaps) is True
    # 0 起算錯誤 -> 觸發
    assert check_bad_gap_mapping(_hints("a", "b", "c", (0, 1, 2)), gaps) is True
    # 非整數或缺漏 -> 觸發
    assert check_bad_gap_mapping(_hints("a", "b", "c", (1, None, 2)), gaps) is True
    assert check_bad_gap_mapping(_hints("a", "b", "c", (True, 1, 2)), gaps) is True
    # gaps 為空卻有 addresses_gap -> 觸發
    assert check_bad_gap_mapping(_hints("a", "b", "c", (1, None, None)), []) is True


# 2. procedural_hint
def test_procedural_hint_triggers_and_passes() -> None:
    # 單段提問、無順序詞與編號 -> 不觸發
    assert (
        check_procedural_hint(
            _hints("l1", "l2", "若未來需求突然下降，固定租約會造成什麼壓力？相較之下彈性方案能化解哪種風險？")
        )
        is False
    )

    # 順序詞觸發
    assert check_procedural_hint(_hints("l1", "l2", "請首先估算成本，接著比較方案。")) is True
    assert check_procedural_hint(_hints("l1", "l2", "你可以照這三個步驟思考。")) is True
    # 編號清單觸發
    assert check_procedural_hint(_hints("l1", "l2", "1. 算收入\n2. 算折現")) is True
    assert check_procedural_hint(_hints("l1", "l2", "① 看成本 ② 看風險")) is True
    # 行首項目符號觸發
    assert check_procedural_hint(_hints("l1", "l2", "考量：\n- 固定成本\n- 運輸成本")) is True
    assert check_procedural_hint(_hints("l1", "l2", "• 檢查風險")) is True


# 3. too_many_questions
def test_too_many_questions_triggers_and_passes() -> None:
    # 恰好 3 個問號 -> 不觸發
    assert check_too_many_questions(_hints("l1", "l2", "問一？問二？問三?")) is False
    # 4 個問號（全半形混合）-> 觸發
    assert check_too_many_questions(_hints("l1", "l2", "問一？問二？問三?問四？")) is True


# 4. repeats_question_numbers
def test_repeats_question_numbers_triggers_and_passes() -> None:
    q = "若需求為 100,000 單位、折現率 0.10、簽約 ３ 年，該如何比較？"
    # 不重複任何題幹數字 -> 不觸發
    assert (
        check_repeats_question_numbers(
            q, _hints("想想需求波動的影響？", "比較固定與彈性方案？", "題目中的哪個條件會影響風險？")
        )
        is False
    )
    # 避免把 "3" 誤判命中 "13"
    assert (
        check_repeats_question_numbers(
            "簽約 3 年該怎麼評估？", _hints("參考投影片 13 的架構？", "思考長期風險？", "比較彈性差異？")
        )
        is False
    )

    # 重複千分位正規化後的數字（100000 == 100,000）-> 觸發
    assert (
        check_repeats_question_numbers(q, _hints("需求 100000 時怎麼算？", "l2", "l3"))
        is True
    )
    # 重複小數（0.1 == 0.10）-> 觸發
    assert (
        check_repeats_question_numbers(q, _hints("l1", "若折現率為 0.1 會怎樣？", "l3"))
        is True
    )
    # 重複全半形數字（3 == ３）-> 觸發
    assert (
        check_repeats_question_numbers(q, _hints("l1", "l2", "這 3 年間需求變化怎麼辦？"))
        is True
    )


def test_evaluate_v1_soft_flags_combined() -> None:
    flags = evaluate_v1_soft_flags(
        coverage="full",
        question="如果投資 50,000 元，3 年能回收嗎？",
        gaps=["忽略折現"],
        hints=_hints(
            "投資 50000 元要看什麼？",
            "怎麼折現？",
            "首先請問一？問二？問三？問四？",
            gaps_idx=(2, 1, 1),
        ),
    )
    assert set(flags) == {
        "bad_gap_mapping",
        "procedural_hint",
        "too_many_questions",
        "repeats_question_numbers",
    }

    # coverage == "none" 不應觸發任何軟性旗標
    assert (
        evaluate_v1_soft_flags(coverage="none", question="50,000", gaps=[], hints=[])
        == []
    )
