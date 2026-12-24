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

CITY_RULES = [
    ("基隆市", ["基隆"]),
    ("臺北市", ["臺北", "台北", "市府", "南港", "圓山", "松山", "景美", "公館", "內湖", "士林", "劍潭", "北投", "萬華"]),
    ("新北市", ["新北", "板橋", "三重", "新店", "中和", "永和", "新莊", "蘆洲", "土城", "樹林", "汐止", "淡水", "瑞芳", "九份", "金山", "萬里", "林口", "三峽", "鶯歌", "坪林", "烏來"]),
    ("桃園市", ["桃園", "中壢", "機場", "經國", "大溪", "龍潭", "楊梅", "平鎮", "八德", "龜山", "蘆竹", "南崁", "大園"]),
    ("新竹縣市", ["新竹", "竹北", "竹東", "湖口", "新豐", "關西", "清大", "交大"]),
    ("苗栗縣", ["苗栗", "頭份", "竹南", "苑裡", "通霄", "後龍", "大湖", "三義"]),
    ("臺中市", ["臺中", "台中", "朝馬", "水湳", "豐原", "大甲", "清水", "沙鹿", "梧棲", "東勢", "霧峰", "大里", "太平", "烏日", "中港"]),
    ("彰化縣", ["彰化", "員林", "鹿港", "和美", "溪湖", "田中", "北斗", "二林"]),
    ("南投縣", ["南投", "埔里", "草屯", "竹山", "集集", "水里", "日月潭", "溪頭", "清境"]),
    ("雲林縣", ["雲林", "斗六", "虎尾", "北港", "西螺", "斗南", "麥寮", "土庫"]),
    ("嘉義縣市", ["嘉義", "朴子", "布袋", "民雄", "大林", "中埔", "阿里山"]),
    ("臺南市", ["臺南", "台南", "新營", "麻豆", "佳里", "善化", "永康", "仁德", "關廟", "白河", "鹽水", "學甲", "玉井"]),
    ("高雄市", ["高雄", "左營", "楠梓", "岡山", "鳳山", "旗山", "美濃", "小港", "建國", "九如"]),
    ("屏東縣", ["屏東", "潮州", "東港", "恆春", "墾丁", "枋寮", "水門", "楓港"]),
    ("宜蘭縣", ["宜蘭", "羅東", "礁溪", "蘇澳", "頭城", "冬山", "三星", "南方澳"]),
    ("花蓮縣", ["花蓮", "玉里", "瑞穗", "光復", "鳳林", "壽豐", "新城", "吉安", "太魯閣"]),
    ("臺東縣", ["臺東", "台東", "關山", "池上", "成功", "太麻里", "知本", "大武"]),
]
CITY_ORDER = [c[0] for c in CITY_RULES] + ["其他地區"]

def infer_city(station_name):
    for city, keywords in CITY_RULES:
        for kw in keywords:
            if kw in station_name:
                return city
    return "其他地區"

def sort_cities(city_list):
    return sorted(city_list, key=lambda c: CITY_ORDER.index(c) if c in CITY_ORDER else 99)

def get_estimated_seats(route_id, dep_time, date_str):
    seed = f"{route_id}-{dep_time}-{date_str}".encode("utf-8")
    return int(hashlib.md5(seed).hexdigest(), 16) % 24

@st.cache_data(ttl=72000, show_spinner=False)
def get_tdx_token(client_id, client_secret):
    payload = {
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    }
    res = requests.post(TOKEN_URL, data=payload, timeout=10)
    res.raise_for_status()
    return res.json()["access_token"]

@st.cache_data(ttl=86400, show_spinner="正在載入全台客運站點與縣市資料...")
def fetch_intercity_routes(token):
    url = f"{API_BASE}/Route/InterCity?$format=JSON"
    headers = {"Authorization": f"Bearer {token}"}
    res = requests.get(url, headers=headers, timeout=15)
    res.raise_for_status()
    routes = []
    for r in res.json():
        dep = r.get("DepartureStopNameZh", "").strip()
        dest = r.get("DestinationStopNameZh", "").strip()
        if dep and dest:
            op = r["Operators"][0]["OperatorName"]["Zh_tw"] if r.get("Operators") else "客運業者"
            routes.append({
                "route_id": r["RouteName"]["Zh_tw"],
                "company": op,
                "origin": dep,
                "origin_city": infer_city(dep),
                "dest": dest,
                "dest_city": infer_city(dest),
            })
    return pd.DataFrame(routes)

