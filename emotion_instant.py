# -*- coding: utf-8 -*-
"""emotion_instant.py — 情绪实例化（R142：把"她的反应"从作者手里还给大脑）

边界（用户口径 2026-11-29）："你要做的只是构建一个世界，其余的都是雯的
选择和世界自己的发展。"
  世界侧（数据提供）：who/where/when/what/result —— 客观可观察的事实
  雯侧（本模块计算）：feel / valence / arousal —— 她对这件事的情绪实例

机制（Barrett 构建情绪，方法文档 §4）：
  核心情感 = 事件内容的客观情绪色 × 身份关联 × 关系卷入 × 她当下状态
  概念化   = (效价, 唤醒) 象限 + 事件内容线索 → 感受词
             —— 同一个核心情感，因情境概念不同落进不同类别
             （同样是高唤醒负价："落榜"概念化成"崩塌"，
              "和爸爸争执"概念化成"委屈"）

诚实边界：
  - 词表是通用中文情绪词，不是从她的语料拟合的——避免把作者写过的
    心理再"学"回来
  - 事件文本不足以区分所有心理状态（"拍猫拍糊了"客观词偏负、实际是
    玩得开心）：算出的就是文本能支撑的反应，这是计算的诚实
  - 14.3"决定要考摄影专业"这类身份自举事件仍由世界层提供（鸡生蛋：
    身份核心尚未成形时无法自举），已列入边界审计待 §17 LLM 提议器
"""
import os
import re

from human_memory import _clamp, encode, similarity


# ---------- 世界侧：事件内容的客观情绪色（强标记 ×2.5，弱 ×1.0） ----------
# R143 教训（DEBUG_EMOTION 抓到）：裸单字有子串歧义——
#   拍→"拍红手掌"(鼓掌)/花→"零花钱"(花钱)/震→"地震"/疼→"疼爱"/
#   灰→"铅笔灰"/死→"累死了"/忘→"难忘"/错→"没错"。
# 标记一律用安全的多字形态；胜利/灾难是原则性范畴（夺冠、地震）。
_POS_STRONG = ("录取", "金榜", "获奖", "得奖", "一等奖", "二等奖", "三等奖",
               "表扬", "夸", "通过", "考上", "成功", "赢", "发财",
               "个展", "开展", "展出", "入选", "刊登", "发表", "约稿",
               "专栏", "邀请展", "夺冠", "冠军", "金牌", "胜利", "晋级")
_POS_WEAK = ("笑", "热闹", "拍到", "学会", "会了", "亮着灯", "发光", "星空",
             "花开", "花瓣", "花园", "烟花", "鲜花", "暖", "团圆", "见面",
             "好评", "满意", "进步", "礼物", "惊喜", "自由", "震撼",
             "专注", "掌声", "赞", "做完了", "完成", "完工", "定了", "支持")
_NEG_STRONG = ("落榜", "去世", "死亡", "病亡", "病危", "分手", "住院", "发烧",
               "挂科", "拆迁", "拆掉", "被盗", "丢失", "挨骂", "吵架", "误会",
               "地震", "塌方", "火灾")
_NEG_WEAK = ("摔", "裂", "坏", "哭", "糊", "拍糊", "模糊", "错了", "做错",
             "记错", "看错", "错题", "冲坏", "忘了", "忘带", "忘记",
             "丢", "输了", "没考", "没做完", "没吃", "没说话", "空白",
             "划痕", "累", "累死", "疲", "烦", "闷", "酸", "心酸", "皱",
             "灰心", "迟到", "挤", "堵", "冷", "心疼")
_NOVELTY = ("第一次", "最后", "突然", "终于")
_CONTROL_POS = ("可以", "能", "会")
_CONTROL_NEG = ("只能", "被迫", "不得不", "没办法")

