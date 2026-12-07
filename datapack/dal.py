"""统一数据访问层（DAL）—— T01a。

原则：上层（rules / report / api）一律通过 DAL 取数，禁止裸 SQL 直连 pack。
所有返回行自动携带来源元数据（表 code / sourceCode / 表名 / 提供方 / A-B 类），
行级 `is_simulated` / `pending_calibration` 由建包时写入、DAL 原样透出——
证据卡三段式的「查了哪张表」与界面 A类/B类/待校准 标注由此统一，不再散落硬编码。

实体消歧（地址库查询）：find_community_candidates / resolve_community。
同名/相近小区 ≥2 个候选时，resolve_community 返回 key=None + 候选列表，
调用方必须出结构化选项（区划路径 + 楼龄/栋数）让用户点选——不允许默认取第一个。
"""

import sqlite3

# v0 包物理表 → 目录表元数据 code 的映射（证明每张物理表「是哪张政务表」）
_TABLE_META_CODE = {
    "communities": "WC_XQ",
    "buildings": "WC_LD",
    "developers": "DEV_QUAL",
    "penalties": "PENALTY",
    "presale_permits": "PRESALE",
    "property_projects": "PROPERTY",
    "flood_points": "FLOOD",
    "price_agg": "PRICE_AGG",
    "env_facilities": "KINDER",           # 同物理表承载 KINDER/MED 两目录行（kind 列区分）
    "env_monitor": "AIR",                 # 同物理表承载 AIR/NOISE/WATER（kind 列区分）
    "rent_agg": "RENT_AGG",
    "rent_listings": "RENT_LISTING",
    "rent_agencies": "AGENCY",
    "pub_rent": "PUB_RENT",
}

_PROV_KEYS = ("table_code", "source_code", "table_name", "provider", "cls", "rows_orig")


