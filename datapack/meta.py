"""表元数据（L0 结构层）：sourceCode / 提供方 / 原表数据量 / A-B 类 / 是否进入 v0 包。

来源：02_selected/house_advisor_tables_core.csv（27 张核心表）+ 全目录补充（预售证/处罚）。
in_pack=False 的表在 v0 中即「数据缺口」的来源，界面上要如实展示。
"""

SEED = 20261204
PRICE_PRIOR_NOTE = "公开常识价格带先验（待绍兴成交分布校准）"

# 户型标准面积（㎡）——全工程单源（T-R1 单源化：build_pack 租赁定价核与
# api.tools LAYOUT_AREA 共同引用；「不限」是检索层假设口径，留在 api 层追加）。
LAYOUT_AREA = {"1房": 65, "2房": 89, "3房": 119}

# 包版本契约：改 anchors/schema/生成规则后递增；CLI/T02 mock 检测 pack_info.pack_version
# 与此不一致时自动重建，杜绝「代码新、包旧」的静默错数据（grill 自审 F3）。
# v1.0（V2-TD1）：P0 真实表导入——79 真实小区（15 锚保留：xjb/xsa 真实化，asl 转示意盘）。
# v1.1（T-D1/P1）：绍兴成交合同 116,643 行下载到位——月度活跃度按真实季节形状校准；
#   表无成交价字段（省级带价表受限开放），单价分布维持「待校准」如实标注。
# v1.2（T-D5，用户裁定）：B 类剧本扩展覆盖 77 真实小区（价格聚合+物业评级，is_simulated=1）；
#   推翻 v1.0「真实小区无价格数据→缺口退出」子决议——寻房评分需行情/品质环可计分。
# v1.3（T-R1，租房工单组）：租赁数据入包——RENT_AGG 月租带 + RENT_LISTING 模拟挂牌
#   （备案表字段画像构造，is_simulated=1，schema 预留真实替换）+ AGENCY 机构名录 /
#   PUB_RENT 公租房小区两张 A 类真实表（data.hangzhou.gov.cn 直链下载 878 / 6,304 行）。
PACK_VERSION = "v1.3"

