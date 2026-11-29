# -*- coding: utf-8 -*-
"""test_wen_generate.py — 两段式生成器接口与硬闸测试（§19 第二梯）。

  1. 未配置端点 → generate 返回 None（引擎零行为变化）
  2. fact_gate（硬）：引用库内记忆但未指向命中痕迹 → 拦截
  3. fact_gate（硬）：引用命中痕迹 → 放行
  4. style_gate：公文腔/客服腔反模式 → 拦截
  5. brain 全管线：mock 生成器编造事件 → 事闸拦截 → 回退语料层
  6. brain 全管线：mock 生成器接地改写 → 被采用
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from affect import Affect
from brain import Brain
from self_engine import SelfEngine
from wen_generate import fact_gate, generate, style_gate

PASS = []
D = 86400.0


def check(name, ok, detail=""):
    PASS.append(bool(ok))
    print("[%d] %s" % (len(PASS), name))
    if detail:
        print("    " + detail)
    print("    判定：%s" % ("PASS" if ok else "FAIL"))


def mk_eng(tmp, tag):
    e = SelfEngine(affect=Affect(), human_store=os.path.join(tmp, tag + "_h.json"),
                   semantic=True, semantic_store=os.path.join(tmp, tag + "_s.json"),
                   mind=True, selfmodel=True,
                   self_store=os.path.join(tmp, tag + "_self.json"))
    e.set_age(20.5)
    return e


def main():
    os.environ.pop("WEN_LLM_URL", None)
    tmp = tempfile.mkdtemp()
    e = mk_eng(tmp, "g0")
    b = Brain(e)
    e.remember({"who": "自己", "where": "宜昌", "what": "把外公那台旧相机带到宜昌",
                "feel": "踏实"}, arousal=0.5, now=T0 + 5 * D, valence=0.4)

    # ---- 1) 未配置端点 → None ----
    out = generate({"question": "旧相机呢"})
    check("1 未配置端点 → generate 返回 None（零行为变化）", out is None)

    # ---- 2/3) fact_gate 硬闸 ----
    catalog = ["把外公那台旧相机带到宜昌", "第一次艺考落榜", "她的第一场个展"]
    ok, why = fact_gate("把外公那台旧相机带到了宜昌，一直带着",
                        ["把外公那台旧相机带到宜昌"], catalog)
    check("2 fact_gate：引用命中痕迹 → 放行", ok, why)
    ok2, why2 = fact_gate("我记得第一次艺考落榜，把外公那台旧相机带到了宜昌",
                          ["把外公那台旧相机带到宜昌"], catalog)
    check("3 fact_gate：引用库内记忆但未指向命中痕迹 → 拦截",
          ok2 is False and "落榜" in why2, why2)

    # ---- 4) style_gate 反模式 ----
    s1 = style_gate("把外公那台旧相机带来了，挺踏实的")
    s2 = style_gate("我理解你的感受。综上所述，这张照片承载了很多。")
    check("4 style_gate：公文腔/客服腔拦截，正常口语放行",
          s1[0] is True and s2[0] is False and "我理解你的感受" in s2[1], s2[1])

    # ---- 5/6) brain 全管线：mock 生成器 ----
    os.environ["WEN_LLM_URL"] = "http://mock.local/v1/chat"
    e2 = mk_eng(tmp, "g1")
    b = Brain(e2)
    e2.remember({"who": "自己", "where": "宜昌", "what": "把外公那台旧相机带到宜昌",
                 "feel": "踏实"}, arousal=0.5, now=T0 + 5 * D, valence=0.4)
    # 库里要有"落榜"记忆——v1 事闸检测的是"引用了库内记忆却未指向命中痕迹"，
    # 全新编造（库里根本没有的事件）需要 LLM 时代的 NLI 检查（设计已注明）
    e2.remember({"who": "自己", "where": "考场外", "what": "第一次艺考落榜",
                 "feel": "崩塌"}, arousal=0.8, now=T0 + 400 * D, valence=-0.8)

    import wen_generate
    calls = []

    def mock_bad(intent):
        calls.append(intent)
        # 编造中引用了库内记忆（落榜）但本次命中的是相机——v1 事闸可检
        return "我还记得第一次艺考落榜，在雪里坐了很久。太难受了。"
    real_generate = wen_generate.generate
    wen_generate.generate = mock_bad
    o1 = b.turn("还记得外公给你的相机吗")
    wen_generate.generate = real_generate
    check("5 mock 生成器错引未命中记忆 → 事闸拦截 → 回退语料层",
          o1["mode"] == "recall" and "艺考落榜" not in o1["say"]
          and len(calls) == 1 and calls[0].get("event_refs"),
          "回退=%s" % o1["say"][:30])

    def mock_good(intent):
        return "外公那台旧相机现在就在我宜昌的抽屉里，隔几天擦一次。"
    wen_generate.generate = mock_good
    o2 = b.turn("还记得外公给你的相机吗")
    wen_generate.generate = real_generate
    check("6 mock 生成器接地改写 → 被采用", o2["mode"] == "recall"
          and "抽屉" in o2["say"], o2["say"][:40])

    os.environ.pop("WEN_LLM_URL", None)

    print("=" * 60)
    print("结果：%d / %d 项通过" % (sum(PASS), len(PASS)))
    return 0 if all(PASS) else 1


T0 = 1_000_000.0

if __name__ == "__main__":
    sys.exit(main())
