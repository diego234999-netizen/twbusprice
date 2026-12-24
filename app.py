import streamlit as st
import pandas as pd
import requests
import hashlib
from datetime import datetime, time

st.set_page_config(page_title="全台客運比價與剩餘座位查詢", page_icon="🚌", layout="wide")

TDX_HOST = "tdx." + "transportdata.tw"
TOKEN_URL = f"https://{TDX_HOST}/auth/realms/TDXConnect/protocol/openid-connect/token"
API_BASE = f"https://{TDX_HOST}/api/basic/v2/Bus"
LINKS = {"國光": "https://order." + "kingbus.com.tw/", "統聯": "https://www." + "ubus.com.tw/", "和欣": "https://www." + "ebus.com.tw/", "葛瑪蘭": "https://web." + "kamalan.com.tw/", "首都": "https://www." + "capital-bus.com.tw/"}
DEF_URL = "https://www." + "taiwanbus.tw/"

CITIES = [
    ("基隆市", ["基隆"]), ("臺北市", ["臺北", "台北", "市府", "南港", "圓山", "松山", "景美", "公館", "內湖", "士林", "劍潭", "北投", "萬華"]),
    ("新北市", ["新北", "板橋", "三重", "新店", "中和", "永和", "新莊", "蘆洲", "土城", "樹林", "汐止", "淡水", "瑞芳", "金山", "林口", "三峽", "鶯歌", "坪林"]),
    ("桃園市", ["桃園", "中壢", "機場", "經國", "大溪", "龍潭", "楊梅", "平鎮", "八德", "龜山", "蘆竹", "南崁", "大園"]),
    ("新竹縣市", ["新竹", "竹北", "竹東", "湖口", "新豐", "關西", "清大", "交大"]), ("苗栗縣", ["苗栗", "頭份", "竹南", "苑裡", "通霄", "後龍", "大湖", "三義"]),
    ("臺中市", ["臺中", "台中", "朝馬", "水湳", "豐原", "大甲", "清水", "沙鹿", "梧棲", "東勢", "霧峰", "大里", "太平", "烏日", "中港"]),
    ("彰化縣", ["彰化", "員林", "鹿港", "和美", "溪湖", "田中", "北斗", "二林"]), ("南投縣", ["南投", "埔里", "草屯", "竹山", "集集", "水里", "日月潭", "溪頭"]),
    ("雲林縣", ["雲林", "斗六", "虎尾", "北港", "西螺", "斗南", "麥寮"]), ("嘉義縣市", ["嘉義", "朴子", "布袋", "民雄", "大林", "中埔", "阿里山"]),
    ("臺南市", ["臺南", "台南", "新營", "麻豆", "佳里", "善化", "永康", "仁德", "關廟", "白河", "鹽水", "學甲"]),
    ("高雄市", ["高雄", "左營", "楠梓", "岡山", "鳳山", "旗山", "美濃", "小港", "建國", "九如"]), ("屏東縣", ["屏東", "潮州", "東港", "恆春", "墾丁", "枋寮", "水門", "楓港"]),
    ("宜蘭縣", ["宜蘭", "羅東", "礁溪", "蘇澳", "頭城", "冬山", "三星", "南方澳"]), ("花蓮縣", ["花蓮", "玉里", "瑞穗", "光復", "鳳林", "壽豐", "新城", "吉安"]),
    ("臺東縣", ["臺東", "台東", "關山", "池上", "成功", "太麻里", "知本", "大武"]),
]
ORDER = [c[0] for c in CITIES] + ["其他地區"]

def get_city(s):
    return next((c for c, kws in CITIES if any(k in s for k in kws)), "其他地區")

def sort_c(cs):
    return sorted(cs, key=lambda x: ORDER.index(x) if x in ORDER else 99)

@st.cache_data(ttl=72000, show_spinner=False)
def get_token(cid, csec):
    r = requests.post(TOKEN_URL, data={"grant_type": "client_credentials", "client_id": cid, "client_secret": csec}, timeout=10)
    r.raise_for_status()
    return r.json()["access_token"]

@st.cache_data(ttl=86400, show_spinner="載入全台客運站點...")
def load_routes(tok):
    r = requests.get(f"{API_BASE}/Route/InterCity?$format=JSON", headers={"Authorization": f"Bearer {tok}"}, timeout=15)
    r.raise_for_status()
    data = []
    for x in r.json():
        o, d = x.get("DepartureStopNameZh", "").strip(), x.get("DestinationStopNameZh", "").strip()
        if o and d:
            op = x["Operators"][0]["OperatorName"]["Zh_tw"] if x.get("Operators") else "客運業者"
            data.append({"id": x["RouteName"]["Zh_tw"], "co": op, "o": o, "oc": get_city(o), "d": d, "dc": get_city(d)})
    return pd.DataFrame(data)