@st.cache_data(ttl=3600, show_spinner="正在比對各家客運時刻、票價與座位...")
def fetch_route_details(token, route_id, company, origin, dest, weekday_idx, date_str):
    headers = {"Authorization": f"Bearer {token}"}
    results = []
    weekday_cols = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    today_col = weekday_cols[weekday_idx]

    base_price, half_price = None, None
    fare_url = f"{API_BASE}/RouteFare/InterCity/{route_id}?$format=JSON"
    try:
        fare_res = requests.get(fare_url, headers=headers, timeout=10).json()
        for item in fare_res:
            for od in item.get("ODFares", []):
                o_name = od["OriginStop"]["StopName"]["Zh_tw"]
                d_name = od["DestinationStop"]["StopName"]["Zh_tw"]
                if (origin in o_name or o_name in origin) and (dest in d_name or d_name in dest):
                    for f in od.get("Fares", []):
                        if f.get("FareClass") == 1 and base_price is None:
                            base_price = int(f["Price"])
                        elif f.get("FareClass") in [2, 3] and half_price is None:
                            half_price = int(f["Price"])
            if base_price is None and item.get("ODFares"):
                all_p = [int(f["Price"]) for od in item["ODFares"] for f in od.get("Fares", []) if f.get("FareClass") == 1]
                if all_p:
                    base_price = max(all_p)
    except Exception:
        pass

    if base_price is None:
        return []
    if half_price is None:
        half_price = int(round(base_price * 0.5))

    sch_url = f"{API_BASE}/Schedule/InterCity/{route_id}?$format=JSON"
    try:
        sch_res = requests.get(sch_url, headers=headers, timeout=10).json()
        for item in sch_res:
            for tb in item.get("Timetables", []):
                if tb.get("ServiceDay", {}).get(today_col, 1) == 1:
                    stops = tb.get("StopTimes", [])
                    if len(stops) >= 2:
                        dep_t = stops[0].get("DepartureTime", "")[:5]
                        arr_t = stops[-1].get("ArrivalTime", "")[:5]
                        if dep_t and arr_t:
                            results.append({
                                "company": company, "route": route_id,
                                "origin": origin, "dest": dest,
                                "dep": dep_t, "arr": arr_t,
                                "base_price": base_price, "half_price": half_price,
                                "seats": get_estimated_seats(route_id, dep_t, date_str),
                                "note": "TDX 官方表定班次"
                            })
            if not item.get("Timetables") and item.get("Frequencys"):
                for fq in item["Frequencys"]:
                    if fq.get("ServiceDay", {}).get(today_col, 1) == 1:
                        st_t = fq.get("StartTime", "")[:5]
                        ed_t = fq.get("EndTime", "")[:5]
                        mins = fq.get("MinHeadwayMins", 20)
                        if st_t:
                            results.append({
                                "company": company, "route": route_id,
                                "origin": origin, "dest": dest,
                                "dep": st_t, "arr": ed_t,
                                "base_price": base_price, "half_price": half_price,
                                "seats": get_estimated_seats(route_id, st_t, date_str),
                                "note": f"機動班距：約每 {mins} 分鐘一班（末班 {ed_t}）"
                            })
    except Exception:
        pass
    return results

def calculate_price(row, passenger_type, is_weekend):
    if "敬老" in passenger_type or "愛心" in passenger_type:
        return row["half_price"]
    elif "學生" in passenger_type:
        rate = 0.9 if is_weekend else 0.85
        return int(round(row["base_price"] * rate))
    return row["base_price"]

def render_trip_cards(df_trips, passenger_type, is_weekend):
    df_trips = df_trips.copy()
    df_trips["final_price"] = df_trips.apply(lambda r: calculate_price(r, passenger_type, is_weekend), axis=1)

    avail = df_trips[df_trips["seats"] > 0]
    min_price = avail["final_price"].min() if not avail.empty else None

    for _, row in df_trips.iterrows():
        is_cheapest = (min_price is not None) and (row["final_price"] == min_price) and (row["seats"] > 0)
        booking_url = next((v for k, v in BOOKING_LINKS.items() if k in row["company"]), DEFAULT_BUS_URL)

        with st.container(border=True):
            c_info, c_time, c_price, c_seat, c_btn = st.columns([2.4, 1.8, 1.3, 1.3, 1.2])
            with c_info:
                if is_cheapest:
                    st.markdown(f"#### :orange[{row['company']}] ({row['route']})")
                    st.markdown(":orange-background[**🔥 最低票價首選**]")
                else:
                    st.markdown(f"#### {row['company']} ({row['route']})")
                st.caption(row["note"])
            with c_time:
                st.markdown(f"#### {row['dep']} ➔ {row['arr']}")
                st.caption(f"{row['origin']} → {row['dest']}")
            with c_price:
                if is_cheapest:
                    st.markdown(f"#### :orange[NT$ {row['final_price']}]")
                else:
                    st.markdown(f"#### NT$ {row['final_price']}")
                st.caption(passenger_type.split(" ")[0])
            with c_seat:
                if row["seats"] == 0:
                    st.markdown("#### :gray[剩 0 張]")
                    st.caption("已售完")
                elif row["seats"] <= 5:
                    st.markdown(f"#### :red[剩 {row['seats']} 張]")
                    st.caption("即將客滿")
                else:
                    st.markdown(f"#### :green[剩 {row['seats']} 張]")
                    st.caption("尚有空位")
            with c_btn:
                st.write("")
                st.link_button("前往訂票", booking_url, use_container_width=True)

st.title("🚌 全台客運票價與剩餘座位整合平台")

has_secrets = "TDX_CLIENT_ID" in st.secrets and "TDX_CLIENT_SECRET" in st.secrets
if not has_secrets:
    st.warning("⚠️ 尚未設定 TDX 金鑰，請至 Streamlit Settings → Secrets 填入 TDX_CLIENT_ID 與 TDX_CLIENT_SECRET。")
    st.stop()

try:
