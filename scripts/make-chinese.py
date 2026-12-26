#!/usr/bin/env python3
"""Writes station/chinese.txt, the word list of the Chinese keys. Needs two downloads from PyPI, see docs/LICENCES.md:

pip download --no-deps --no-binary jieba jieba==0.42.1        the words, and how often each one is used
pip install --target readings pypinyin==0.56.0                how they are pronounced
python3 scripts/make-chinese.py jieba-0.42.1/jieba/dict.txt readings

Each line is one reading, a tab, and its words with their counts, the most used first: "ni hao<tab>你好20725".
"""
import collections
import re
import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parent.parent / "station" / "chinese.txt"
WORDS = 40000

# The counts come from newspapers and novels. These words are common in messages and on the radio, so they count more.
OFTEN = """
你好 您好 大家好 早安 早上好 上午好 下午好 晚上好 晚安 再见 明天见 一会儿见 回头见 谢谢 谢谢你 多谢 不客气 不用谢 对不起 不好意思 没关系 没事 没问题 好的 好吧 可以 不可以 不行
是的 不是 知道了 不知道 明白 收到 等一下 等等 马上 马上到 快到了 到了 到家了 在家 出门 回家 上班 下班 吃饭 吃饭了 睡觉 起床 路上 小心 注意安全 一路平安 辛苦了 加油 恭喜 祝贺 欢迎
生日快乐 新年快乐 春节快乐 圣诞快乐 圣诞节 节日快乐 周末愉快 哪里 哪儿 这里 那里 什么 什么时候 怎么 怎么样 为什么 多少 几点 今天 明天 昨天 现在 刚才 晚上 早上 中午 下午
爸爸 妈妈 爷爷 奶奶 孩子 朋友 帮忙 帮助 救命 紧急 受伤 医院 安全 危险 停电 有电 没电 没电了 电池 充电 太阳能 天气 下雨 下雪 打雷 很冷 很热 很好 不错 喜欢 我爱你 想你
信号 信号很好 信号不好 听到 听得到 听不到 听到了 听到你了 回复 请回复 测试 测试一下 消息 短信 频道 频率 节点 中继 中继器 中继站 天线 电台 对讲机 业余无线电 无线电 网关 网络 在线 离线 位置 坐标 海拔
距离 公里 山上 山顶 设备 固件 升级 更新 重启 手机 电脑 中文 英文 中国 我的 你的 他的 她的 我们 你们 他们 我在 你在 在吗 有人吗 试试 呼叫 噪音 功率 干扰 发送 接收
""".split()
BOOST = 20000


def simple(word):
    """Simplified characters only, those of the standard GB 2312."""
    try:
        word.encode("gb2312")
    except UnicodeEncodeError:
        return False
    return all("\u4e00" <= c <= "\u9fff" for c in word)


def main(words_file, readings):
    sys.path.insert(0, readings)
    from pypinyin import Style, lazy_pinyin, pinyin

    counts = {word: int(count) for word, count, *_ in map(str.split, Path(words_file).read_text(encoding="utf-8").splitlines()) if simple(word)}
    long = sorted((w for w in counts if 2 <= len(w) <= 6), key=lambda w: (-counts[w], w))[:WORDS]
    lines = collections.defaultdict(dict)
    for word in {*long, *OFTEN}:
        lines[" ".join(lazy_pinyin(word))][word] = counts.get(word, 0) + (BOOST if word in OFTEN else 0)
    for high in range(0xB0, 0xF8):
        for low in range(0xA1, 0xFF):
            try:
                sign = bytes([high, low]).decode("gb2312")
            except UnicodeDecodeError:
                continue
            usual = lazy_pinyin(sign)[0]
            for reading in set(pinyin(sign, style=Style.NORMAL, heteronym=True)[0]):
                lines[reading][sign] = counts.get(sign, 1) if reading == usual else max(1, counts.get(sign, 1) // 20)
    text = "".join(f"{reading}\t{' '.join(f'{w}{n}' for w, n in sorted(found.items(), key=lambda one: (-one[1], one[0])))}\n"
                   for reading, found in sorted((r.replace("ü", "v"), f) for r, f in lines.items()) if re.fullmatch("[a-z ]+", reading))
    TARGET.write_text(text, encoding="utf-8")
    print(f"{len(text.encode())} bytes, {len(lines)} readings")


if __name__ == "__main__":
    main(*sys.argv[1:])
