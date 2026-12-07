# -*- coding: utf-8 -*-
"""
生成 UI 数据
================================
从 by_pool/*.json（抽卡记录）+ data/（角色/灵子/规则）生成 ui/data.js

生成后浏览器双击 ui/index.html 即可打开（无需服务器）。
支持脚本模式和 PyInstaller 打包模式。
"""
import glob
import json
import os
import re
import shutil
import sys

# 打包后（exe）用 exe 所在目录，脚本模式用脚本目录
_BASE = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) \
    else os.path.dirname(os.path.abspath(__file__))

BY_POOL = os.path.join(_BASE, "by_pool")
DATA = os.path.join(_BASE, "data")
UI = os.path.join(_BASE, "ui")
OUT_DATA_JS = os.path.join(UI, "data.js")
UI_ASSETS = os.path.join(UI, "assets")

# 卡池顺序（和游戏内对应）
POOL_ORDER = ["弦定观测", "羁点观测", "新手观测", "角色常驻", "灵子常驻"]


def generate(uid="", log=print):
    """生成 ui/data.js，返回记录数"""

    def _log(msg):
        log(msg)

    # 1. 词库
    lib_path = os.path.join(DATA, "词库_完整.json")
    if not os.path.exists(lib_path):
        _log(f"缺少词库: {lib_path}")
        return 0
    lib = json.load(open(lib_path, encoding="utf-8"))
    star_of = {}
    type_of = {}
    for group, items in lib.items():
        star = int(group[0])
        kind = "角色" if "角色" in group else "灵子"
        for n in items:
            star_of[n] = star
            type_of[n] = kind

    # 2. 角色 / 灵子 / 规则（可选）
    def _load(name, key):
        p = os.path.join(DATA, name)
        if os.path.exists(p):
            return json.load(open(p, encoding="utf-8")).get(key, {})
        return {}

    chars = _load("characters.json", "characters")
    souls = _load("souls.json", "souls")
    rules = {}
    rules_path = os.path.join(DATA, "卡池规则.json")
    if os.path.exists(rules_path):
        rules = json.load(open(rules_path, encoding="utf-8"))

    # 3. 读抽卡记录
    files = sorted(glob.glob(os.path.join(BY_POOL, "*.json")))
    if not files:
        _log(f"by_pool 里没有记录: {BY_POOL}")
        return 0

    records = []
    for f in files:
        pool = os.path.splitext(os.path.basename(f))[0]
        rows = json.load(open(f, encoding="utf-8"))   # 新 → 旧
        rows = list(reversed(rows))                    # 转 旧 → 新
        for i, r in enumerate(rows, 1):
            name = r["name"]
            records.append({
                "pool": pool,
                "name": name,
                "stars": r.get("star") or star_of.get(name, 0),
                "type": type_of.get(name, ""),
                "draw": i,
            })

    # 4. 统计每池
    pools = {}
    for pool in POOL_ORDER:
        rows = [r for r in records if r["pool"] == pool]
        if not rows:
            continue
        rows.sort(key=lambda r: r["draw"])
        fives = [r for r in rows if r["stars"] == 5]
        fours = [r for r in rows if r["stars"] == 4]
        threes = [r for r in rows if r["stars"] == 3]

        is_soul = pool in ("羁点观测", "灵子常驻")
        exp = 47 if is_soul else 58
        lucky_line = round(exp * 0.75)
        unlucky_line = round(exp * 1.4)

        five_list = []
        prev = 0
        for r in fives:
            gap = r["draw"] - prev
            if gap <= lucky_line:
                luck = "lucky"
            elif gap >= unlucky_line:
                luck = "unlucky"
            else:
                luck = "average"
            five_list.append({"name": r["name"], "draw": r["draw"],
                              "gap": gap, "luck": luck})
            prev = r["draw"]

        pools[pool] = {
            "total": len(rows),
            "five": len(fives),
            "four": len(fours),
            "three": len(threes),
            "avg": round(len(rows) / len(fives), 1) if fives else None,
            "pity": len(rows) - prev,
            "expected": exp,
            "lucky_line": lucky_line,
            "unlucky_line": unlucky_line,
            "fiveList": five_list,
        }

    data = {
        "uid": uid,
        "generated": __import__("time").strftime("%Y-%m-%d"),
        "records": records,
        "pools": pools,
        "characters": chars,
        "souls": souls,
        "rules": rules,
    }

    # 5. 写 data.js
    os.makedirs(UI, exist_ok=True)
    with open(OUT_DATA_JS, "w", encoding="utf-8") as f:
        f.write("// 自动生成，勿手改\n")
        f.write("const DATA = ")
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write(";\n")

    # 6. 复制图片资源到 ui/assets/
    for src_dir, dst_dir in [
        (os.path.join(DATA, "avatars"), "avatars"),
        (os.path.join(DATA, "soul_icons"), "soul_icons"),
        (os.path.join(DATA, "art"), "art"),
    ]:
        if not os.path.isdir(src_dir):
            continue
        dst = os.path.join(UI_ASSETS, dst_dir)
        if os.path.isdir(dst):
            shutil.rmtree(dst)
        shutil.copytree(src_dir, dst)

    _log(f"UI 数据已生成: {OUT_DATA_JS}")
    _log(f"共 {len(records)} 条记录")
    return len(records)


if __name__ == "__main__":
    generate()
