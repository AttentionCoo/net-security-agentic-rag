"""统一规范查询和个人资料中的条号，避免把正文中的交叉引用当作条文。"""

import re

from app.rag.bm25_tokenizer import normalize

ARTICLE = re.compile(r"第\s*([0-9一二三四五六七八九十百零]+)\s*条")


def article_number(value: str) -> str:
    if value.isdigit() and len(value) <= 2:
        digits = "零一二三四五六七八九"
        tens, ones = divmod(int(value), 10)
        value = (digits[tens] if tens > 1 else "") + ("十" if tens else "")
        value += digits[ones] if ones or not tens else ""
    return "第" + value + "条"


def article_heading(location: str, text: str) -> str:
    for heading in (location, text):
        match = ARTICLE.match(normalize(heading).strip())
        if match:
            return article_number(match[1])
    return ""
