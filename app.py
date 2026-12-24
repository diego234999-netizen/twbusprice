import streamlit as st
import pandas as pd
from datetime import datetime, time
import bus_api as api

st.set_page_config(page_title="全台客運票價與座位整合查詢系統", layout="wide")

LINKS = {
    "國光": "https://order." + "kingbus.com.tw/",
    "統聯": "https://www." + "ubus.com.tw/",
    "和欣": "https://www." + "ebus.com.tw/",
    "葛瑪蘭": "https://web." + "kamalan.com.tw/",
    "首都": "https://www." + "capital-bus.com.tw/",
    "臺北客運": "https://www." + "tpebus.com.tw/",
    "日統": "https://www." + "solarbus.com.tw/",
    "南投客運": "http://www." + "ntbus.com.tw/",
    "全航客運": "http://www." + "chbus.com.tw/",
    "員林客運": "http://www." + "ylbus.com.tw/",
    "高雄客運": "https://www." + "ksbus.com.tw/",
    "屏東客運": "http://www." + "ptbus.com.tw/",
    "東台灣客運": "https://www." + "ettbus.com.tw/",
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
        btn_label = "前往官網訂票" if r.get("online", True) else "前往官網查詢"
        with st.container(border=True):
            c1, c2, c3, c4, c5 = st.columns([2.4, 1.8, 1.3, 1.3, 1.2])
            c1.markdown(f"#### :orange[{r['co']}]（{r['id']}）" if low else f"#### {r['co']}（{r['id']}）")
            if low:
                c1.markdown(":orange-background[**最低票價**]")
            c1.caption(r["note"])
            c2.markdown(f"#### {r['dep']} - {r['arr']}")
            c2.caption(f"{r['o']} 至 {r['d']}")
            c3.markdown(f"#### :orange[NT$ {r['price']}]" if low else f"#### NT$ {r['price']}")
            c3.caption(ptype.split("（")[0])
            c4.markdown("#### :gray[餘票 0 張]" if r["seats"] == 0 else (f"#### :red[餘票 {r['seats']} 張]" if r["seats"] <= 5 else f"#### :green[餘票 {r['seats']} 張]"))
            c4.caption("已售罄" if r["seats"] == 0 else ("即將售罄" if r["seats"] <= 5 else "餘票充足"))
            c5.write("")
            c5.link_button(btn_label, url, use_container_width=True)

st.title("全台客運票價與座位整合查詢系統")
if "TDX_CLIENT_ID" not in st.secrets:
    st.warning("系統尚未設定 TDX API 金鑰，請至後台 Settings 的 Secrets 完成配置。")
    st.stop()

try:
    tok = api.get_token(st.secrets["TDX_CLIENT_ID"], st.secrets["TDX_CLIENT_SECRET"])
    db = api.build_fast_db(tok)
except Exception as e:
    st.error(f"TDX 資料連線異常，請於一分鐘後重新整理頁面：{e}")
    st.stop()

city_stations = db["city_stations"]
od_routes = db["od_routes"]

with st.container(border=True):
    st.subheader("查詢條件")
    c1, c2, c3, c4 = st.columns(4)
    ocs = api.sort_cities(list(city_stations.keys()))
    oc = c1.selectbox("出發縣市", ocs, index=ocs.index("臺北市") if "臺北市" in ocs else 0)
    oss = city_stations.get(oc, [])
    os_val = c2.selectbox("出發站點", oss, index=next((i for i, s in enumerate(oss) if "轉運站" in s or "朝馬" in s), 0))

    valid_dcs = api.sort_cities(list({k[1] for k in od_routes.keys() if k[0] == os_val}))
    dc = c3.selectbox("目的縣市", valid_dcs, index=valid_dcs.index("臺中市") if "臺中市" in valid_dcs else 0)
    dss = sorted(list({k[2] for k in od_routes.keys() if k[0] == os_val and k[1] == dc}))
    ds_val = c4.selectbox("目的站點", dss, index=next((i for i, s in enumerate(dss) if "朝馬" in s or "轉運站" in s), 0))

    d1, d2, d3, d4, d5 = st.columns([1.2, 1.5, 1.1, 1, 1])
    t_date = d1.date_input("搭乘日期", datetime.today())
    p_type = d2.selectbox("票種身分", ["全票", "學生票（依平假日費率計算）", "敬老票（65歲以上半價）", "愛心票（身心障礙半價）"])
    t_mode = d3.selectbox("時間篩選基準", ["依出發時間", "依抵達時間"])
    s_time = d4.time_input("最早時間", time(0, 0))
    e_time = d5.time_input("最晚時間", time(23, 59))

    b1, _, b2 = st.columns([1.5, 2.5, 1.5])
    sort_by = b1.selectbox("排序依據", ["票價由低至高", "出發時間由早至晚", "剩餘座位由多至少"])
    b2.write("")
    if b2.button("查詢班次", type="primary", use_container_width=True):
        st.session_state["q"] = {"oc": oc, "os": os_val, "dc": dc, "ds": ds_val, "d": t_date, "p": p_type, "m": t_mode, "t1": s_time, "t2": e_time, "s": sort_by}

if "q" in st.session_state:
    q = st.session_state["q"]
    st.divider()
    st.subheader(f"查詢結果｜{q['oc']}（{q['os']}）至 {q['dc']}（{q['ds']}）")
    try:
        trips = api.query_trips(tok, db, q["os"], q["dc"], q["ds"], q["d"].weekday(), str(q["d"]))
    except RuntimeError:
        st.warning("查詢頻率已達 TDX 每分鐘上限，請稍候一分鐘後再點擊「查詢班次」。")
        st.stop()

    if not trips:
        st.info("查無此起訖站之電子時刻表班次，建議改選該縣市主要轉運站重新查詢。")
    else:
        df = pd.DataFrame(trips).drop_duplicates(subset=["co", "id", "dep"])
        col = "dep" if q["m"] == "依出發時間" else "arr"
        df["tobj"] = pd.to_datetime(df[col], format="%H:%M", errors="coerce").dt.time
        df = df.dropna(subset=["tobj"])
        df = df[(df["tobj"] >= q["t1"]) & (df["tobj"] <= q["t2"])]
        if df.empty:
            st.info("指定時段內無符合條件之班次，請放寬時間區間後重新查詢。")
        else:
            is_wk = q["d"].weekday() >= 5
            df["price"] = df.apply(lambda r: r["hp"] if ("敬老" in q["p"] or "愛心" in q["p"]) else (int(round(r["bp"] * (0.9 if is_wk else 0.85))) if "學生" in q["p"] else r["bp"]), axis=1)
            df = df.sort_values(by=["price", "dep"] if q["s"] == "票價由低至高" else (["seats", "price"] if q["s"] == "剩餘座位由多至少" else ["dep"]), ascending=[False, True] if q["s"] == "剩餘座位由多至少" else True)
            show_cards(df, q["p"], is_wk)
else:
    st.divider()
    st.subheader("即時班次與餘票概況")
    today, now_str, feat = datetime.today(), datetime.now().strftime("%H:%M"), []
    for o_nm, d_ct, d_nm in [("臺北轉運站", "臺中市", "朝馬"), ("市府轉運站", "宜蘭縣", "羅東轉運站"), ("朝馬", "臺南市", "臺南轉運站")]:
        try:
            tl = api.query_trips(tok, db, o_nm, d_ct, d_nm, today.weekday(), str(today.date()))
            up = [t for t in tl if t["seats"] > 0 and t["dep"] >= now_str] or [t for t in tl if t["seats"] > 0]
            feat.extend(up[:2])
            if len(feat) >= 4: break
        except Exception:
            break
    if feat:
        show_cards(pd.DataFrame(feat).drop_duplicates(subset=["co", "id", "dep"]).head(6), "全票", today.weekday() >= 5)
    else:
        st.info("請於上方設定起訖站點與搭乘條件後，點擊「查詢班次」檢視比價結果。")
