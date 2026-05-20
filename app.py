"""金型資産管理システム — 商社向けモックアップ"""
import streamlit as st
import sqlite3
import pandas as pd
import json
from datetime import datetime, date
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "mold.db")
TODAY = datetime.now().date()
MOLD_TYPES = ["射出成形", "プレス", "ダイカスト", "ゴム成形"]
STATUSES = ["稼働中", "休止中", "廃棄予定", "廃棄済"]
OWNERSHIP_TYPES = ["自社所有", "協力会社所有", "顧客所有", "その他"]

st.set_page_config(page_title="金型資産管理", layout="wide", page_icon="⚙")

st.markdown("""<style>
div[data-testid="stMetric"] {
    background: #f8f9fa; border-radius: 8px; padding: 12px 16px;
    border: 1px solid #e9ecef;
}
.block-container { padding-top: 2.5rem; }
thead tr th { background: #2c3e50 !important; color: white !important; }
</style>""", unsafe_allow_html=True)

st.markdown("## ⚙ 金型資産管理システム")

# ─── Ensure tables (migration-safe) ──────────────────────────
def _ensure_tables():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS mold_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        mold_id INTEGER NOT NULL, action TEXT NOT NULL,
        snapshot TEXT NOT NULL,
        changed_at TEXT DEFAULT (datetime('now','localtime')),
        changed_by TEXT DEFAULT 'user')""")
    for col in ("department_name TEXT", "department_code TEXT", "ownership_type TEXT DEFAULT '自社所有'"):
        try:
            conn.execute(f"ALTER TABLE molds ADD COLUMN {col}")
        except Exception:
            pass
    conn.commit()
    conn.close()

_ensure_tables()

# ─── DB helpers ───────────────────────────────────────────────
@st.cache_data(ttl=30)
def load_molds():
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql("""
        SELECT m.*, p.name AS partner_name, p.address AS partner_address
        FROM molds m LEFT JOIN partners p ON m.partner_id = p.id
    """, conn)
    conn.close()
    return df

@st.cache_data(ttl=30)
def load_partners():
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql("SELECT * FROM partners", conn)
    conn.close()
    return df

@st.cache_data(ttl=30)
def load_inspections():
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql("""
        SELECT i.*, m.mold_code, m.mold_name
        FROM inspections i JOIN molds m ON i.mold_id = m.id
        ORDER BY i.inspection_date DESC
    """, conn)
    conn.close()
    return df

@st.cache_data(ttl=10)
def load_history():
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql("""
        SELECT h.*, m.mold_code FROM mold_history h
        LEFT JOIN molds m ON h.mold_id = m.id
        ORDER BY h.changed_at DESC
    """, conn)
    conn.close()
    return df

# ─── CRUD helpers ─────────────────────────────────────────────
def _save_snapshot(conn, mold_id, action):
    cur = conn.execute("SELECT * FROM molds WHERE id = ?", (mold_id,))
    cols = [d[0] for d in cur.description]
    row = cur.fetchone()
    if row:
        snap = json.dumps(dict(zip(cols, row)), ensure_ascii=False, default=str)
        conn.execute("INSERT INTO mold_history (mold_id,action,snapshot) VALUES (?,?,?)",
                     (mold_id, action, snap))

def save_mold(data, mold_id=None):
    conn = sqlite3.connect(DB_PATH)
    fields = [k for k in data if k not in ("id", "created_at", "updated_at")]
    if mold_id:
        _save_snapshot(conn, mold_id, "UPDATE")
        conn.execute(
            f"UPDATE molds SET {','.join(f'{k}=?' for k in fields)}, updated_at=datetime('now','localtime') WHERE id=?",
            [data[k] for k in fields] + [mold_id])
    else:
        conn.execute(
            f"INSERT INTO molds ({','.join(fields)}) VALUES ({','.join('?' * len(fields))})",
            [data[k] for k in fields])
        mold_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        _save_snapshot(conn, mold_id, "CREATE")
    conn.commit()
    conn.close()
    load_molds.clear()

def restore_mold(history_id):
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute("SELECT mold_id, snapshot FROM mold_history WHERE id=?", (history_id,)).fetchone()
    if row:
        mold_id, snap = row
        _save_snapshot(conn, mold_id, "RESTORE")
        d = json.loads(snap)
        fields = [k for k in d if k not in ("id", "created_at")]
        conn.execute(
            f"UPDATE molds SET {','.join(f'{k}=?' for k in fields)} WHERE id=?",
            [d[k] for k in fields] + [mold_id])
        conn.commit()
    conn.close()
    load_molds.clear()
    load_history.clear()

# ─── Data preprocessing ──────────────────────────────────────
df = load_molds()
df["deadline_dt"] = pd.to_datetime(df["storage_deadline"])
df["days_to_deadline"] = (df["deadline_dt"] - pd.Timestamp(TODAY)).dt.days
df["deadline_status"] = df["days_to_deadline"].apply(
    lambda d: "期限切れ" if d < 0 else ("3ヶ月以内" if d <= 90 else "余裕あり")
)
df["insp_dt"] = pd.to_datetime(df["last_inspection"])
df["days_since_insp"] = (pd.Timestamp(TODAY) - df["insp_dt"]).dt.days
df["insp_alert"] = df["days_since_insp"].apply(
    lambda d: "未実施" if pd.isna(d) else ("6ヶ月超" if d > 180 else "OK")
)
df["shot_pct"] = (df["last_shot_count"] / df["max_shot_count"] * 100).round(1)
df["dept_label"] = df.apply(lambda r: f"[{r['department_code']}] {r['department_name']}"
                            if pd.notna(r.get("department_code")) else "—", axis=1)

# ─── Sidebar ──────────────────────────────────────────────────
with st.sidebar:
    st.title("⚙ 金型資産管理")
    st.caption("商社向け 預け金型台帳システム")
    st.divider()
    f_dept = st.multiselect("部門", sorted(df["dept_label"].unique().tolist()), default=sorted(df["dept_label"].unique().tolist()))
    f_ownership = st.multiselect("所有形態", df["ownership_type"].dropna().unique().tolist(), default=df["ownership_type"].dropna().unique().tolist())
    f_status = st.multiselect("ステータス", df["status"].unique().tolist(), default=df["status"].unique().tolist())
    f_type = st.multiselect("金型種類", df["mold_type"].unique().tolist(), default=df["mold_type"].unique().tolist())
    f_partner = st.multiselect("預け先", df["partner_name"].dropna().unique().tolist(), default=df["partner_name"].dropna().unique().tolist())
    st.divider()
    st.caption(f"最終更新: {TODAY.strftime('%Y-%m-%d')}")
    st.caption(f"金型総数: {len(df)}件")

# Apply filters
mask = (df["status"].isin(f_status) & df["mold_type"].isin(f_type)
        & df["partner_name"].isin(f_partner) & df["dept_label"].isin(f_dept)
        & df["ownership_type"].isin(f_ownership))
dff = df[mask].copy()

# ─── Tabs ─────────────────────────────────────────────────────
tab_dash, tab_list, tab_partner, tab_inspect, tab_edit, tab_calc = st.tabs([
    "📊 ダッシュボード", "📋 金型台帳", "🏭 預け先管理", "🔍 棚卸管理", "📝 登録・編集", "🧮 投資計算機（おまけ）"
])

# ━━━ TAB 1: ダッシュボード ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
with tab_dash:
    n_active = len(dff[dff["status"] == "稼働中"])
    total_book = dff["book_value"].sum()
    n_expired = len(dff[dff["deadline_status"] == "期限切れ"])
    n_soon = len(dff[dff["deadline_status"] == "3ヶ月以内"])
    n_no_insp = len(dff[dff["insp_alert"].isin(["未実施", "6ヶ月超"])])

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("金型総数", f"{len(dff)}件")
    c2.metric("稼働中", f"{n_active}件")
    c3.metric("簿価合計", f"¥{total_book:,.0f}")
    c4.metric("保管期限切れ", f"{n_expired}件", delta=f"期限超過" if n_expired else None, delta_color="inverse")
    c5.metric("期限3ヶ月以内", f"{n_soon}件", delta=f"期限間近" if n_soon else None, delta_color="inverse")
    c6.metric("棚卸6ヶ月超/未実施", f"{n_no_insp}件", delta="現物確認要" if n_no_insp else None, delta_color="inverse")

    # ── アラート一覧（コンパクト表） ──
    st.divider()
    alert_rows = []
    for _, r in dff[dff["deadline_status"].isin(["期限切れ", "3ヶ月以内"])].sort_values("days_to_deadline").iterrows():
        d = int(r["days_to_deadline"])
        alert_rows.append({
            "種別": "🔴 期限切れ" if d < 0 else "🟡 期限間近",
            "型番": r["mold_code"], "金型名": r["mold_name"], "部門": r["dept_label"],
            "預け先": r["partner_name"], "詳細": f'{abs(d)}日超過' if d < 0 else f'残{d}日',
        })
    for _, r in dff[dff["insp_alert"].isin(["未実施", "6ヶ月超"])].sort_values("days_since_insp", ascending=False, na_position="first").iterrows():
        d = r["days_since_insp"]
        alert_rows.append({
            "種別": "🟠 棚卸未実施" if r["insp_alert"] == "未実施" else "🟠 棚卸6ヶ月超",
            "型番": r["mold_code"], "金型名": r["mold_name"], "部門": r["dept_label"],
            "預け先": r["partner_name"], "詳細": "未実施" if pd.isna(d) else f'{int(d)}日経過',
        })
    if alert_rows:
        st.subheader(f"要対応一覧（{len(alert_rows)}件）")
        st.dataframe(pd.DataFrame(alert_rows), use_container_width=True, hide_index=True,
                     height=min(len(alert_rows) * 38 + 40, 400))
    else:
        st.success("要対応の金型はありません")

    # ── チャート ──
    st.divider()
    ch1, ch2 = st.columns(2)
    with ch1:
        st.subheader("協力会社別 資産額（簿価）")
        st.bar_chart(dff.groupby("partner_name")["book_value"].sum().sort_values(ascending=True), horizontal=True)
    with ch2:
        st.subheader("金型種類 内訳")
        st.bar_chart(dff["mold_type"].value_counts())


# ━━━ TAB 2: 金型台帳 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
with tab_list:
    q = st.text_input("🔎 型番・製品名・納入先・部門で検索", placeholder="例: KG-2024, グリル, トヨタ, A0100")
    view = dff.copy()
    if q:
        ql = q.lower()
        view = view[
            view["mold_code"].str.lower().str.contains(ql, na=False)
            | view["mold_name"].str.lower().str.contains(ql, na=False)
            | view["product_name"].str.lower().str.contains(ql, na=False)
            | view["customer"].str.lower().str.contains(ql, na=False)
            | view["department_code"].str.lower().str.contains(ql, na=False)
            | view["department_name"].str.lower().str.contains(ql, na=False)
        ]

    st.caption(f"{len(view)}件表示")

    display_cols = [
        "dept_label", "ownership_type", "mold_code", "mold_name", "mold_type", "product_name", "customer",
        "partner_name", "status", "storage_deadline", "deadline_status",
        "acquisition_cost", "book_value", "shot_pct", "last_inspection", "insp_alert"
    ]
    disp = view[display_cols].copy()
    disp.columns = [
        "部門", "所有形態", "型番", "金型名", "種類", "製品名", "納入先",
        "預け先", "ステータス", "保管期限", "期限状況",
        "取得価額", "簿価", "ショット消化率%", "最終棚卸", "棚卸状況"
    ]

    def color_deadline(val):
        if val == "期限切れ":
            return "background-color: #ffcccc; color: #c0392b; font-weight: bold"
        elif val == "3ヶ月以内":
            return "background-color: #fff3cd; color: #856404; font-weight: bold"
        return ""

    def color_insp(val):
        if val in ("未実施", "6ヶ月超"):
            return "background-color: #ffe0cc; color: #d35400; font-weight: bold"
        return ""

    styled = disp.style.applymap(color_deadline, subset=["期限状況"]).applymap(
        color_insp, subset=["棚卸状況"]
    ).format({"取得価額": "¥{:,.0f}", "簿価": "¥{:,.0f}", "ショット消化率%": "{:.1f}%"})

    st.dataframe(styled, use_container_width=True, hide_index=True,
                 height=min(len(disp) * 38 + 40, 700))

    # Detail
    st.divider()
    st.subheader("金型詳細")
    codes = view["mold_code"].tolist()
    if codes:
        sel_code = st.selectbox("型番を選択", codes, index=0)
        row = view[view["mold_code"] == sel_code].iloc[0]

        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown("**基本情報**")
            st.text(f"部門:       {row['dept_label']}")
            st.text(f"型番:       {row['mold_code']}")
            st.text(f"金型名:     {row['mold_name']}")
            st.text(f"種類:       {row['mold_type']}")
            st.text(f"製品:       {row['product_name']}")
            st.text(f"納入先:     {row['customer']}")
            st.text(f"ステータス: {row['status']}")
            st.text(f"所有形態:   {row['ownership_type'] or '—'}")
        with c2:
            st.markdown("**資産情報**")
            st.text(f"取得日:   {row['acquisition_date']}")
            st.text(f"取得価額: ¥{row['acquisition_cost']:,.0f}")
            st.text(f"簿価:     ¥{row['book_value']:,.0f}")
            st.text(f"耐用年数: {row['useful_life']}年")
            pct = row["shot_pct"] if pd.notna(row["shot_pct"]) else 0
            st.text(f"ショット: {row['last_shot_count']:,} / {row['max_shot_count']:,} ({pct:.1f}%)")
            st.progress(min(pct / 100, 1.0))
        with c3:
            st.markdown("**預け先・保管**")
            st.text(f"預け先:   {row['partner_name']}")
            st.text(f"所在地:   {row['partner_address']}")
            st.text(f"保管期限: {row['storage_deadline']}")
            d = row["days_to_deadline"]
            if d < 0:
                st.error(f"期限切れ（{abs(int(d))}日超過）")
            elif d <= 90:
                st.warning(f"期限まで残り{int(d)}日")
            else:
                st.success(f"期限まで{int(d)}日")
            st.text(f"最終棚卸: {row['last_inspection'] or '未実施'}")
            if row["notes"]:
                st.info(f"備考: {row['notes']}")

        df_insp = load_inspections()
        hist = df_insp[df_insp["mold_code"] == sel_code]
        if not hist.empty:
            st.markdown("**棚卸履歴**")
            st.dataframe(
                hist[["inspection_date", "inspector", "condition", "shot_count", "notes"]].rename(columns={
                    "inspection_date": "確認日", "inspector": "担当者",
                    "condition": "状態", "shot_count": "ショット数", "notes": "備考"
                }), use_container_width=True, hide_index=True)


# ━━━ TAB 3: 預け先管理 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
with tab_partner:
    partners = load_partners()
    for _, p in partners.iterrows():
        pm = dff[dff["partner_id"] == p["id"]]
        if pm.empty:
            continue
        n_exp = len(pm[pm["deadline_status"] == "期限切れ"])

        with st.expander(
            f"🏭 {p['name']}　｜　{p['address']}　｜　金型 {len(pm)}件　｜　簿価合計 ¥{pm['book_value'].sum():,.0f}"
            + (f"　｜　⚠ 期限切れ {n_exp}件" if n_exp else ""),
            expanded=n_exp > 0,
        ):
            mc1, mc2, mc3, mc4 = st.columns(4)
            mc1.metric("保有金型数", f"{len(pm)}件")
            mc2.metric("簿価合計", f"¥{pm['book_value'].sum():,.0f}")
            mc3.metric("期限切れ", f"{n_exp}件")
            mc4.metric("担当者", p["contact"])

            disp_p = pm[["dept_label", "mold_code", "mold_name", "mold_type", "product_name", "customer",
                         "status", "storage_deadline", "deadline_status", "book_value", "last_inspection"]].copy()
            disp_p.columns = ["部門", "型番", "金型名", "種類", "製品名", "納入先",
                              "ステータス", "保管期限", "期限状況", "簿価", "最終棚卸"]
            st.dataframe(
                disp_p.style.applymap(color_deadline, subset=["期限状況"]).format({"簿価": "¥{:,.0f}"}),
                use_container_width=True, hide_index=True)


# ━━━ TAB 4: 棚卸管理 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
with tab_inspect:
    st.subheader("棚卸優先度リスト")
    st.caption("最終確認からの経過日数が大きい順。180日超は要対応。")

    insp_view = dff[["mold_code", "mold_name", "partner_name", "status",
                      "last_inspection", "days_since_insp", "insp_alert"]].copy()
    insp_view = insp_view.sort_values("days_since_insp", ascending=False, na_position="first")
    insp_view.columns = ["型番", "金型名", "預け先", "ステータス", "最終棚卸", "経過日数", "判定"]

    def color_insp_row(row):
        if row["判定"] == "未実施":
            return ["background-color: #ffcccc"] * len(row)
        elif row["判定"] == "6ヶ月超":
            return ["background-color: #ffe0cc"] * len(row)
        return [""] * len(row)

    st.dataframe(
        insp_view.style.apply(color_insp_row, axis=1).format({"経過日数": "{:.0f}日"}, na_rep="—"),
        use_container_width=True, hide_index=True,
        height=min(len(insp_view) * 38 + 40, 600))

    st.divider()
    st.subheader("直近の棚卸履歴")
    df_insp_all = load_inspections()
    disp_insp = df_insp_all[["inspection_date", "mold_code", "mold_name", "inspector", "condition", "shot_count", "notes"]].head(20)
    disp_insp.columns = ["確認日", "型番", "金型名", "担当者", "状態", "ショット数", "備考"]

    def color_condition(val):
        if val == "損傷あり":
            return "background-color: #ffcccc; font-weight: bold"
        elif val == "要メンテナンス":
            return "background-color: #fff3cd; font-weight: bold"
        return ""

    st.dataframe(
        disp_insp.style.applymap(color_condition, subset=["状態"]).format({"ショット数": "{:,.0f}"}, na_rep="—"),
        use_container_width=True, hide_index=True)


# ━━━ TAB 5: 登録・編集 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
with tab_edit:
    mode = st.radio("操作", ["新規登録", "既存編集"], horizontal=True)

    row_data = None
    if mode == "既存編集":
        all_codes = df["mold_code"].tolist()
        sel = st.selectbox("編集する金型", all_codes, key="edit_sel")
        row_data = df[df["mold_code"] == sel].iloc[0]

    def _v(key, default=""):
        if row_data is None:
            return default
        v = row_data[key]
        return default if pd.isna(v) else v

    def _date_v(key, default_str="2026-01-01"):
        s = _v(key, "")
        if not s:
            return datetime.strptime(default_str, "%Y-%m-%d").date()
        return datetime.strptime(str(s), "%Y-%m-%d").date()

    partners_df = load_partners()
    p_names = partners_df["name"].tolist()
    p_id_map = dict(zip(partners_df["name"], partners_df["id"]))
    p_name_map = dict(zip(partners_df["id"], partners_df["name"]))

    with st.form("mold_form"):
        fc1, fc2, fc3 = st.columns(3)
        with fc1:
            st.markdown("**基本情報**")
            f_code = st.text_input("型番 *", value=_v("mold_code", "KG-2026-"))
            f_name = st.text_input("金型名 *", value=_v("mold_name"))
            f_type = st.selectbox("種類", MOLD_TYPES,
                                  index=MOLD_TYPES.index(_v("mold_type", MOLD_TYPES[0])) if _v("mold_type") in MOLD_TYPES else 0)
            f_ownership = st.selectbox("所有形態", OWNERSHIP_TYPES,
                                      index=OWNERSHIP_TYPES.index(_v("ownership_type", OWNERSHIP_TYPES[0])) if _v("ownership_type") in OWNERSHIP_TYPES else 0)
            f_product = st.text_input("製品名", value=_v("product_name"))
            f_customer = st.text_input("納入先", value=_v("customer"))
        with fc2:
            st.markdown("**部門・預け先**")
            f_dept_name = st.text_input("部門名", value=_v("department_name"), placeholder="例: 自動車部品部")
            f_dept_code = st.text_input("部門コード（英字+数字4桁）", value=_v("department_code"), placeholder="例: A0100")
            cur_p = p_name_map.get(_v("partner_id", 0), p_names[0])
            f_partner = st.selectbox("預け先", p_names, index=p_names.index(cur_p) if cur_p in p_names else 0)
            f_deadline = st.date_input("保管期限", value=_date_v("storage_deadline", "2034-03-31"))
            f_status = st.selectbox("ステータス", STATUSES,
                                    index=STATUSES.index(_v("status", STATUSES[0])) if _v("status") in STATUSES else 0)
        with fc3:
            st.markdown("**資産・ショット**")
            f_acq_date = st.date_input("取得日", value=_date_v("acquisition_date"))
            f_acq_cost = st.number_input("取得価額（円）", min_value=0, value=int(_v("acquisition_cost", 0)), step=100000)
            f_book = st.number_input("簿価（円）", min_value=0, value=int(_v("book_value", 0)), step=100000)
            f_life = st.number_input("耐用年数", min_value=1, max_value=30, value=int(_v("useful_life", 8)))
            f_max_shot = st.number_input("寿命ショット数", min_value=0, value=int(_v("max_shot_count", 100000)), step=10000)
            f_cur_shot = st.number_input("現在ショット数", min_value=0, value=int(_v("last_shot_count", 0)), step=1000)

        f_notes = st.text_area("備考", value=_v("notes", ""))
        submitted = st.form_submit_button("💾 保存", use_container_width=True, type="primary")

        if submitted:
            if not f_code.strip() or not f_name.strip():
                st.error("型番と金型名は必須です")
            else:
                mold_data = dict(
                    mold_code=f_code.strip(), mold_name=f_name.strip(), mold_type=f_type,
                    ownership_type=f_ownership,
                    product_name=f_product.strip(), customer=f_customer.strip(),
                    department_name=f_dept_name.strip() or None,
                    department_code=f_dept_code.strip() or None,
                    partner_id=p_id_map[f_partner],
                    acquisition_date=f_acq_date.isoformat(), acquisition_cost=f_acq_cost,
                    book_value=f_book, useful_life=f_life,
                    storage_deadline=f_deadline.isoformat(), status=f_status,
                    max_shot_count=f_max_shot, last_shot_count=f_cur_shot,
                    notes=f_notes.strip() or None,
                )
                try:
                    if mode == "新規登録":
                        save_mold(mold_data)
                        st.success(f"{f_code} を登録しました")
                    else:
                        save_mold(mold_data, mold_id=int(row_data["id"]))
                        st.success(f"{f_code} を更新しました")
                    st.rerun()
                except Exception as e:
                    st.error(f"保存エラー: {e}")

    # ── 変更履歴 ──
    st.divider()
    st.subheader("変更履歴")
    df_hist = load_history()
    if df_hist.empty:
        st.info("変更履歴はまだありません（登録・編集すると記録されます）")
    else:
        ACTION_MAP = {"CREATE": "新規登録", "UPDATE": "更新", "RESTORE": "復元"}
        disp_h = df_hist[["changed_at", "mold_code", "action"]].copy()
        disp_h["action"] = disp_h["action"].map(ACTION_MAP).fillna(disp_h["action"])
        disp_h.columns = ["日時", "型番", "操作"]
        st.dataframe(disp_h, use_container_width=True, hide_index=True, height=220)

        st.markdown("**スナップショットから復元**")
        hist_opts = [f"{r['changed_at']}　|　{r['mold_code']}　|　{ACTION_MAP.get(r['action'], r['action'])}"
                     for _, r in df_hist.iterrows()]
        sel_h = st.selectbox("復元するバージョン", hist_opts, key="restore_sel")
        sel_idx = hist_opts.index(sel_h)
        snap = json.loads(df_hist.iloc[sel_idx]["snapshot"])

        with st.expander("スナップショット内容"):
            for k, v in snap.items():
                if k not in ("id", "created_at", "updated_at"):
                    st.text(f"{k}: {v}")

        if st.button("🔄 このバージョンに復元", type="secondary"):
            restore_mold(int(df_hist.iloc[sel_idx]["id"]))
            st.success("復元しました")
            st.rerun()


# ━━━ TAB 6: 投資採算計算 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
with tab_calc:
    st.subheader("金型投資採算性計算機")
    st.caption("投資金額と各年の粗利を入力 → 回収年数・IRR・ROIを即時計算")

    cc1, cc2 = st.columns([1, 2])
    with cc1:
        investment = st.number_input("投資金額（円）", min_value=0, value=10000000, step=1000000, format="%d")
        n_years = st.slider("計算年数", min_value=1, max_value=10, value=5)

    with cc2:
        st.markdown("**各年の粗利（円）**")
        cols = st.columns(min(n_years, 5))
        profits = []
        for i in range(n_years):
            col = cols[i % 5]
            with col:
                v = st.number_input(f"{i+1}年目", min_value=0, value=3000000, step=100000, format="%d", key=f"yr_{i}")
                profits.append(v)

    if investment > 0 and any(p > 0 for p in profits):
        st.divider()

        # 回収年数
        cumulative = 0
        payback = None
        for i, p in enumerate(profits):
            prev = cumulative
            cumulative += p
            if cumulative >= investment and payback is None:
                # 線形補間で端数算出
                remain = investment - prev
                payback = i + (remain / p) if p > 0 else i + 1

        # ROI
        total_profit = sum(profits)
        roi = (total_profit - investment) / investment * 100

        # IRR（Newton-Raphson法）
        cfs = [-investment] + profits

        def npv(r, cfs):
            return sum(cf / (1 + r) ** t for t, cf in enumerate(cfs))

        def npv_deriv(r, cfs):
            return sum(-t * cf / (1 + r) ** (t + 1) for t, cf in enumerate(cfs))

        irr = None
        r = 0.1  # 初期値
        for _ in range(200):
            nv = npv(r, cfs)
            nd = npv_deriv(r, cfs)
            if abs(nd) < 1e-12:
                break
            r_new = r - nv / nd
            if abs(r_new - r) < 1e-9:
                irr = r_new
                break
            r = r_new
        else:
            if abs(npv(r, cfs)) < 1:
                irr = r

        # 結果表示
        rc1, rc2, rc3 = st.columns(3)
        rc1.metric("投資回収年数", f"{payback:.1f}年" if payback else f"{n_years}年超")
        rc2.metric("IRR（内部収益率）", f"{irr*100:.1f}%" if irr is not None else "算出不可")
        rc3.metric("ROI", f"{roi:+.1f}%")

        # キャッシュフロー推移表
        st.markdown("**キャッシュフロー推移**")
        cf_data = []
        cum = -investment
        for i, p in enumerate(profits):
            cum += p
            cf_data.append({"年": f"{i+1}年目", "粗利": p, "累計CF": cum})
        cf_df = pd.DataFrame(cf_data)
        st.dataframe(
            cf_df.style.format({"粗利": "¥{:,.0f}", "累計CF": "¥{:,.0f}"}).applymap(
                lambda v: "color: #c0392b" if isinstance(v, (int, float)) and v < 0 else "",
                subset=["累計CF"]
            ),
            use_container_width=True, hide_index=True,
        )

        # 累計CFチャート
        chart_df = pd.DataFrame({"累計キャッシュフロー": [cf["累計CF"] for cf in cf_data]},
                                index=[cf["年"] for cf in cf_data])
        st.bar_chart(chart_df)

        # CSV出力
        import io
        csv_buf = io.StringIO()
        csv_buf.write(f"金型投資採算性計算\n")
        csv_buf.write(f"投資金額,{investment}\n")
        csv_buf.write(f"回収年数,{f'{payback:.1f}' if payback else f'{n_years}年超'}\n")
        csv_buf.write(f"IRR,{f'{irr*100:.1f}%' if irr is not None else '算出不可'}\n")
        csv_buf.write(f"ROI,{roi:+.1f}%\n\n")
        csv_buf.write("年,粗利,累計CF\n")
        csv_buf.write(f"0(投資),{-investment},{-investment}\n")
        for row in cf_data:
            csv_buf.write(f"{row['年']},{row['粗利']},{row['累計CF']}\n")
        st.download_button("📥 CSV出力", csv_buf.getvalue().encode("utf-8-sig"),
                           file_name="investment_calc.csv", mime="text/csv")
