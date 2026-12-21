"""中英文安全术语切分。保留标识符、缩写和中文相邻字，兼顾条款与未登录词。"""

import re
import unicodedata

SPANS = re.compile(r"[a-z0-9]+(?:[-./_][a-z0-9]+)*|[\u3400-\u9fff]+")
FILLER = re.compile(
    r"麻烦|请问|请你|请帮我|告诉我|能否|如何|应该|应该怎么|应当|需要|怎么|处理好|"
    r"哪些|什么|为什么|一下|怎样|可以|做法|有哪些|有没有|具体|请|帮我|关于|我们|是否|问题|"
    r"介绍|解释|简述|说明|总结一下|的|了|和|与|及|在|吗|呢|时|是|有|要|对|中|下|为|被|该|还|或|那"
)


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def tokenize(text: str) -> list[str]:
    tokens = []
    for span in SPANS.findall(normalize(text)):
        if span[0].isascii():
            tokens.append(span)
            if not span.isalnum():
                tokens.extend(part for part in re.split("[-./_]", span) if len(part) > 1)
        else:
            tokens.extend(span[i:i + 2] for i in range(len(span) - 1))
    return tokens


def important(text: str) -> frozenset[str]:
    return frozenset(tokenize(FILLER.sub(" ", normalize(text)))) - {
        "a", "is", "are", "how", "why", "when", "of", "and", "do", "what", "to", "the",
        "an", "in", "can", "for", "my", "i", "should", "it", "with", "on",
    }