class DAL:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self._median: float | None = None   # 实例级缓存：同包常量聚合（批量评分每盘都问）
        self._meta: dict[str, dict] = {}
        cur = self.conn.execute(
            "SELECT code, source, name, provider, rows_orig, cls, in_pack, pending,"
            " aggregate_only, calibrated FROM meta_tables")
        for code, source, name, provider, rows_orig, cls, in_pack, pending, agg, cal in cur.fetchall():
            self._meta[code] = {"table_code": code, "source_code": source, "table_name": name,
                                "provider": provider, "rows_orig": rows_orig, "cls": cls,
                                "in_pack": bool(in_pack), "pending": bool(pending),
                                "aggregate_only": bool(agg), "calibrated": bool(cal)}

    # ---- 元数据 ----

    def table_meta(self, code: str) -> dict:
        """目录表元数据（含缺口表）：证据卡来源标签与 gap 指标用。"""
        return dict(self._meta[code])

    def tables(self) -> list[dict]:
        return [dict(self._meta[c]) for c in sorted(self._meta)]

    def pack_info(self) -> dict:
        """包级信息（pack_version/seed/months_axis）——stale 检测与诚实性展示用。"""
        return {k: v for k, v in self.conn.execute("SELECT k, v FROM pack_info")}

    # ---- 内部：执行 + 附加来源元数据 ----

    def _fetch(self, table: str, sql: str, params=()) -> list[dict]:
        code = _TABLE_META_CODE[table]
        prov = {k: v for k, v in self._meta[code].items()
                if k not in ("table_code", "in_pack", "pending", "aggregate_only")}
        cur = self.conn.execute(sql, params)
        cols = [d[0] for d in cur.description]
        rows = []
        for r in cur.fetchall():
            row = dict(zip(cols, r))
            row.update(prov)
            row["table_code"] = code
            rows.append(row)
        return rows

    def _fetch1(self, table: str, sql: str, params=()):
        rows = self._fetch(table, sql, params)
        return rows[0] if rows else None

    # ---- 实体消歧（地址库）----

    _CAND_COLS = ("SELECT key, name, district, street, built_from, built_to, buildings,"
                  " base_price, real_entity, pending_calibration FROM communities")

    @staticmethod
    def _edit_distance(a: str, b: str) -> int:
        """Levenshtein（短小区名专用，包内 ~92 行全量排序零成本）。"""
        if len(a) < len(b):
            a, b = b, a
        prev = list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            cur = [i]
            for j, cb in enumerate(b, 1):
                cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
            prev = cur
        return prev[-1]

    def find_community_candidates(self, query: str, limit: int = 8) -> list[dict]:
        """同名/相近小区检索。精确同名优先，其次包含匹配（相近名）；仍不足时按
        编辑距离模糊兜底（SR1 实测：错字「西西北苑」与「西溪北苑」无包含关系，
        LIKE 层 0 命中——相似度排序让最接近的真名进消歧卡首位，小白少打一次字）。

        返回候选带 addr_path（区划路径）与 built_span（楼龄区间）、buildings（栋数），
        供结构化选项做区分度展示。"""
        q = (query or "").strip()
        if not q:
            return []
        esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")   # 用户输入不作为通配符
        exact = self._fetch("communities", f"{self._CAND_COLS} WHERE name=? ORDER BY name", (q,))
        like = [] if len(exact) >= limit else self._fetch(
            "communities", f"{self._CAND_COLS} WHERE name LIKE ? ESCAPE '\\' AND name<>? ORDER BY name",
            (f"%{esc}%", q))
        out = exact + like
        # 模糊兜底只在**零命中**且查询纯中文/字母数字时启用：exact/like 有果即不掺沙
        # （同名消歧与唯一命中语义不容污染）；含 %_\ 的输入保 F4 裁定（字面量、不联想）
        if not out and not (set(q) & set("%_\\")):
            threshold = max(2, len(q) // 3)
            fuzzy = sorted(
                (c for c in self._fetch("communities", self._CAND_COLS)
                 if self._edit_distance(q, c["name"]) <= threshold),
                key=lambda c: self._edit_distance(q, c["name"]))
            out = fuzzy[:limit]
        return [{**c,
                 "addr_path": f"{c['district']}{c['street']}",
                 "built_span": f"{c['built_from']}–{c['built_to']}"} for c in out[:limit]]

    def resolve_community(self, query: str) -> tuple[str | None, list[dict]]:
        """把用户输入解析到小区。返回 (key, candidates)：

        - 唯一命中 → (key, [该候选])，调用方直接续跑；
        - 多候选（同名/相近）→ (None, candidates)，调用方必须出选项让用户点选；
        - 零命中 → (None, [])。
        结构上不允许「默认取第一个」。"""
        cands = self.find_community_candidates(query)
        if len(cands) == 1:
            return cands[0]["key"], cands
        return None, cands

    # ---- 体检取数（行级带 is_simulated / pending_calibration 列 + 表级元数据）----

    def get_community(self, key: str) -> dict | None:
        """小区画像行 + 开发主体（dev_community 归属），engine/报告的主入口。"""
        return self._fetch1(
            "communities",
            "SELECT c.key, c.name, c.street, c.district, c.built_from, c.built_to, c.buildings,"
            " c.base_price, c.geo_conf, c.real_entity, c.pending_calibration,"
            " d.dev_key, d.name AS dev_name, d.qual AS dev_qual, d.monitored AS dev_monitored"
            " FROM communities c JOIN dev_community dc ON dc.community=c.key"
            " JOIN developers d ON d.dev_key=dc.dev_key WHERE c.key=?", (key,))

    def get_buildings(self, community_key: str) -> list[dict]:
        return self._fetch("buildings",
                           "SELECT bldg_no, floors, built_year, has_elev, pending_calibration"
                           " FROM buildings WHERE community=? ORDER BY bldg_no", (community_key,))

    def get_developer(self, dev_key: str) -> dict | None:
        """开发主体行（V2-T01：query_data(DEV_QUAL) 的取数入口）。"""
        return self._fetch1("developers",
                            "SELECT dev_key, name, qual, monitored FROM developers WHERE dev_key=?",
                            (dev_key,))

    def get_penalties(self, dev_key: str, since_year: int | None = None) -> list[dict]:
        if since_year is None:
            return self._fetch("penalties",
                               "SELECT id, dev_key, year, type, severe, is_simulated"
                               " FROM penalties WHERE dev_key=? ORDER BY year DESC", (dev_key,))
        return self._fetch("penalties",
                           "SELECT id, dev_key, year, type, severe, is_simulated"
                           " FROM penalties WHERE dev_key=? AND year>=? ORDER BY year DESC",
                           (dev_key, since_year))

    def get_presale(self, community_key: str) -> dict | None:
        return self._fetch1("presale_permits",
                            "SELECT dev_key, status, issue_year, is_simulated"
                            " FROM presale_permits WHERE community=?", (community_key,))

    def get_property_project(self, community_key: str) -> dict | None:
        return self._fetch1("property_projects",
                            "SELECT company, grade, fee, is_simulated"
                            " FROM property_projects WHERE community=?", (community_key,))

    def get_flood_hit(self, community_key: str) -> dict | None:
        return self._fetch1("flood_points",
                            "SELECT street, village, level, is_simulated"
                            " FROM flood_points WHERE hit_community=?", (community_key,))

    def get_env_facility(self, kind: str, district: str) -> dict | None:
        """T-D2（P2-a）：区县级机构名录聚合行（kind: kinder/med）。
        KINDER/MED 共用物理表 env_facilities，来源元数据按 kind 归到各自目录行。"""
        row = self._fetch1("env_facilities",
                           "SELECT kind, district, count, detail"
                           " FROM env_facilities WHERE kind=? AND district=?", (kind, district))
        if row is None:
            return None
        code = "KINDER" if kind == "kinder" else "MED"
        meta = dict(self._meta[code])
        meta.pop("in_pack", None); meta.pop("pending", None); meta.pop("aggregate_only", None)
        meta.pop("calibrated", None); meta.pop("ring", None)
        return {**row, **meta}

    def get_env_monitor(self, kind: str) -> dict | None:
        """T-D3（P2-b）：环境监测设区市级聚合行（kind: air/noise/water）。"""
        row = self._fetch1("env_monitor",
                           "SELECT kind, city, metric, value, window, detail, is_simulated"
                           " FROM env_monitor WHERE kind=?", (kind,))
        if row is None:
            return None
        code = {"air": "AIR", "noise": "NOISE", "water": "WATER"}[kind]
        meta = dict(self._meta[code])
        for k in ("in_pack", "pending", "aggregate_only", "calibrated", "ring"):
            meta.pop(k, None)
        return {**row, **meta}

    def get_price_rows(self, community_key: str) -> list[dict]:
        return self._fetch("price_agg",
                           "SELECT month, layout, avg_price, deals, is_simulated"
                           " FROM price_agg WHERE community=? ORDER BY month, layout",
                           (community_key,))

    def peer_median_price(self) -> float:
        """同片区（全包）先验价中位数——R-MKT-04 性价比的分母基准。

        实例级缓存（包内常量；DAL 生命周期 = 单请求，数据不会中途变。
        寻房批量评分每盘都要它，缓存后不再重复查询——护栏的循环检测也就不会误伤）。"""
        if self._median is None:
            bases = sorted(r["base_price"] for r in
                           self._fetch("communities", "SELECT base_price FROM communities"))
            n = len(bases)
            self._median = (bases[n // 2 - 1] + bases[n // 2]) / 2 if n % 2 == 0 else bases[n // 2]
        return self._median

    def list_communities(self) -> list[dict]:
        """锚小区清单（CLI --list / 寻房候选池），带消歧同款 addr_path/built_span。"""
        rows = self._fetch("communities",
                           "SELECT key, name, street, district, built_from, built_to,"
                           " buildings, base_price, real_entity, pending_calibration"
                           " FROM communities ORDER BY key")
        for c in rows:
            c["addr_path"] = f"{c['district']}{c['street']}"
            c["built_span"] = f"{c['built_from']}–{c['built_to']}"
        return rows

    # ---- 租赁取数（T-R1，租房工单组）----

    def get_rent_band(self, community_key: str, layout: str) -> dict | None:
        """小区×户型 月租带（中位/P25/P75 + 样本套数）——租金性价比的分母基准。"""
        return self._fetch1("rent_agg",
                            "SELECT community, layout, median_rent, p25, p75, listings, is_simulated"
                            " FROM rent_agg WHERE community=? AND layout=?",
                            (community_key, layout))

    def get_rent_listings(self, community_key: str, layout: str | None = None) -> list[dict]:
        """小区在租挂牌（可选户型过滤），风险剧本行置尾（正常盘优先展示）。"""
        sql = ("SELECT id, community, layout, area, reno, floor_desc, rent_offer, deposit,"
               " term_months, appliances, renter_type, agency_name, risk_flag, is_simulated"
               " FROM rent_listings WHERE community=?")
        params: tuple = (community_key,)
        if layout:
            sql += " AND layout=?"
            params += (layout,)
        sql += " ORDER BY CASE WHEN risk_flag IS NULL THEN 0 ELSE 1 END, rent_offer"
        return self._fetch("rent_listings", sql, params)

    def rent_listing_pool(self, layout: str | None = None) -> list[dict]:
        """全包在租挂牌池（T-R5 租房寻房候选源）：联小区名/街道/建成年代，
        按报价升序、风险行置尾——批量评分取前 N 的口径稳定。"""
        sql = ("SELECT l.id, l.community, c.name, c.street, c.district, c.built_from, c.built_to,"
               " l.layout, l.area, l.reno, l.floor_desc, l.rent_offer, l.deposit, l.term_months,"
               " l.appliances, l.renter_type, l.agency_name, l.risk_flag"
               " FROM rent_listings l JOIN communities c ON c.key = l.community")
        params: tuple = ()
        if layout:
            sql += " WHERE l.layout=?"
            params = (layout,)
        sql += " ORDER BY CASE WHEN l.risk_flag IS NULL THEN 0 ELSE 1 END, l.rent_offer, l.id"
        return self._fetch("rent_listings", sql, params)

    def find_agency(self, name: str) -> list[dict]:
        """机构名录核查：精确名 → 前缀/包含名（878 家全量小表，LIKE 足够）。"""
        q = (name or "").strip()
        if not q:
            return []
        exact = self._fetch("rent_agencies",
                            "SELECT agency_id, name, credit_code, reg_year FROM rent_agencies"
                            " WHERE name=? ORDER BY agency_id", (q,))
        like = [] if exact else self._fetch(
            "rent_agencies",
            "SELECT agency_id, name, credit_code, reg_year FROM rent_agencies"
            " WHERE name LIKE ? ORDER BY agency_id LIMIT 10", (f"%{q}%",))
        return exact + like

    def find_pub_rent(self, name: str) -> list[dict]:
        """公租房小区命中（Q7 轻量信息层：命中 → 候选卡标签 + 申请指引）。"""
        q = (name or "").strip()
        if not q:
            return []
        return self._fetch("pub_rent",
                           "SELECT community_code, name, district, area_total, households"
                           " FROM pub_rent WHERE name=? ORDER BY community_code", (q,))
