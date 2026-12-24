import streamlit as st
import pandas as pd
from datetime import datetime, time
import bus_api as api

st.set_page_config(page_title="全台客運比價與剩餘座位查詢", page_icon="🚌", layout="wide")

LINKS = {
    "國光": "https://order." + "kingbus.com.tw/",
    "統聯": "https://www." + "ubus.com.tw/",
    "和欣": "https://www." + "ebus.com.tw/",
    "葛瑪蘭": "https://web." + "kamalan.com.tw/",
    "首都": "https://www." + "capital-bus.com.tw/"
}
DEF_URL = "https://www." + "taiwanbus.tw/"

def show_cards(df, ptype, is_wk):
    df = df.copy()
    df["price"] = df.apply(lambda r: r["hp"] if ("敬老" in ptype or "愛心" in ptype) else (int(round(r["bp"] * (0.9 if is_wk else 0.85))) if "學生" in ptype else r["bp"]), axis=1)
    av = df[df["seats"] > 0]
    min_p = av["price"].min() if not av.empty else None
    for _, r in df.iterrows():
        low = (min_p is not None) and (r["price"] == min_p) and (r["seats"] > 0)
        url = next((v for k, v in LINKS.items() if k in r["co"]), DEF_URL)
        with st.container(border=True):
            c1, c2, c3, c4, c5 = st.columns([2.4, 1.8, 1.3, 1.3, 1.2])
            c1.markdown(f"#### :orange[{r['co']}] ({r['id']})" if low else f"#### {r['co']} ({r['id']})")
            if low:
                c1.markdown(":orange-background[**🔥 最低票價首選**]")
            c1.caption(r["note"])
            c2.markdown(f"#### {r['dep']} ➔ {r['arr']}")
            c2.caption(f"{r['o']} → {r['d']}")
            c3.markdown(f"#### :orange[NT$ {r['price']}]" if low else f"#### NT$ {r['price']}")
            c3.caption(ptype.split(" ")[0])
            c4.markdown("#### :gray[剩 0 張]" if r["seats"] == 0 else (f"#### :red[剩 {r['seats']} 張]" if r["seats"] <= 5 else f"#### :green[剩 {r['seats']} 張]"))
            c4.caption("已售完" if r["seats"] == 0 else ("即將客滿" if r["seats"] <= 5 else "尚有空位"))
            c5.write("")
            c5.link_button("前往訂票", url, use_container_width=True)

st.title("🚌 全台客運票價與剩餘座位整合平台")
if "TDX_CLIENT_ID" not in st.secrets:
    st.warning("⚠️ 請先設定 Streamlit Secrets")
    st.stop()

tok = api.get_token(st.secrets["TDX_CLIENT_ID"], st.secrets["TDX_CLIENT_SECRET"])
routes_list, pairs_df = api.load_network(tok)

with st.container(border=True):
    st.subheader("🔍 條件設定（涵蓋全台 22 縣市總站與中途停靠站）")
    c1, c2, c3, c4 = st.columns(4)
    ocs = api.sort_cities(pairs_df["oc"].unique())
    oc = c1.selectbox("1. 出發縣市", ocs, index=ocs.index("臺北市") if "臺北市" in ocs else 0)
    oss = sorted(pairs_df[pairs_df["oc"] == oc]["o"].unique())
    os_val = c2.selectbox("2. 出發站點", oss, index=next((i for i, s in enumerate(oss) if "轉運站" in s), 0))
    reach = pairs_df[pairs_df["o"] == os_val]
    dcs = api.sort_cities(reach["dc"].unique())
    dc = c3.selectbox("3. 目的縣市", dcs, index=dcs.index("臺中市") if "臺中市" in dcs else 0)
    dss = sorted(reach[reach["dc"] == dc]["d"].unique())
    ds_val = c4.selectbox("4. 目的站點", dss, index=next((i for i, s in enumerate(dss) if "朝馬" in s or "轉運站" in s), 0))

    d1, d2, d3, d4, d5 = st.columns([1.2, 1.5, 1.1, 1, 1])
    t_date = d1.date_input("搭乘日期", datetime.today())
    p_type = d2.selectbox("乘客特質 / 身分", ["全票", "學生票 (依平日/假日折扣)", "敬老票 (65歲以上半價)", "愛心票 (身心障礙半價)"])
    t_mode = d3.selectbox("時間基準", ["依出發時間", "依抵達時間"])
    s_time = d4.time_input("最早時間", time(6, 0))
    e_time = d5.time_input("最晚時間", time(23, 59))

    b1, _, b2 = st.columns([1.5, 2.5, 1.5])
    sort_by = b1.selectbox("排序方式", ["票價由低到高", "出發時間由早到晚", "剩餘座位由多到少"])
    b2.write("")
    if b2.button("✅ 確認查詢班次", type="primary", use_container_width=True):
        st.session_state["q"] = {"oc": oc, "os": os_val, "dc": dc, "ds": ds_val, "d": t_date, "p": p_type, "m": t_mode, "t1": s_time, "t2": e_time, "s": sort_by}

