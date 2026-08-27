#!/usr/bin/env python3
"""口播稿阿拉伯数字→中文数字转换(2026-08-09 Ben 铁律:进 TTS 前数字必须全中文)

用法:
    python3 arabic_to_chinese.py input.txt             # 就地转换(校验不过不写)
    python3 arabic_to_chinese.py input.txt output.txt  # 输出到新文件

规则:
- 普通数字按中文读数: 38→三十八, 13→十三, 50→五十
- 年份(4位数字后紧跟"年")逐年位读: 2026年→二零二六年(不是"二千零二十六年")
- 20以下含"十"开头: 15→十五, 13→十三, 10→十

校验(不过则拒绝写入):
1. 转换后零阿拉伯数字残留
2. 去掉所有数字字符(阿拉伯+中文)后,原文与译文逐字符一致——只动数字,一字不改
   ⚠️ 必须同时 strip 阿拉伯和中文数字,只 strip 阿拉伯会误报"其余字符不一致"
"""
import re
import sys

DIGITS = "零一二三四五六七八九"
UNITS = ["", "十", "百", "千"]


def num2cn(n: int) -> str:
    if n == 0:
        return "零"
    if n < 10:
        return DIGITS[n]
    if n < 20:
        return "十" + (DIGITS[n % 10] if n % 10 else "")
    s = str(n)
    parts = []
    ln = len(s)
    for i, ch in enumerate(s):
        d = int(ch)
        if d == 0:
            if parts and parts[-1] != "零":
                parts.append("零")
        else:
            parts.append(DIGITS[d])
            parts.append(UNITS[ln - 1 - i])
    return "".join(parts).rstrip("零")


def year2cn(n: int) -> str:
    """年份逐年位读: 2026 -> 二零二六"""
    return "".join(DIGITS[int(ch)] for ch in str(n))


def convert(text: str) -> str:
    def repl(m):
        num = m.group(0)
        # 年份: 4位数字且后紧跟"年" → 逐年位读
        if len(num) == 4 and text[m.end():m.end() + 1] == "年":
            return year2cn(int(num))
        return num2cn(int(num))

    return re.sub(r"\d+", repl, text)


def validate(orig: str, new: str):
    errs = []
    leftover = re.findall(r"\d", new)
    if leftover:
        errs.append(f"残留阿拉伯数字: {leftover}")
    strip = lambda s: re.sub(r"[\d零一二三四五六七八九十百千]", "", s)
    if strip(orig) != strip(new):
        errs.append("去掉数字后其余字符不一致(动了数字以外的东西)")
    return errs


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else src
    text = open(src, encoding="utf-8").read()
    new = convert(text)
    errs = validate(text, new)
    if errs:
        print("❌ 校验失败,未写入:")
        for e in errs:
            print("  -", e)
        sys.exit(1)
    open(dst, "w", encoding="utf-8").write(new)
    print(f"✅ 已转换: {src} → {dst}")


if __name__ == "__main__":
    main()