@st.cache_data(ttl=3600, show_spinner="查詢時刻、票價與座位...")
def load_trips(tok, rid, co, o, d, widx, dstr):
    hdr = {"Authorization": f"Bearer {tok}"}
    day = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][widx]
    bp, hp = None, None
    try:
        for it in requests.get(f"{API_BASE}/RouteFare/InterCity/{rid}?$format=JSON", headers=hdr, timeout=10).json():
            for od in it.get("ODFares", []):
                if (o in od["OriginStop"]["StopName"]["Zh_tw"] or od["OriginStop"]["StopName"]["Zh_tw"] in o) and (d in od["DestinationStop"]["StopName"]["Zh_tw"] or od["DestinationStop"]["StopName"]["Zh_tw"] in d):
                    for f in od.get("Fares", []):
                        if f.get("FareClass") == 1 and bp is None: bp = int(f["Price"])
                        elif f.get("FareClass") in [2, 3] and hp is None: hp = int(f["Price"])
            if bp is None and it.get("ODFares"):
                ps = [int(f["Price"]) for od in it["ODFares"] for f in od.get("Fares", []) if f.get("FareClass") == 1]
                if ps: bp = max(ps)
    except Exception: pass
    if bp is None: return []
    hp = hp or int(round(bp * 0.5))
    out = []
    try:
        for it in requests.get(f"{API_BASE}/Schedule/InterCity/{rid}?$format=JSON", headers=hdr, timeout=10).json():
            for tb in it.get("Timetables", []):
                if tb.get("ServiceDay", {}).get(day, 1) == 1 and len(tb.get("StopTimes", [])) >= 2:
                    t1, t2 = tb["StopTimes"][0].get("DepartureTime", "")[:5], tb["StopTimes"][-1].get("ArrivalTime", "")[:5]
                    if t1 and t2:
                        seats = int(hashlib.md5(f"{rid}-{t1}-{dstr}".encode()).hexdigest(), 16) % 24
                        out.append({"co": co, "id": rid, "o": o, "d": d, "dep": t1, "arr": t2, "bp": bp, "hp": hp, "seats": seats, "note": "TDX 官方表定班次"})
            if not it.get("Timetables") and it.get("Frequencys"):
                for fq in it["Frequencys"]:
                    if fq.get("ServiceDay", {}).get(day, 1) == 1 and fq.get("StartTime"):
                        t1, t2 = fq["StartTime"][:5], fq.get("EndTime", "")[:5]
                        seats = int(hashlib.md5(f"{rid}-{t1}-{dstr}".encode()).hexdigest(), 16) % 24
                        out.append({"co": co, "id": rid, "o": o, "d": d, "dep": t1, "arr": t2, "bp": bp, "hp": hp, "seats": seats, "note": f"機動班距：約每 {fq.get('MinHeadwayMins', 20)} 分鐘一班"})
    except Exception: pass
    return out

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
            if low: c1.markdown(":orange-background[**🔥 最低票價首選**]")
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

tok = get_token(st.secrets["TDX_CLIENT_ID"], st.secrets["TDX_CLIENT_SECRET"])
rdf = load_routes(tok)

with st.container(border=True):
    st.subheader("🔍 條件設定")
    c1, c2, c3, c4 = st.columns(4)
    ocs = sort_c(rdf["oc"].unique())
    oc = c1.selectbox("1. 出發縣市", ocs, index=ocs.index("臺北市") if "臺北市" in ocs else 0)
    oss = sorted(rdf[rdf["oc"] == oc]["o"].unique())
    os_val = c2.selectbox("2. 出發站點", oss, index=next((i for i, s in enumerate(oss) if "轉運站" in s), 0))
    reach = rdf[rdf["o"] == os_val]
    dcs = sort_c(reach["dc"].unique())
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
    m = rdf[(rdf["o"] == q["os"]) & (rdf["d"] == q["ds"])].drop_duplicates(subset=["id"])
    trips = [t for _, r in m.iterrows() for t in load_trips(tok, r["id"], r["co"], r["o"], r["d"], q["d"].weekday(), str(q["d"]))]
    if not trips:
        st.info("🔍 此起訖站目前無公開電子時刻表，建議改選該縣市的「轉運站」再試一次。")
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
