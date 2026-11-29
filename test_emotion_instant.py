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

    # ---- 2) 落榜 → 负效价 + 崩塌（个人化 cue 需 _selfdef/_key 桥）----
    r2 = instantiate(mk_eng(tmp, "e1b"),
                     dict(W("第一次艺考落榜", "差了三分，在雪里坐了很久"),
                          _key=True, _selfdef=True), now=T0)
    check("2 落榜 → 负效价高唤醒，概念化'崩塌'",
          r2["valence"] <= -0.5 and r2["arousal"] >= 0.55 and r2["feel"] == "崩塌",
          "v=%.2f a=%.2f feel=%s" % (r2["valence"], r2["arousal"], r2["feel"]))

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

    # ---- 9) R144 复查：氛围 cue 让位核心情感（深夜崩溃≠"静"）----
    e9 = mk_eng(tmp, "e9")
    r9 = instantiate(e9, W("改图改到深夜", "今天真是累死了，腰酸背痛"), now=T0)
    check("9 '深夜累死了' → 负性词而非氛围'静'",
          r9["feel"] in ("累", "闷", "失落", "焦躁", "烦", "紧张", "空"),
          "feel=%s" % r9["feel"])
    r9b = instantiate(mk_eng(tmp, "e9b"),
                      W("夜里听雨", "雨声很轻，屋里很安静"), now=T0)
    check("9b 平静的深夜 → '静'（氛围 cue 正常生效）",
          r9b["feel"] == "静", "feel=%s" % r9b["feel"])

    # ---- 10) R144 复查：个人化 cue 对新闻事件不触发 ----
    e10 = mk_eng(tmp, "e10")
    news = {"who": "老师", "where": "教室", "when": "上午",
            "what": "老师讲了今年的录取分数线", "result": "比去年涨了两分",
            "_key": False}
    r10 = instantiate(e10, news, now=T0)
    check("10 新闻里的'录取'→ 不狂喜（个人化 cue 门控）",
          r10["feel"] != "狂喜", "feel=%s" % r10["feel"])
    mine = dict(news, what="收到录取通知书", result="妈妈哭了",
                _key=True, _selfdef=True)
    r10b = instantiate(mk_eng(tmp, "e10b"), mine, now=T0)
    check("11 她自己的录取通知书 → 狂喜（门控放行）",
          r10b["feel"] == "狂喜", "feel=%s" % r10b["feel"])

    # ---- 12) R144 复查："挨着坐"不是"挨骂" ----
    e12 = mk_eng(tmp, "e12")
    r12 = instantiate(e12, W("同桌挨着坐", "一起看了一节课的书"), now=T0)
    check("12 '挨着坐' → 不委屈（歧义清零）",
          r12["feel"] != "委屈", "feel=%s" % r12["feel"])

    print("=" * 60)
    print("结果：%d / %d 项通过" % (sum(PASS), len(PASS)))
    return 0 if all(PASS) else 1


if __name__ == "__main__":
    sys.exit(main())
