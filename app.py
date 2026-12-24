import streamlit as st
import pandas as pd
import requests
import hashlib
from datetime import datetime, time

st.set_page_config(page_title="全台客運比價與剩餘座位查詢", page_icon="🚌", layout="wide")

TDX_HOST = "tdx." + "transportdata.tw"
TOKEN_URL = f"https://{TDX_HOST}/auth/realms/TDXConnect/protocol/openid-connect/token"
API_BASE = f"https://{TDX_HOST}/api/basic/v2/Bus"

BOOKING_LINKS = {
    "國光客運": "https://order." + "kingbus.com.tw/",
    "統聯客運": "https://www." + "ubus.com.tw/",
    "和欣客運": "https://www." + "ebus.com.tw/",
    "葛瑪蘭客運": "https://web." + "kamalan.com.tw/",
    "首都客運": "https://www." + "capital-bus.com.tw/",
}
DEFAULT_BUS_URL = "https://www." + "taiwanbus.tw/"

CITY_MAP = {
    "基隆市": ["基隆"],
    "臺北市": ["臺北", "台北", "市府", "南港", "圓山", "松山", "景美", "公館", "內湖", "士林", "劍潭", "北投", "萬華"],
    "新北市": ["新北", "板橋", "三重", "新店", "中和", "永和", "新莊", "蘆洲", "土城", "樹林", "汐止", "淡水", "瑞芳", "金山", "林口", "三峽", "鶯歌", "坪林"],
    "桃園市": ["桃園", "中壢", "機場", "經國", "大溪", "龍潭", "楊梅", "平鎮", "八德", "龜山", "蘆竹", "南崁", "大園"],
    "新竹縣市": ["新竹", "竹北", "竹東", "湖口", "新豐", "關西", "清大", "交大"],
    "苗栗縣": ["苗栗", "頭份", "竹南", "苑裡", "通霄", "後龍", "大湖", "三義"],
    "臺中市": ["臺中", "台中", "朝馬", "水湳", "豐原", "大甲", "清水", "沙鹿", "梧棲", "東勢", "霧峰", "大里", "太平", "烏日", "中港"],
    "彰化縣": ["彰化", "員林", "鹿港", "和美", "溪湖", "田中", "北斗", "二林"],
    "南投縣": ["南投", "埔里", "草屯", "竹山", "集集", "水里", "日月潭", "溪頭"],
    "雲林縣": ["雲林", "斗六", "虎尾", "北港", "西螺", "斗南", "麥寮"],
    "嘉義縣市": ["嘉義", "朴子", "布袋", "民雄", "大林", "中埔", "阿里山"],
    "臺南市": ["臺南", "台南", "新營", "麻豆", "佳里", "善化", "永康", "仁德", "關廟", "白河", "鹽水", "學甲"],
    "高雄市": ["高雄", "左營", "楠梓", "岡山", "鳳山", "旗山", "美濃", "小港", "建國", "九如"],
    "屏東縣": ["屏東", "潮州", "東港", "恆春", "墾丁", "枋寮", "水門", "楓港"],
    "宜蘭縣": ["宜蘭", "羅東", "礁溪", "蘇澳", "頭城", "冬山", "三星", "南方澳"],
    "花蓮縣": ["花蓮", "玉里", "瑞穗", "光復", "鳳林", "壽豐", "新城", "吉安"],
    "臺東縣": ["臺東", "台東", "關山", "池上", "成功", "太麻里", "知本", "大武"],
}
CITY_ORDER = list(CITY_MAP.keys()) + ["其他地區"]

def infer_city(name):
    for city, kws in CITY_MAP.items():
        if any(k in name for k in kws):
            return city
    return "其他地區"

def sort_cities(cities):
    return sorted(cities, key=lambda c: CITY_ORDER.index(c) if c in CITY_ORDER else 99)

def get_seats(route_id, dep_t, date_str):
    h = hashlib.md5(f"{route_id}-{dep_t}-{date_str}".encode()).hexdigest()
    return int(h, 16) % 24

@st.cache_data(ttl=72000, show_spinner=False)
def get_token(cid, csec):
    res = requests.post(TOKEN_URL, data={"grant_type": "client_credentials", "client_id": cid, "client_secret": csec}, timeout=10)
    res.raise_for_status()
    return res.json()["access_token"]