# ---------- 活动域先验（R142 补）：日常事件文本素朴，词表够不着。
# "喜欢摄影的人进暗房=沉浸、学生面对月考=压力"是评价理论里的常规appraisal。
# 门控（她侧）：
#   爱好域 → 身份主题命中该域，或 _photo 结构标注桥，或她过往同域记忆
#            的平均效价（口味从她自己的历史里来，≥3 条才生效）
#   琐事域 → 通用学生生活，不需门控（对谁都是琐事）
#   暖域   → 亲情陪伴，低唤醒正性
_HOBBY_DOMAINS = (
    (("暗房", "冲洗", "冲卷", "底片", "药水", "显影"), 0.35, 0.30),
    (("拍照", "拍摄", "拍片", "拍了", "拍完", "拍下", "拍到", "拍好",
      "自拍", "合照", "合影", "拍糊", "相机", "镜头", "照片", "摄影",
      "画", "素描", "写生", "影棚"), 0.30, 0.35),
)
_CHORE_DOMAINS = (
    (("作业", "月考", "考试", "测验", "补习", "刷题", "复习", "背书"), -0.25, 0.45),
    (("午睡", "午休"), -0.05, 0.15),
    (("家务", "洗碗", "打扫", "值日"), -0.10, 0.25),
)
_WARM_DOMAINS = (
    (("绘本", "睡前", "故事", "团聚", "全家", "外婆家", "老家", "年夜"), 0.25, 0.25),
)

_POS_RE = re.compile("|".join(_POS_STRONG + _POS_WEAK))
_NEG_RE = re.compile("|".join(_NEG_STRONG + _NEG_WEAK))
_STRONG_POS_RE = re.compile("|".join(_POS_STRONG))
_STRONG_NEG_RE = re.compile("|".join(_NEG_STRONG))
_NOVELTY_RE = re.compile("|".join(_NOVELTY))

# ---------- 概念化：情境线索 → 感受词（先命中先得，无命中落象限默认） ----------
# R144 复查修正：
#   - 裸字歧义清零（死→死亡|病亡；挨→挨骂|挨批——"挨着坐"不是挨骂）
#   - **个人化 cue 加门控**（_PERSONAL_CUES）："录取→狂喜/落榜→崩塌"这类
#     以她为主体的类别，新闻类世界事件不该触发（"录取分数线公布"是新闻，
#     不是她考上）。门控 = _selfdef 或 _key（世界层的结构标注桥）。
#   - 非个人 cue（地震→慌、发烧→担心）新闻触发是正确的，不门控。
_FEEL_CUES = (
    ("摔|裂|坏|冲坏|被盗", "心疼"),
    ("骂|吵架|误会", "委屈"),
    ("发烧|住院", "担心"),
    ("地震|火灾|塌方", "慌"),
)
_PERSONAL_CUES = (
    ("落榜|没考|挂科", "崩塌"),
    ("去世|死亡|病亡|病危", "空"),
    ("分手", "空"),
    ("录取|金榜|考上", "狂喜"),
    ("获奖|得奖|表扬|夸", "开心"),
)
# 氛围 cue：情境的典型底色，但不覆盖强负核心情感（v ≤ -0.3 时跳过）
_ATMO_CUES = (
    ("第一次.*冲卷|第一次.*暗房", "震动"),
    ("暗房|冲洗|冲卷|显影|底片", "专注"),
    ("深夜|夜里", "静"),
    ("挤|堵|迟到", "烦"),
)
_QUADRANT_FEEL = {
    ("pos", "hi"): ("兴奋", "发热", "开心"),
    ("pos", "lo"): ("踏实", "轻快", "安静"),
    ("neg", "hi"): ("焦躁", "紧张", "委屈"),
    ("neg", "lo"): ("失落", "闷", "空"),
    ("mid", "hi"): ("紧张", "手忙脚乱"),
    ("mid", "lo"): ("平淡", "平稳"),
}

# ---------- 方向词表（R143：评测判据的类别锚） ----------
# 评测里锚定"她此刻的感受"的判据不再锚具体词（那是作者心理时代的产品），
# 改锚情绪方向：_feels="pos"/"neg" = say 须含本方向的情绪词。
# 方向由**事件语义**独立判定（团聚→正、拆迁→负），不按答案反填——
# 这是判据换锚的原则，不是向引擎调参。中性词两个方向都不算。
FEEL_POS = ("兴奋", "发热", "开心", "踏实", "轻快", "安静", "狂喜", "专注",
            "热闹", "舒展", "笃定")
FEEL_NEG = ("崩塌", "委屈", "心疼", "担心", "焦躁", "紧张", "失落", "闷",
            "空", "烦", "心酸", "手忙脚乱", "慌", "害怕", "沮丧")
