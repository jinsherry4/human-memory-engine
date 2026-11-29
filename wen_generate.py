# -*- coding: utf-8 -*-
"""wen_generate.py — 两段式 say() 的生成器接口（§19 第二梯）。

架构（Levelt 三段，方法文档 §19.1）：
  引擎心智层 = Conceptualizer（表达意图：引用哪些记忆/情绪/置信/对谁说/不说什么）
  本模块     = Formulator+Articulator 的可插拔出口
  三道闸     = Self-monitoring（内部言语出口前自查，不是事后过滤器）

生成器可选：环境变量 WEN_LLM_URL 指向 OpenAI 兼容端点时启用；
未设置时 generate() 返回 None，调用方退回 wen_say 语料层——零行为变化。
LLM 生成引入幻觉风险，出口必须过两道硬闸：
  fact_gate  生成文本引用的库内记忆必须指回本次命中的痕迹（§5.8 DRM 边界同款）
  style_gate 语言指纹与反模式（DS-COMM-01 第二章/第十一章：公文腔/客服腔/模板腔）
"""
import json
import os
import re
import urllib.request

# DS-COMM-01 第二章 2.2 + 第十一章 反模式：出现在输出里即判不合格。
# 不是禁词表替代语用判断——是生成出口的最小自检（§11.1 同款边界）。
BANNED_PATTERNS = ("我理解你的感受", "综上所述", "如有其他问题", "作为人工智能",
                   "作为AI", "保持冷静", "希望你能理解", "针对你提出的",
                   "首先，", "其次，", "日常生活中", "值得注意")
MAX_OUT_LEN = 120


def build_prompt(intent):
    """分层 prompt（§19.6：persona drift 对策——身份/意图/证据/约束分层注入）。"""
    refs = []
    for e in intent.get("event_refs") or []:
        refs.append("・%s（%s）%s" % (e.get("what", ""), e.get("when", ""),
                                      e.get("result", "")))
    avoid = intent.get("avoid") or []
    parts = [
        "你是%s，%s的摄影学生。用一句自然的中文口语回答，"
        "中位长度不超过%s个字，不用书面腔。" % (
            intent.get("name", "雯"), intent.get("age", "20"),
            intent.get("max_len", 24)),
        "只允许引用下面这些你亲身经历的事，禁止编造任何其他事件：",
    ] + (refs or ["（无）"])
    if intent.get("affect") is not None:
        parts.append("当前心情：%s" % intent["affect"])
    if intent.get("confidence") is not None:
        lvl = ("确定" if intent["confidence"] >= 0.8
               else "大概" if intent["confidence"] >= 0.55 else "不确定")
        parts.append("记忆把握：%s（把握不足时用对应的语气，不要装确定）" % lvl)
    if avoid:
        parts.append("不要主动提：%s" % "、".join(avoid))
    if intent.get("register") == "师长":
        parts.append("对师长说话：不用语气词收尾，不用随意立场副词。")
    parts.append("禁止出现这些表达：%s" % "、".join(BANNED_PATTERNS[:6]))
    q = re.sub(r"[\r\n\t]+", " ", str(intent.get("question") or ""))[:200]
    parts.append("用户说：%s" % q)
    return "\n".join(parts)


def generate(intent, llm_url=None, timeout=12):
    """调 LLM 端点渲染措辞。未配置/失败/空返回 → None（调用方退回语料层）。"""
    url = llm_url or os.environ.get("WEN_LLM_URL")
    if not url:
        return None
    prompt = build_prompt(intent)
    body = json.dumps({
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.8, "max_tokens": 120, "stream": False,
    }).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = (data.get("choices") or [{}])[0].get("message", {}).get("content")
        text = (text or "").strip()
        return text[:MAX_OUT_LEN] or None
    except Exception:
        return None


def style_gate(text):
    """语言指纹与反模式闸。返回 (ok, 原因)。"""
    if not text:
        return False, "空输出"
    if len(text) > MAX_OUT_LEN:
        return False, "超长(%d>%d)" % (len(text), MAX_OUT_LEN)
    for b in BANNED_PATTERNS:
        if b in text:
            return False, "反模式:%s" % b
    return True, ""


def fact_gate(text, ref_whats, catalog_whats):
    """事实闸（硬）：文本引用的库内记忆片段必须指回本次命中的痕迹。

    ref_whats      本次表达意图引用的记忆 what 列表
    catalog_whats  全库记忆 what 列表（检测未引用的断言）
    """
    refs = [w for w in (ref_whats or []) if w]
    for w in catalog_whats:
        if len(w) < 6 or w[:6] not in text:
            continue
        if not any(r[:8] in w or w[:8] in r for r in refs):
            return False, "断言未引用: %s" % w[:12]
    return True, ""