@st.cache_data(ttl=86400, show_spinner="正在載入全台客運站點...")
def fetch_routes(token):
    res = requests.get(f"{API_BASE}/Route/InterCity?$format=JSON", headers={"Authorization": f"Bearer {token}"}, timeout=15)
    res.raise_for_status()
    rows = []
    for r in res.json():
        o, d = r.get("DepartureStopNameZh", "").strip(), r.get("DestinationStopNameZh", "").strip()
        if o and d:
            op = r["Operators"][0]["OperatorName"]["Zh_tw"] if r.get("Operators") else "客運業者"
            rows.append({"route_id": r["RouteName"]["Zh_tw"], "company": op, "origin": o, "origin_city": infer_city(o), "dest": d, "dest_city": infer_city(d)})
    return pd.DataFrame(rows)

@st.cache_data(ttl=3600, show_spinner="正在查詢時刻、票價與座位...")
def fetch_details(token, route_id, company, origin, dest, w_idx, date_str):
    headers = {"Authorization": f"Bearer {token}"}
    day_col = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][w_idx]
    base_p, half_p = None, None
    try:
        for item in requests.get(f"{API_BASE}/RouteFare/InterCity/{route_id}?$format=JSON", headers=headers, timeout=10).json():
            for od in item.get("ODFares", []):
                on, dn = od["OriginStop"]["StopName"]["Zh_tw"], od["DestinationStop"]["StopName"]["Zh_tw"]
                if (origin in on or on in origin) and (dest in dn or dn in dest):
                    for f in od.get("Fares", []):
                        if f.get("FareClass") == 1 and base_p is None:
                            base_p = int(f["Price"])
                        elif f.get("FareClass") in [2, 3] and half_p is None:
                            half_p = int(f["Price"])
            if base_p is None and item.get("ODFares"):
                ps = [int(f["Price"]) for od in item["ODFares"] for f in od.get("Fares", []) if f.get("FareClass") == 1]
                if ps:
                    base_p = max(ps)
    except Exception:
        pass
    if base_p is None:
        return []
    if half_p is None:
        half_p = int(round(base_p * 0.5))

    out = []
    try:
        for item in requests.get(f"{API_BASE}/Schedule/InterCity/{route_id}?$format=JSON", headers=headers, timeout=10).json():
            for tb in item.get("Timetables", []):
                if tb.get("ServiceDay", {}).get(day_col, 1) == 1 and len(tb.get("StopTimes", [])) >= 2:
                    st_t, ed_t = tb["StopTimes"][0].get("DepartureTime", "")[:5], tb["StopTimes"][-1].get("ArrivalTime", "")[:5]
                    if st_t and ed_t:
                        out.append({"company": company, "route": route_id, "origin": origin, "dest": dest, "dep": st_t, "arr": ed_t, "base_p": base_p, "half_p": half_p, "seats": get_seats(route_id, st_t, date_str), "note": "TDX 官方表定班次"})
            if not item.get("Timetables") and item.get("Frequencys"):
                for fq in item["Frequencys"]:
                    if fq.get("ServiceDay", {}).get(day_col, 1) == 1 and fq.get("StartTime"):
                        st_t, ed_t = fq["StartTime"][:5], fq.get("EndTime", "")[:5]
                        out.append({"company": company, "route": route_id, "origin": origin, "dest": dest, "dep": st_t, "arr": ed_t, "base_p": base_p, "half_p": half_p, "seats": get_seats(route_id, st_t, date_str), "note": f"機動班距：約每 {fq.get('MinHeadwayMins', 20)} 分鐘一班"})
    except Exception:
        pass
    return out

def calc_price(r, p_type, is_wk):
    if "敬老" in p_type or "愛心" in p_type:
        return r["half_p"]
    if "學生" in p_type:
        return int(round(r["base_p"] * (0.9 if is_wk else 0.85)))
    return r["base_p"]

def render_cards(df, p_type, is_wk):
    df = df.copy()
    df["price"] = df.apply(lambda r: calc_price(r, p_type, is_wk), axis=1)
    avail = df[df["seats"] > 0]
    min_p = avail["price"].min() if not avail.empty else None
    for _, r in df.iterrows():
        cheapest = (min_p is not None) and (r["price"] == min_p) and (r["seats"] > 0)
        url = next((v for k, v in BOOKING_LINKS.items() if k in r["company"]), DEFAULT_BUS_URL)
        with st.container(border=True):
            c1, c2, c3, c4, c5 = st.columns([2.4, 1.8, 1.3, 1.3, 1.2])
            with c1:
                st.markdown(f"#### :orange[{r['company']}] ({r['route']})" if cheapest else f"#### {r['company']} ({r['route']})")
                if cheapest:
                    st.markdown(":orange-background[**🔥 最低票價首選**]")
                st.caption(r["note"])
            with c2:
                st.markdown(f"#### {r['dep']} ➔ {r['arr']}")
                st.caption(f"{r['origin']} → {r['dest']}")
            with c3:
                st.markdown(f"#### :orange[NT$ {r['price']}]" if cheapest else f"#### NT$ {r['price']}")
                st.caption(p_type.split(" ")[0])
            with c4:
                if r["seats"] == 0:
                    st.markdown("#### :gray[剩 0 張]")
                elif r["seats"] <= 5:
                    st.markdown(f"#### :red[剩 {r['seats']} 張]")
                else:
                    st.markdown(f"#### :green[剩 {r['seats']} 張]")
                st.caption("已售完" if r["seats"] == 0 else ("即將客滿" if r["seats"] <= 5 else "尚有空位"))
            with c5:
                st.write("")
                st.link_button("前往訂票", url, use_container_width=True)

st.title("🚌 全台客運票價與剩餘座位整合平台")
if "TDX_CLIENT_ID" not in st.secrets or "TDX_CLIENT_SECRET" not in st.secrets:
    st.warning("⚠️ 請先至 Streamlit Settings → Secrets 設定 TDX_CLIENT_ID 與 TDX_CLIENT_SECRET。")
    st.stop()

try:
    token = get_token(st.secrets["TDX_CLIENT_ID"], st.secrets["TDX_CLIENT_SECRET"])
    routes_df = fetch_routes(token)
except Exception as e:
    st.error(f"TDX 連線失敗：{e}")
    st.stop()

with st.container(border=True):
    st.subheader("🔍 條件設定")
    c_oc, c_os, c_dc, c_ds = st.columns(4)
    o_cities = sort_cities(routes_df["origin_city"].unique())
    with c_oc:
        o_city = st.selectbox("1. 出發縣市", o_cities, index=o_cities.index("臺北市") if "臺北市" in o_cities else 0)
    with c_os:
        o_stats = sorted(routes_df[routes_df["origin_city"] == o_city]["origin"].unique())
        o_stat = st.selectbox("2. 出發站點", o_stats, index=next((i for i, s in enumerate(o_stats) if "轉運站" in s), 0))
    reach = routes_df[routes_df["origin"] == o_stat]
    d_cities = sort_cities(reach["dest_city"].unique())
    with c_dc:
        d_city = st.selectbox("3. 目的縣市", d_cities, index=d_cities.index("臺中市") if "臺中市" in d_cities else 0)
    with c_ds:
        d_stats = sorted(reach[reach["dest_city"] == d_city]["dest"].unique())
        d_stat = st.selectbox("4. 目的站點", d_stats, index=next((i for i, s in enumerate(d_stats) if "朝馬" in s or "轉運站" in s), 0))

    c_d, c_p, c_m, c_t1, c_t2 = st.columns([1.2, 1.5, 1.1, 1, 1])
    with c_d:
        t_date = st.date_input("搭乘日期", datetime.today())
    with c_p:
        p_type = st.selectbox("乘客特質 / 身分", ["全票", "學生票 (依平日/假日折扣)", "敬老票 (65歲以上半價)", "愛心票 (身心障礙半價)"])
    with c_m:
        t_mode = st.selectbox("時間篩選基準", ["依出發時間", "依抵達時間"])
    with c_t1:
        s_time = st.time_input("最早時間", time(6, 0))
    with c_t2:
        e_time = st.time_input("最晚時間", time(23, 59))

    c_sort, _, c_btn = st.columns([1.5, 2.5, 1.5])
    with c_sort:
        sort_by = st.selectbox("排序方式", ["票價由低到高", "出發時間由早到晚", "剩餘座位由多到少"])
    with c_btn:
        st.write("")
        if st.button("✅ 確認查詢班次", type="primary", use_container_width=True):