FEEL_NEUTRAL = ("平淡", "平稳", "静", "震动", "麻木")


def _identity_relevance(eng, ep, text):
    """她侧：事件与身份系统的关联（0-1）。身份核心未成形 → 0（发育事实）。

    三路取最大：
      a. 身份主题的文本重叠（"摄影"出现在事件里）
      b. 结构标注桥 _selfdef（世界层把"这件事成了身份里程碑"标注出来——
         这是作者对世界事实的角色标注，不是写她的心理；待自我模型自动
         识别后撤掉，见边界审计）
      c. 与她已有自我定义记忆的向量相似（"这件事和她成为什么样的人
         的那些时刻像不像"——Tulving 式共鸣）
    """
    themes = [t for t in ((eng.self_model or {}).get("identity_core") or []) if t]
    if not themes:
        return 0.0
    r = 0.0
    hits = sum(1 for t in themes if str(t) in text)
    if hits:
        r = _clamp(hits / max(1, len(themes)) * 1.2, 0.0, 1.0)
    if ep.get("_selfdef"):
        r = max(r, 0.7)
    mems = getattr(eng, "memories", None) or {}
    evec = encode({k: ep.get(k) for k in ("what", "where", "result") if ep.get(k)})
    for m in mems.values():
        if not m.get("self_defining"):
            continue
        fe = m.get("full_episode") or {}
        mvec = encode({k: fe.get(k) for k in ("what", "where", "result") if fe.get(k)})
        s = similarity(evec, mvec)
        r = max(r, _clamp((s - 0.5) * 2.0, 0.0, 1.0))
    return r


def _relational_boost(eng, ep):
    """她侧：事件涉及的人与她的关系强度 → 强度放大（1.0-1.25）。"""
    who = str(ep.get("who") or "")
    rel = (getattr(eng, "relationships", None) or {}).get(who)
    if rel:
        return 1.0 + 0.25 * _clamp(float(rel.get("trust", 0.5)), 0.0, 1.0)
    if who == "自己":
        return 1.1
    return 1.0


def _domain_valence(eng, ep, text):
    """活动域先验 × 她的门控 → (效价偏置, 唤醒偏置)。

    爱好域的口味以她的历史为主：同域记忆 ≥3 条时用她自己的平均效价
    （她与这个活动处得如何，她说了算），域先验只做冷启动。
    """
    def _match(domains):
        for marks, dv, da in domains:
            if any(m in text for m in marks):
                return marks, dv, da
        return None

    hit = _match(_HOBBY_DOMAINS)
    if hit:
        marks, dv, da = hit
        # 门控：身份主题命中域 / _photo 结构桥 / 她的口味史
        themes = [str(t) for t in ((eng.self_model or {}).get("identity_core") or [])]
        gated = (any(t in text or any(m in t for m in marks)
                     for t in themes) or ep.get("_photo"))
        taste = []
        for m in (getattr(eng, "memories", None) or {}).values():
            fe = m.get("full_episode") or m.get("episode") or {}
            ft = " ".join(str(fe.get(k) or "") for k in ("what", "result"))
            if any(mk in ft for mk in marks):
                taste.append(float(m.get("valence", 0.0)))
        if len(taste) >= 3:
            dv = 0.6 * (sum(taste) / len(taste)) + 0.4 * dv
            gated = True
        if gated:
            return dv, da
        return 0.0, 0.0
    hit = _match(_CHORE_DOMAINS)
    if hit:
        return hit[1], hit[2]
    hit = _match(_WARM_DOMAINS)
    if hit:
        return hit[1], hit[2]
    return 0.0, 0.0