TABLES = [
    # ---- 品质环 ----
    {"code": "WC_XQ",  "source": "2quIV/20211108164022952622", "name": "五常小区基本情况", "provider": "余杭区五常街道", "rows_orig": 79, "cls": "A", "ring": "quality", "in_pack": True,  "pending": True},
    {"code": "WC_LD",  "source": "2quIV/20211108164029371112", "name": "五常小区楼栋基本信息", "provider": "余杭区五常街道", "rows_orig": 2373, "cls": "A", "ring": "quality", "in_pack": True,  "pending": True},
    {"code": "WC_DY",  "source": "2quIV/20211108164022842306", "name": "五常小区单元基本信息", "provider": "余杭区五常街道", "rows_orig": 4243, "cls": "A", "ring": "quality", "in_pack": False, "pending": False},
    {"code": "WC_LC",  "source": "2quIV/20211111180737758858", "name": "五常小区楼层基本信息", "provider": "余杭区五常街道", "rows_orig": 34454, "cls": "A", "ring": "quality", "in_pack": False, "pending": False},
    {"code": "FY_SCORE", "source": "YJzuY/20211020154611627512", "name": "杭州市富阳区小区评分", "provider": "富阳区委组织部", "rows_orig": 523, "cls": "A", "ring": "quality", "in_pack": False, "pending": False},
    {"code": "PROPERTY", "source": "S330000TAB0320260712000001", "name": "物业项目信息", "provider": "省建设厅", "rows_orig": 31530, "cls": "B", "ring": "quality", "in_pack": True, "pending": False},
    # ---- 配套环境环 ----
    {"code": "AIR",   "source": "S330000TAB0220180412002526", "name": "设区城市环境空气质量自动监测", "provider": "省生态环境厅", "rows_orig": 8903173, "cls": "A", "ring": "env", "in_pack": True, "pending": False},
    {"code": "WATER", "source": "S330000TAB0220200812000018", "name": "水质自动监测小时数据评价结果", "provider": "省生态环境厅", "rows_orig": 76195017, "cls": "B", "ring": "env", "in_pack": True, "pending": False},
    {"code": "NOISE", "source": "S330000TAB0220200429000020", "name": "城市区域环境噪声", "provider": "省生态环境厅", "rows_orig": 33565, "cls": "A", "ring": "env", "in_pack": True, "pending": False},
    {"code": "KINDER", "source": "S330000TAB0320200624000027", "name": "等级幼儿园信息", "provider": "省教育厅", "rows_orig": 1002, "cls": "A", "ring": "env", "in_pack": True, "pending": False},
    {"code": "MED",   "source": "S330000TAB0220240813000002", "name": "全省定点医疗机构和药店名单", "provider": "省医保局", "rows_orig": 26556, "cls": "A", "ring": "env", "in_pack": True, "pending": False},
    {"code": "FLOOD", "source": "S330000TAB0320260416000002", "name": "浙江省山洪灾害防御对象清单", "provider": "省水利厅", "rows_orig": 66000, "cls": "B", "ring": "env", "in_pack": True, "pending": False},
    # ---- 信用环 ----
    {"code": "PRESALE", "source": "S330000TAB0320210512000002", "name": "商品房预(销)售许可证信息", "provider": "省建设厅", "rows_orig": 39704, "cls": "B", "ring": "market", "in_pack": True, "pending": False},
    {"code": "DEV_QUAL", "source": "S330000TAB0220201222000010", "name": "房地产开发企业暂定资质证书", "provider": "省建设厅", "rows_orig": 407, "cls": "B", "ring": "credit", "in_pack": True, "pending": False},
    {"code": "PENALTY", "source": "S330000TAB0220180412002739", "name": "行政处罚信息", "provider": "省建设厅", "rows_orig": 56, "cls": "B", "ring": "credit", "in_pack": True, "pending": False},
    # ---- 行情环 ----
    {"code": "SX_DEAL", "source": "S330601TAB0220230529000004", "name": "绍兴市存量房住宅成交合同", "provider": "绍兴市建设局", "rows_orig": 116643, "cls": "A", "ring": "market", "in_pack": False, "pending": False, "calibrated": True},
    {"code": "PRICE_AGG", "source": "SYN/agg-from-restricted-contract", "name": "二手房成交价聚合统计", "provider": "省建设厅（受限合同表画像聚合）", "rows_orig": 9690000, "cls": "B", "ring": "market", "in_pack": True, "pending": True, "aggregate_only": True, "calibrated": True},
    # ---- 租赁（T-R1，2026-12-07 租房工单组）----
    {"code": "RENT_AGG", "source": "SYN/agg-from-filing-profile", "name": "住宅租赁月租带聚合", "provider": "省建设厅（受限备案表画像聚合）", "rows_orig": 85401, "cls": "B", "ring": "market", "in_pack": True, "pending": True, "aggregate_only": True},
    {"code": "RENT_LISTING", "source": "SYN/listing-from-filing-profile", "name": "住宅租赁挂牌信息（模拟）", "provider": "省建设厅（受限备案表画像构造）", "rows_orig": 85401, "cls": "B", "ring": "market", "in_pack": True, "pending": True},
    {"code": "AGENCY", "source": "FN3mq/20211104090836458827", "name": "租赁平台机构注册数据信息", "provider": "杭州市住保房管局", "rows_orig": 878, "cls": "A", "ring": "credit", "in_pack": True, "pending": False},
    {"code": "PUB_RENT", "source": "FN3mq/20211104092506582791", "name": "公租房房源小区信息", "provider": "杭州市住保房管局", "rows_orig": 6304, "cls": "A", "ring": "quality", "in_pack": True, "pending": False},
]

TABLE_BY_CODE = {t["code"]: t for t in TABLES}


