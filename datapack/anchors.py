"""L1 画像锚：小区名单 + 开发商（虚构名） + 剧本指派。

合规红线：
- 真实小区（西溪北苑/岸上蓝山/西溪水岸，五常存量/安置盘）只挂画像字段（pending_calibration=1）；
- 处罚剧本只落在虚构开发主体上，绝不给真实房企安处罚记录；
- 示意新盘（未来里/溪望府/云麓公寓等）与 02_sketch 草图同名，全程 is_simulated。

锚列表顺序不变式（T01a 起冻结，T03 v4.1 重录后为 93/90/83/54/49/46）：
- build_pack 的 rng 按 ANCHORS 列表顺序消费随机数，前 6 锚的随机序列已被人工验收基线
  锁定，新锚一律**追加在列表末尾**，禁止插入/重排；
- 性价比 R-MKT-04 用全包先验价中位数（28500 = 原六锚中位 (28000+29000)/2）作同片区中位，
  新锚价格按「4 低 + 1 中 + 4 高」分布钉住中位，保证基线不漂（test_engine_baseline.py 兜底）；
- 溪望府（xwf 五常 / xwf2 西湖转塘）为同名对，专供实体消歧用例。
"""

ANCHORS = [
    # key, 名称, 街道, 建成区间, 栋数, 先验均价(元/㎡), 地理置信, 剧本
    {"key": "xjb",  "name": "西溪北苑", "street": "五常街道", "built": (1998, 2005), "buildings": 18, "base_price": 27000, "geo_conf": 0.90, "script": "RED",    "real": True,  "dev": "xiji_touzi"},
    {"key": "asl",  "name": "岸上蓝山", "street": "五常街道", "built": (2006, 2010), "buildings": 22, "base_price": 29000, "geo_conf": 0.80, "script": "YELLOW", "real": True,  "dev": "anshan_js"},
    {"key": "xsa",  "name": "西溪水岸", "street": "五常街道", "built": (2012, 2016), "buildings": 14, "base_price": 24000, "geo_conf": 0.80, "script": "GREEN",  "real": True,  "dev": "xiji_touzi"},
    {"key": "wll",  "name": "未来里",   "street": "仓前街道", "built": (2015, 2018), "buildings": 30, "base_price": 31000, "geo_conf": 0.75, "script": "GREEN",  "real": False, "dev": "weilai_kj"},
    {"key": "xwf",  "name": "溪望府",   "street": "五常街道", "built": (2016, 2019), "buildings": 16, "base_price": 30500, "geo_conf": 0.70, "script": "PRESALE_MORTGAGED", "real": False, "dev": "xiwang_fz"},
    {"key": "yla",  "name": "云麓公寓", "street": "五常街道", "built": (2013, 2016), "buildings": 20, "base_price": 28000, "geo_conf": 0.70, "script": "GREEN",  "real": False, "dev": "yunlu_zz"},
    # ---- T01a 扩充（一律追加在末尾：保护前 6 锚的 rng 序列与六锚基线）----
    # 同名消歧对：与五常溪望府同名，不同区划（西湖区转塘街道）、不同楼龄/栋数
    {"key": "xwf2", "name": "溪望府",   "street": "转塘街道", "built": (2008, 2012), "buildings": 8,  "base_price": 23000, "geo_conf": 0.50, "script": "GREEN", "real": False, "dev": "yunlu_zz"},
    # 未科新盘画像 ×2（built_to≥2023 的新盘必须配预售证记录，否则触发「无证在售」重大项）
    {"key": "wkl",  "name": "未科澜庭", "street": "仓前街道", "built": (2020, 2023), "buildings": 12, "base_price": 32000, "geo_conf": 0.60, "script": "GREEN", "real": False, "dev": "weilai_kj"},
    {"key": "wkyg", "name": "云谷公寓", "street": "仓前街道", "built": (2019, 2022), "buildings": 10, "base_price": 28500, "geo_conf": 0.60, "script": "GREEN", "real": False, "dev": "weilai_kj"},
    # 五常存量/次新画像（价格分布钉住全局中位 28500：本段 4 低 + 1 中 + 4 高）
    {"key": "xjyx", "name": "西溪逸轩",   "street": "五常街道", "built": (2003, 2006), "buildings": 9,  "base_price": 25000, "geo_conf": 0.55, "script": "GREEN", "real": False, "dev": "xiwang_fz"},
    {"key": "xjhj", "name": "西溪汇景苑", "street": "五常街道", "built": (2009, 2012), "buildings": 11, "base_price": 26000, "geo_conf": 0.55, "script": "GREEN", "real": False, "dev": "xiwang_fz"},
    {"key": "wcgx", "name": "五常港新寓", "street": "五常街道", "built": (2001, 2004), "buildings": 6,  "base_price": 25500, "geo_conf": 0.50, "script": "GREEN", "real": False, "dev": "anshan_js"},
    {"key": "jcd",  "name": "荆长苑",     "street": "五常街道", "built": (2007, 2010), "buildings": 13, "base_price": 29500, "geo_conf": 0.55, "script": "GREEN", "real": False, "dev": "yunlu_zz"},
    {"key": "wcty", "name": "五常庭院",   "street": "五常街道", "built": (2012, 2015), "buildings": 10, "base_price": 29000, "geo_conf": 0.55, "script": "GREEN", "real": False, "dev": "xiwang_fz"},
    {"key": "wyf",  "name": "文一府",     "street": "五常街道", "built": (2014, 2017), "buildings": 14, "base_price": 33000, "geo_conf": 0.55, "script": "GREEN", "real": False, "dev": "weilai_kj"},
]

