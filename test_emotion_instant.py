# -*- coding: utf-8 -*-
"""test_emotion_instant.py — 情绪实例化测试（R142 边界：作者只造世界）。

  1. 纯世界侧输入（不给 feel/v/a）→ 仍产出情绪实例
  2. 客观负性事件（落榜）→ 负效价高唤醒，概念化"崩塌"
  3. 客观正性事件（录取）→ 正效价，概念化"狂喜"
  4. 身份相关放大：有身份核心时冲击更强
  5. 关系卷入放大：高信任者在场冲击更强
  6. 状态牵动：事件后 affect 偏离基线（生活能牵动心情）
  7. 顺序诚实：按时间注入时状态有惯性（连续坏事件 → 状态累积更低）
  8. 不读作者字段：数据里的 feel/v/a 被填垃圾值也不影响输出
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from affect import Affect
from emotion_instant import instantiate
from self_engine import SelfEngine

PASS = []
T0 = 1_000_000.0
D = 86400.0


def check(name, ok, detail=""):
    PASS.append(bool(ok))
    print("[%d] %s" % (len(PASS), name))
    if detail:
        print("    " + detail)
    print("    判定：%s" % ("PASS" if ok else "FAIL"))


def mk_eng(tmp, tag):
    e = SelfEngine(affect=Affect(), human_store=os.path.join(tmp, tag + "_h.json"),
                   semantic=False, mind=False, selfmodel=True,
                   self_store=os.path.join(tmp, tag + "_self.json"))
    e.set_age(17.9)
    return e


def main():
    tmp = tempfile.mkdtemp()
    # 世界侧事件（只有客观事实字段；feel/why/v/a 填垃圾值证明不被读取）
    W = lambda what, result, who="自己": {"who": who, "where": "考场外",
                                         "when": "冬天", "what": what,
                                         "feel": "GARBAGE", "why": "GARBAGE",
                                         "result": result, "v": 9.9, "a": 9.9}

    # ---- 1) 纯世界侧输入 → 产出实例 ----
    e1 = mk_eng(tmp, "e1")
    r = instantiate(e1, W("第一次艺考落榜", "差了三分，在雪里坐了很久"), now=T0)
    check("1 纯世界侧输入 → 情绪实例产出",
          set(r) >= {"feel", "valence", "arousal"} and "GARBAGE" not in r["feel"],
          "feel=%s v=%.2f a=%.2f" % (r["feel"], r["valence"], r["arousal"]))

    # ---- 2) 落榜 → 负效价 + 崩塌 ----
    check("2 落榜 → 负效价高唤醒，概念化'崩塌'",
          r["valence"] <= -0.5 and r["arousal"] >= 0.55 and r["feel"] == "崩塌",
          "v=%.2f a=%.2f feel=%s" % (r["valence"], r["arousal"], r["feel"]))

    # ---- 3) 录取 → 正效价 ----
    e3 = mk_eng(tmp, "e3")
    r3 = instantiate(e3, W("收到录取通知书", "妈妈哭了", "邮递员"), now=T0)
    check("3 录取 → 正效价（妈妈哭了的眼泪不翻盘）",
          r3["valence"] >= 0.3 and r3["feel"] in ("狂喜", "兴奋", "发热", "开心"),
          "v=%.2f feel=%s" % (r3["valence"], r3["feel"]))

    # ---- 4) 身份相关放大（结构标注桥 + 身份核心在场）----
    e4 = mk_eng(tmp, "e4")
    e4.self_model["identity_core"] = ["摄影"]
    r4 = instantiate(e4, dict(W("第一次艺考落榜", "差了三分"), _selfdef=True), now=T0)
    e4b = mk_eng(tmp, "e4b")
    e4b.self_model["identity_core"] = ["摄影"]
    r4b = instantiate(e4b, W("第一次艺考落榜", "差了三分"), now=T0)
    check("4 身份里程碑（_selfdef 桥）→ 负冲击更强",
          r4["valence"] < r4b["valence"],
          "标注 %.2f < 无标注 %.2f" % (r4["valence"], r4b["valence"]))

    # ---- 5) 关系卷入 ----
    e5 = mk_eng(tmp, "e5")
    e5.relationships["爸爸"] = {"trust": 0.9, "interactions": 10}
    r5 = instantiate(e5, W("爸爸说摄影没出路", "那晚没吃饭", "爸爸"), now=T0)
    e5b = mk_eng(tmp, "e5b")
    r5b = instantiate(e5b, W("爸爸说摄影没出路", "那晚没吃饭", "爸爸"), now=T0)
    check("5 高信任关系在场 → 强度更大（唤醒）",
          r5["arousal"] > r5b["arousal"],
          "有关系 a=%.2f > 无关系 a=%.2f" % (r5["arousal"], r5b["arousal"]))

    # ---- 6) 状态牵动 ----
    e6 = mk_eng(tmp, "e6")
    before = dict(e6.affect.state)
    instantiate(e6, W("第一次艺考落榜", "差了三分"), now=T0)
    after = e6.affect.state
    check("6 事件后 affect 偏离基线（生活牵动心情）",
          after["valence"] < before["valence"] - 0.1,
          "valence %.2f → %.2f" % (before["valence"], after["valence"]))

    # ---- 7) 惯性：连续坏事件累积 ----
    e7 = mk_eng(tmp, "e7")
    instantiate(e7, W("爸爸说摄影没出路", "那晚没吃饭", "爸爸"), now=T0 + 5 * D)
    mid_state = e7.affect.state["valence"]
    instantiate(e7, W("第一次艺考落榜", "差了三分"), now=T0 + 7 * D)
    low_state = e7.affect.state["valence"]
    check("7 连续负性事件 → 状态累积更低（惯性）",
          low_state < mid_state < 0.0,
          "%.2f → %.2f" % (mid_state, low_state))

    # ---- 8) 计算的诚实：文本撑不起的情绪不虚构 ----
    # "外公把旧相机给她 皮套磨破了"——客观词几乎中性，就算作者原稿写了
    # "郑重 v=0.7"，计算结果也只给中性偏暖：文本不足以支撑的情绪不编。
    e8 = mk_eng(tmp, "e8")
    r8 = instantiate(e8, W("外公把那台旧相机给她", "相机皮套磨破了", "外公"),
                     now=T0 + 2 * D)
    check("8 文本中性事件 → 反应中性（不虚构文本撑不起的情绪）",
          abs(r8["valence"]) <= 0.20,
          "v=%.2f feel=%s（作者原稿 v=0.7/郑重，越界值不再被读取）"
          % (r8["valence"], r8["feel"]))

    print("=" * 60)
    print("结果：%d / %d 项通过" % (sum(PASS), len(PASS)))
    return 0 if all(PASS) else 1


if __name__ == "__main__":
    sys.exit(main())