# 入包表字段结构（V2-T01：get_table_schema 工具的 L0 数据源；未列出的目录表 = 字段结构未录入）
SCHEMAS = {
    "WC_XQ": [("key", "小区唯一键"), ("name", "小区名"), ("district", "区"), ("street", "街道"),
              ("built_from", "建成年起"), ("built_to", "建成年止"), ("buildings", "楼栋数"),
              ("base_price", "先验均价 元/㎡"), ("dev_key", "开发主体键"), ("dev_name", "开发主体名"),
              ("dev_qual", "开发主体资质等级"), ("real_entity", "是否真实实体"),
              ("pending_calibration", "画像待校准")],
    "WC_LD": [("bldg_no", "幢号"), ("floors", "层数"), ("built_year", "建成年"),
              ("has_elev", "有无电梯"), ("pending_calibration", "画像待校准")],
    "DEV_QUAL": [("dev_key", "开发主体键"), ("name", "企业名（虚构名·模拟）"),
                 ("qual", "资质等级"), ("monitored", "是否重点监管")],
    "PENALTY": [("id", "处罚记录号"), ("dev_key", "开发主体键"), ("year", "年份"),
                ("type", "处罚类型"), ("severe", "是否严重"), ("is_simulated", "是否模拟")],
    "PRESALE": [("dev_key", "开发主体键"), ("status", "许可状态"), ("issue_year", "核发年份"),
                ("is_simulated", "是否模拟")],
    "PROPERTY": [("company", "物业公司（虚构名·模拟）"), ("grade", "物业评级"),
                 ("fee", "物业费 元/㎡·月"), ("is_simulated", "是否模拟")],
    "FLOOD": [("street", "街道"), ("village", "村社"), ("level", "风险等级"), ("is_simulated", "是否模拟")],
    "KINDER": [("district", "区县（名录粒度：名称脱敏、无地址，区县级核实）"),
               ("count", "省级认定等级园数量"), ("detail", "构成说明")],
    "MED": [("district", "区县（名录粒度：无地址字段，名称含余杭粗筛）"),
            ("count", "医保定点医疗机构数量"), ("detail", "构成说明")],
    "AIR": [("city", "设区市（监测表粒度：仅城市字段，市级口径）"),
            ("value", "近12月 AQI≤100 达标率"), ("window", "统计窗口"), ("detail", "样本说明")],
    "WATER": [("city", "设区市"), ("value", "水质达标率（B类·模拟）"),
              ("window", "模拟"), ("detail", "锚定说明")],
    "NOISE": [("city", "设区市（监测表粒度：仅市级行政区域码）"),
              ("value", "昼间等效声级中位数 dB"), ("window", "采样期"), ("detail", "样本说明")],
    "PRICE_AGG": [("month", "月份"), ("layout", "户型（2房/3房）"), ("avg_price", "成交均价 元/㎡"),
                  ("deals", "成交套数"), ("is_simulated", "是否模拟")],
    "RENT_AGG": [("community", "小区键"), ("layout", "户型（1房/2房/3房）"),
                 ("median_rent", "月租中位 元/月"), ("p25", "月租 P25 元/月"), ("p75", "月租 P75 元/月"),
                 ("listings", "样本挂牌套数"), ("is_simulated", "是否模拟")],
    "RENT_LISTING": [("community", "小区键"), ("layout", "户型"), ("area", "面积 ㎡"), ("reno", "装修档"),
                     ("floor_desc", "楼层（如 3/18层）"), ("rent_offer", "月租报价 元/月"),
                     ("deposit", "押付方式"), ("term_months", "租期 月"), ("appliances", "家电清单（逗号分隔）"),
                     ("renter_type", "出租方类型（个人直租/中介/品牌公寓）"), ("agency_name", "机构名（直租为空）"),
                     ("risk_flag", "风险标注（rent_anomaly 低价异常/partition 疑似隔断/unregistered_agency 机构不在册，正常为空）"),
                     ("is_simulated", "是否模拟")],
    "AGENCY": [("agency_id", "机构编码"), ("name", "机构名称"), ("credit_code", "统一社会信用代码"),
               ("reg_year", "注册年份")],
    "PUB_RENT": [("community_code", "公租房小区编码"), ("name", "小区名称"), ("district", "所在城区"),
                 ("area_total", "总建筑面积 ㎡"), ("households", "户数")],
}


def src_label(cls: str, pending: bool = False) -> str:
    """证据来源标签：A类·真实 / A类·待校准 / B类·模拟 —— 与草图 S3 的标签体系一致。"""
    if cls == "A":
        return "A类·真实(待校准)" if pending else "A类·真实"
    return "B类·模拟"


def entry_label(source: str, n_type: str, table_code: str | None) -> str:
    """指标行级来源标签（唯一实现，render/checkup_flow/report_html 共用）：
    用户补充 / 数据缺口 / A类·真实(待校准)·表code / B类·模拟·表code。"""
    if source == "USER":
        return "用户补充"
    if n_type == "gap":
        return "数据缺口"
    t = TABLE_BY_CODE.get(table_code, {})
    return f"{src_label(t.get('cls', '?'), t.get('pending', False))}·{table_code}"
