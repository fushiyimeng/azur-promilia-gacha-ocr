# -*- coding: utf-8 -*-
"""
把 by_pool/ 的数据转成 AP-Url 的 records.json 格式
================================
AP-Url 认的格式：
    data/user/<UID>/records.json
    {
      "schema": "lsxy-gacha-ocr",
      "schema_version": 1,
      "uid": "...",
      "records": [ {pool_category, time, name, type, stars, pool_name,
                    page, row, draw_index, position_verified, source, ...}, ... ]
    }

我们的数据只有 name/star/seq，需要补：
    - type：从词库判断（灵子/角色）
    - pool_name：从卡池对照
    - draw_index：按时间顺序编号（旧 → 新递增）
    - time：没有真实时间，按顺序造（旧 → 新，每 10 分钟一条）
    - page/row：按 5 条一页推算
"""
import glob
import json
import os
from datetime import datetime, timedelta

# 路径
BY_POOL_DIR = r"C:\Users\LiuHu\Desktop\test\蓝原\by_pool"
LIB_FILE = r"C:\Users\LiuHu\Desktop\test\蓝原\词库_完整.json"
POOL_MAP_FILE = r"C:\Users\LiuHu\Desktop\test\蓝原\卡池对照.json"
OUT_DIR = r"C:\Users\LiuHu\Documents\deepseek-harness\default-workspace\AP-Url\data\user"

UID = "14538756839"
# 造时间的基准：最新一条的时间，往前每 10 分钟一条
BASE_TIME = datetime(2026, 12, 7, 20, 0)


def load_type_map():
    """词库 -> {名称: 类型} 和 {名称: 星级}"""
    lib = json.load(open(LIB_FILE, encoding="utf-8"))
    type_of = {}
    star_of = {}
    for group, items in lib.items():
        # group 形如 "5星角色" / "5星灵子"
        star = int(group[0])
        kind = "角色" if "角色" in group else "灵子"
        for n in items:
            type_of[n] = kind
            star_of[n] = star
    return type_of, star_of


def main():
    type_of, star_of = load_type_map()
    pool_map = json.load(open(POOL_MAP_FILE, encoding="utf-8"))  # 卡池名 -> 分类

    # 反向：分类 -> 卡池名
    cat_to_pool = {v: k for k, v in pool_map.items()}

    files = sorted(glob.glob(os.path.join(BY_POOL_DIR, "*.json")))
    print(f"读取 {len(files)} 个卡池文件")

    all_records = []
    for f in files:
        pool_cat = os.path.splitext(os.path.basename(f))[0]  # 弦定观测
        records = json.load(open(f, encoding="utf-8"))
        pool_name = cat_to_pool.get(pool_cat, "")

        # 文件里顺序是 新 → 旧，反转成 旧 → 新
        records = list(reversed(records))

        for i, r in enumerate(records, 1):
            name = r["name"]
            stars = r.get("star") or star_of.get(name, 0)
            # 造时间：最早的时间最早，每 10 分钟一条
            total = len(records)
            t = BASE_TIME - timedelta(minutes=10 * (total - i))
            if i == total:
                t = BASE_TIME

            all_records.append({
                "pool_category": pool_cat,
                "time": t.strftime("%Y-%m-%d %H:%M"),
                "name": name,
                "type": type_of.get(name, ""),
                "stars": stars,
                "pool_name": pool_name,
                "page": (i - 1) // 5 + 1,
                "row": (i - 1) % 5 + 1,
                "raw_name": f"{name}({stars}星)",
                "suspect": False,
                "source": "import",
                "position_verified": True,
                "draw_index": i,
                "gold_conflict": False,
                "rarity_unverified": False,
                "ocr_confidence": 1.0,
                "ocr_retries": 0,
            })
        print(f"  {pool_cat}: {len(records)} 条（卡池名 {pool_name}）")

    os.makedirs(os.path.join(OUT_DIR, UID), exist_ok=True)
    out_path = os.path.join(OUT_DIR, UID, "records.json")
    doc = {
        "schema": "lsxy-gacha-ocr",
        "schema_version": 1,
        "uid": UID,
        "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "records": all_records,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)

    print(f"\n共 {len(all_records)} 条")
    print(f"写入: {out_path}")

    # 统计
    from collections import Counter
    print("\n按卡池:", dict(Counter(r["pool_category"] for r in all_records)))
    print("按星级:", dict(Counter(r["stars"] for r in all_records)))
    print("按类型:", dict(Counter(r["type"] for r in all_records)))


if __name__ == "__main__":
    main()
