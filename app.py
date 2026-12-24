import streamlit as st
import pandas as pd
import requests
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

@st.cache_data(ttl=86400, show_spinner="正在載入全台客運路線資料...")
def fetch_intercity_routes(token):
    url = f"{API_BASE}/Route/InterCity?$format=JSON"
    headers = {"Authorization": f"Bearer {token}"}
    res = requests.get(url, headers=headers, timeout=15)
    res.raise_for_status()
    routes = []
    for r in res.json():
        dep = r.get("DepartureStopNameZh", "")
        dest = r.get("DestinationStopNameZh", "")
        if dep and dest:
            op = r["Operators"][0]["OperatorName"]["Zh_tw"] if r.get("Operators") else "客運業者"
            routes.append({
                "route_id": r["RouteName"]["Zh_tw"],
                "company": op,
                "origin": dep,
                "dest": dest,
            })
    return pd.DataFrame(routes)

@st.cache_data(ttl=3600, show_spinner="正在比對各家客運時刻與票價...")
def fetch_route_details(token, route_id, company, origin, dest, weekday_idx):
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
                if origin in od["OriginStop"]["StopName"]["Zh_tw"] and dest in od["DestinationStop"]["StopName"]["Zh_tw"]:
                    for f in od.get("Fares", []):
                        if f.get("FareClass") == 1 and base_price is None:
                            base_price = int(f["Price"])
                        elif f.get("FareClass") in [2, 3] and half_price is None:
                            half_price = int(f["Price"])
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

st.title("🚌 全台客運票價與時刻整合比價平台")

has_secrets = "TDX_CLIENT_ID" in st.secrets and "TDX_CLIENT_SECRET" in st.secrets
if not has_secrets:
    st.warning("⚠️ 尚未在 Streamlit Secrets 設定 TDX 金鑰，請至 Settings → Secrets 填入 TDX_CLIENT_ID 與 TDX_CLIENT_SECRET。")
    st.stop()

try:
    token = get_tdx_token(st.secrets["TDX_CLIENT_ID"], st.secrets["TDX_CLIENT_SECRET"])
    routes_df = fetch_intercity_routes(token)
except Exception as e:
    st.error(f"TDX 連線失敗，請檢查金鑰是否正確或已通過審核：{e}")
    st.stop()

with st.container(border=True):
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        origin_kw = st.text_input("出發地關鍵字", value="台北")
    with col2:
        dest_kw = st.text_input("目的地關鍵字", value="台中")
    with col3:
        travel_date = st.date_input("搭乘日期", datetime.today())
    with col4:
        passenger_type = st.selectbox(
            "乘客特質 / 身分",
            ["全票", "學生票 (依業者折扣估算)", "敬老票 (65歲以上半價)", "愛心票 (身心障礙半價)"]
        )

    col_t1, col_t2, col_t3, col_sort = st.columns([1.2, 1, 1, 1.2])
    with col_t1:
        time_mode = st.radio("時間篩選基準", ["依出發時間", "依抵達時間"], horizontal=True)
    with col_t2:
        start_time = st.time_input("最早時間", time(6, 0))
    with col_t3:
        end_time = st.time_input("最晚時間", time(23, 59))
    with col_sort:
        sort_by = st.selectbox("排序方式", ["票價由低到高", "出發時間由早到晚"])

matched_routes = routes_df[
    routes_df["origin"].str.contains(origin_kw, na=False) &
    routes_df["dest"].str.contains(dest_kw, na=False)
].drop_duplicates(subset=["route_id"])

if matched_routes.empty:
    st.info(f"🔍 找不到從「{origin_kw}」直達「{dest_kw}」的公路客運路線，請嘗試輸入縣市名稱（例如：台北、台中、台南、高雄、宜蘭）。")
else:
    all_trips = []
    for _, r in matched_routes.head(12).iterrows():
        trips = fetch_route_details(
            token, r["route_id"], r["company"], r["origin"], r["dest"], travel_date.weekday()
        )
        all_trips.extend(trips)

    if not all_trips:
        st.info("該路線目前無公開時刻表或票價資料，建議調整起訖站關鍵字。")
    else:
        res_df = pd.DataFrame(all_trips).drop_duplicates(subset=["company", "route", "dep"])
        target_col = "dep" if time_mode == "依出發時間" else "arr"
        res_df["t_obj"] = pd.to_datetime(res_df[target_col], format="%H:%M", errors="coerce").dt.time
        res_df = res_df.dropna(subset=["t_obj"])
        res_df = res_df[(res_df["t_obj"] >= start_time) & (res_df["t_obj"] <= end_time)]

        if res_df.empty:
            st.info("🔍 此時間區間內無班次，請放寬最早/最晚時間。")
        else:
            is_weekend = travel_date.weekday() >= 5
            res_df["final_price"] = res_df.apply(lambda r: calculate_price(r, passenger_type, is_weekend), axis=1)
            min_price = res_df["final_price"].min()

            if sort_by == "票價由低到高":
                res_df = res_df.sort_values(by=["final_price", "dep"])
            else:
                res_df = res_df.sort_values(by=["dep"])

            st.subheader(f"找到 {len(res_df)} 筆真實班次（{passenger_type}）")
            st.caption("💡 註：TDX 開放資料提供官方表定時刻與全/半票價；實際剩餘空位與網路促銷票請點擊右側按鈕至客運官網確認。")

            for _, row in res_df.iterrows():
                is_cheapest = row["final_price"] == min_price
                card_bg = "#FFFBEB" if is_cheapest else "#FFFFFF"
                border_color = "#F59E0B" if is_cheapest else "#E5E7EB"
                badge = " 🔥 最低票價" if is_cheapest else ""
                price_color = "#D97706" if is_cheapest else "#111827"
                booking_url = next((v for k, v in BOOKING_LINKS.items() if k in row["company"]), DEFAULT_BUS_URL)

                c1, c2 = st.columns([5, 1])
                with c1:
                    card_html = (
                        f'<div style="background-color:{card_bg}; border:2px solid {border_color}; border-radius:12px; padding:14px 18px; margin-bottom:8px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap;">'
                        f'<div style="min-width:200px;"><div style="font-size:18px; font-weight:bold; color:#1F2937;">{row["company"]} <span style="font-size:14px; color:#6B7280;">({row["route"]} 路線)</span><span style="color:#D97706; font-size:14px;">{badge}</span></div>'
                        f'<div style="font-size:13px; color:#6B7280; margin-top:4px;">{row["note"]}</div></div>'
                        f'<div style="text-align:center; min-width:180px;"><span style="font-size:20px; font-weight:bold; color:#111827;">{row["dep"]} ➔ {row["arr"]}</span>'
                        f'<div style="font-size:12px; color:#6B7280;">{row["origin"]} → {row["dest"]}</div></div>'
                        f'<div style="text-align:right; min-width:120px;"><div style="font-size:24px; font-weight:800; color:{price_color};">NT$ {row["final_price"]}</div>'
                        f'<div style="font-size:12px; color:#059669;">官方申報票價</div></div></div>'
                    )