DEVELOPERS = [
    # 全部为虚构企业名（含安置盘开发主体），is_simulated=1
    {"key": "xiji_touzi", "name": "杭州西溪投资置业有限公司", "qual": "二级", "monitored": True},
    {"key": "anshan_js",  "name": "杭州岸山建设开发有限公司", "qual": "三级", "monitored": False},
    {"key": "weilai_kj",  "name": "杭州未来科技城置业有限公司", "qual": "一级", "monitored": False},
    {"key": "xiwang_fz",  "name": "杭州溪望府置业有限公司", "qual": "二级", "monitored": False},
    {"key": "yunlu_zz",   "name": "杭州云麓置业有限公司", "qual": "二级", "monitored": False},
]

# 处罚剧本（全部挂虚构主体）：
#  - xiji_touzi（西溪北苑开发主体）：近3年 2 条严重处罚 → 信用环红 · veto（演示主剧本）
#  - anshan_js（岸上蓝山）：近3年 1 条非严重处罚 → 信用环黄
PENALTY_SCRIPT = [
    {"dev": "xiji_touzi", "year": 2025, "type": "未按规划许可建设（擅自变更）", "severe": True},
    {"dev": "xiji_touzi", "year": 2024, "type": "安全生产违规（大额罚款）", "severe": True},
    {"dev": "anshan_js",  "year": 2025, "type": "消防验收资料不规范（小额罚款）", "severe": False},
]

# 预售证剧本：溪望府 = 抵押（黄）；未来里 = 有效；2015 年前建成的存量盘 = 现房不适用
# wkl（2020–2023 新盘）必须持有效预售证，否则触发「无证在售」重大项
PRESALE_SCRIPT = {
    "xwf": {"status": "抵押", "year": 2023},
    "wll": {"status": "有效", "year": 2016},
    "wkl": {"status": "有效", "year": 2022},
}

# 物业评级剧本：岸上蓝山 C 级（品质黄素材），新盘 A，其余 B
PROPERTY_GRADES = {"xjb": "B", "asl": "C", "xsa": "B", "wll": "A", "xwf": "B", "yla": "B",
                   "xwf2": "B", "wkl": "A", "wkyg": "B", "xjyx": "B", "xjhj": "B",
                   "wcgx": "C", "jcd": "B", "wcty": "B", "wyf": "B"}

# 山洪风险点（余杭区画像，B 类）：五常湿地边缘 1 个低风险命中西溪水岸，其余不命中小区
FLOOD_POINTS = [
    {"street": "五常街道", "village": "西溪湿地北片区", "level": "低", "hit": "xsa"},
    {"street": "径山镇", "village": "径山脚片区", "level": "中", "hit": None},
    {"street": "鸬鸟镇", "village": "鸬鸟山北麓", "level": "中", "hit": None},
    {"street": "瓶窑镇", "village": "瓶窑南山片", "level": "低", "hit": None},
    {"street": "黄湖镇", "village": "黄湖溪沿线", "level": "低", "hit": None},
]

# 成交活跃度剧本：岸上蓝山/五常港新寓冷门（月均 <1 套 → 黄素材）
DEALS_PER_MONTH = {"xjb": 4.2, "asl": 0.6, "xsa": 1.8, "wll": 3.5, "xwf": 2.2, "yla": 2.8,
                   "xwf2": 1.5, "wkl": 3.8, "wkyg": 2.5, "xjyx": 1.2, "xjhj": 2.0,
                   "wcgx": 0.8, "jcd": 1.6, "wcty": 2.4, "wyf": 4.5}