def _feel_label(text, v, a, is_personal=False):
    """概念化：三级——个人化类别 → 情境类别 → 氛围类别（让位核心情感）。

    is_personal（_selfdef/_key 桥）时才允许个人化类别（录取→狂喜、
    落榜→崩塌）——新闻里的"录取分数线"不该让她"狂喜"。
    氛围 cue（深夜→静、暗房→专注）只在核心情感不强负（v > -0.3）时生效：
    "改图改到深夜累死了"是失落不是"静"（R144 复查）。
    """
    if is_personal:
        for pat, feel in _PERSONAL_CUES:
            if re.search(pat, text):
                return feel
    for pat, feel in _FEEL_CUES:
        if re.search(pat, text):
            return feel
    if v > -0.3:
        for pat, feel in _ATMO_CUES:
            if re.search(pat, text):
                return feel
    quad = ("pos" if v >= 0.3 else "neg" if v <= -0.3 else "mid",
            "hi" if a >= 0.55 else "lo")
    words = _QUADRANT_FEEL[quad]
    # 同象限多候选按内容微调：负面低唤醒有"没/丢/结束/走了"→ 空，否则闷/失落
    if quad == ("neg", "lo") and re.search(r"没|丢|空|结束|走了|离开", text):
        return words[-1]
    return words[0]


def instantiate(eng, ep, now=None):
    """世界事件 → 雯的情绪实例。只读世界侧字段（what/where/when/who/result），
    不读数据里的 feel/why/v/a。返回 {"feel","valence","arousal","dominance"}。

    同时把冲击写进她的持续情绪状态（appraise）——生活终于能牵动心情了，
    而不是 20 年停在基线上等作者喂 v/a。
    """
    if now is not None and hasattr(eng, "affect") and eng.affect:
        eng.affect.tick(now=now)
    text = "%s %s %s" % (ep.get("what") or "", ep.get("result") or "",
                         ep.get("when") or "")
    # --- 世界侧：客观情绪色 ---
    n_pos, n_neg = len(_POS_RE.findall(text)), len(_NEG_RE.findall(text))
    s_pos, s_neg = len(_STRONG_POS_RE.findall(text)), len(_STRONG_NEG_RE.findall(text))
    base_v = _clamp((n_pos - n_neg + s_pos - s_neg) / 3.0, -0.95, 0.95)
    dv, da = _domain_valence(eng, ep, text)
    base_v = _clamp(base_v + dv, -0.95, 0.95)
    # --- 她侧调制 ---
    r = _identity_relevance(eng, ep, text)
    v = base_v * (1.0 + 0.6 * r)                      # 身份相关 → 冲击放大
    v = _clamp(v + 0.10 * float(eng.affect.state.get("valence", 0.0)), -1.0, 1.0)
    a = 0.28 + 0.10 * (n_pos + n_neg) + 0.15 * (s_pos + s_neg) \
        + 0.15 * (1.0 if _NOVELTY_RE.search(text) else 0.0) \
        + 0.20 * abs(base_v) + da
    # 背景不配兴奋（R143）：氛围/闲聊/日常这类非关键事件是生活的底噪，
    # 感官输入再美也是低唤醒（评价理论：新异性+重要性才推高唤醒）。
    # _key 来自世界层的结构标注（key 事件 = 人生节点）。
    # 例外：强标记事件（举国夺冠/家庭变故）即使非人生节点也确实提神，
    # 封顶放宽到 0.60——强度本身是唤醒的来源，与"是不是她的节点"无关。
    if not ep.get("_key"):
        a = min(a, 0.60 if (s_pos + s_neg) >= 1 else 0.45)
    a = _clamp(a * _relational_boost(eng, ep), 0.05, 0.95)
    d = 0.0
    if re.search("|".join(_CONTROL_POS), text):
        d = 0.2
    elif re.search("|".join(_CONTROL_NEG), text):
        d = -0.2
    feel = _feel_label(text, v, a,
                       is_personal=bool(ep.get("_selfdef") or ep.get("_key")))
    # --- 状态更新（生活牵动心情） ---
    if hasattr(eng, "affect") and eng.affect:
        eng.affect.appraise(v, a * 0.5, d, weight=0.5)
    if os.environ.get("DEBUG_EMOTION"):
        print("[emotion] %s | pos=%d neg=%d spos=%d sneg=%d base=%.2f dv=%.2f r=%.2f state=%.2f -> v=%.2f a=%.2f %s"
              % (str(ep.get("what"))[:18], n_pos, n_neg, s_pos, s_neg,
                 base_v, dv, r, float(eng.affect.state.get("valence", 0.0)),
                 v, a, feel))
    return {"feel": feel, "valence": round(v, 3),
            "arousal": round(a, 3), "dominance": round(d, 3)}