if "q" in st.session_state:
    q = st.session_state["q"]
    st.divider()
    st.subheader(f"📋 查詢結果：{q['oc']}（{q['os']}）➔ {q['dc']}（{q['ds']}）")
    matched = [r for r in routes_list if q["os"] in r["stops"] and q["ds"] in r["stops"] and r["stops"].index(q["os"]) < r["stops"].index(q["ds"])]
    seen = set()
    uniq_m = [r for r in matched if not (r["id"] in seen or seen.add(r["id"]))]
    trips = [t for r in uniq_m[:12] for t in api.load_trips(tok, r["id"], r["co"], q["os"], q["ds"], q["d"].weekday(), str(q["d"]))]
    if not trips:
        st.info("🔍 此起訖站目前無公開電子時刻表，建議改選該縣市主要轉運站再試一次。")
    else:
        df = pd.DataFrame(trips).drop_duplicates(subset=["co", "id", "dep"])
        col = "dep" if q["m"] == "依出發時間" else "arr"
        df["tobj"] = pd.to_datetime(df[col], format="%H:%M", errors="coerce").dt.time
        df = df.dropna(subset=["tobj"])
        df = df[(df["tobj"] >= q["t1"]) & (df["tobj"] <= q["t2"])]
        if df.empty:
            st.info("🔍 該時段內沒有符合條件的班次，請放寬時間範圍後再按「確認查詢」。")
        else:
            is_wk = q["d"].weekday() >= 5
            df["price"] = df.apply(lambda r: r["hp"] if ("敬老" in q["p"] or "愛心" in q["p"]) else (int(round(r["bp"] * (0.9 if is_wk else 0.85))) if "學生" in q["p"] else r["bp"]), axis=1)
            df = df.sort_values(by=["price", "dep"] if q["s"] == "票價由低到高" else (["seats", "price"] if q["s"] == "剩餘座位由多到少" else ["dep"]), ascending=[False, True] if q["s"] == "剩餘座位由多到少" else True)
            show_cards(df, q["p"], is_wk)
else:
    st.divider()
    st.subheader("🔥 即時熱門路線與尚有座位班次一覽")
    st.caption("目前全台熱門轉運站尚有空位的代表班次（上方設定條件並按「確認查詢班次」可看完整比價）：")
    today, now_str = datetime.today(), datetime.now().strftime("%H:%M")
    feat = []
    for ok, dk in [("臺北", "臺中"), ("臺北", "宜蘭"), ("朝馬", "臺南")]:
        sub = [r for r in routes_list if any(ok in s for s in r["stops"]) and any(dk in s for s in r["stops"])][:2]
        for r in sub:
            o_nm, d_nm = next(s for s in r["stops"] if ok in s), next(s for s in r["stops"] if dk in s)
            if r["stops"].index(o_nm) < r["stops"].index(d_nm):
                tl = api.load_trips(tok, r["id"], r["co"], o_nm, d_nm, today.weekday(), str(today.date()))
                up = [t for t in tl if t["seats"] > 0 and t["dep"] >= now_str] or [t for t in tl if t["seats"] > 0]
                feat.extend(up[:2])
    if feat:
        show_cards(pd.DataFrame(feat).drop_duplicates(subset=["co", "id", "dep"]).head(6), "全票", today.weekday() >= 5)
