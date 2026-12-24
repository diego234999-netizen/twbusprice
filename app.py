import streamlit as st
import pandas as pd
from datetime import datetime, time

# 頁面基本設定
st.set_page_config(
    page_title="全台客運比價與剩餘座位查詢",
    page_icon="🚌",
    layout="wide"
)

# 模擬全台各家客運班次資料（未來可替換為 TDX API 或資料庫查詢）
@st.cache_data
def load_bus_data():
    data = [
        {"company": "國光客運", "route": "1819", "origin": "台北轉運站", "dest": "台中朝馬", "dep": "08:00", "arr": "10:20", "base_price": 300, "seats": 12, "note": "三排座 / 免費Wi-Fi"},
        {"company": "統聯客運", "route": "1619", "origin": "台北轉運站", "dest": "台中朝馬", "dep": "08:15", "arr": "10:35", "base_price": 290, "seats": 5, "note": "優惠時段"},
        {"company": "和欣客運", "route": "7500", "origin": "台北轉運站", "dest": "台中朝馬", "dep": "08:30", "arr": "10:45", "base_price": 320, "seats": 18, "note": "白金臥艙座椅"},
        {"company": "統聯客運", "route": "1619", "origin": "台北轉運站", "dest": "台中朝馬", "dep": "09:00", "arr": "11:20", "base_price": 260, "seats": 3, "note": "促銷離峰票"},
        {"company": "國光客運", "route": "1819", "origin": "台北轉運站", "dest": "台中朝馬", "dep": "09:30", "arr": "11:50", "base_price": 300, "seats": 0, "note": "已售完"},
        {"company": "和欣客運", "route": "7500", "origin": "台中朝馬", "dest": "台南轉運站", "dep": "10:00", "arr": "11:50", "base_price": 250, "seats": 9, "note": "三排座"},
        {"company": "統聯客運", "route": "1625", "origin": "台中朝馬", "dest": "台南轉運站", "dep": "10:20", "arr": "12:15", "base_price": 220, "seats": 14, "note": "平日優惠"},
        {"company": "葛瑪蘭客運", "route": "1915", "origin": "板橋轉運站", "dest": "宜蘭轉運站", "dep": "09:10", "arr": "10:30", "base_price": 145, "seats": 20, "note": "雪隧直達"},
        {"company": "首都客運", "route": "1572", "origin": "台北轉運站", "dest": "宜蘭轉運站", "dep": "09:20", "arr": "10:35", "base_price": 140, "seats": 7, "note": "班次密集"},
    ]
    return pd.DataFrame(data)

# 依據乘客特質計算折扣票價
def calculate_price(base_price, passenger_type, is_weekend):
    if passenger_type == "敬老票 (65歲以上)":
        return int(round(base_price * 0.5))
    elif passenger_type == "愛心票 (身心障礙及陪伴者)":
        return int(round(base_price * 0.5))
    elif passenger_type == "學生票 (需出示學生證)":
        # 假設學生平日約 85 折、假日約 9 折
        rate = 0.9 if is_weekend else 0.85
        return int(round(base_price * rate))
    else:  # 全票
        return base_price

# --- 網站標題與查詢條件區 ---
st.title("🚌 全台客運票價與剩餘座位整合平台")
st.caption("一次比較國光、統聯、和欣、葛瑪蘭、首都等客運即時票價與空位")

df = load_bus_data()
stations = sorted(list(set(df["origin"]).union(set(df["dest"]))))

with st.container(border=True):
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        origin = st.selectbox("出發點", stations, index=stations.index("台北轉運站"))
    with col2:
        dest = st.selectbox("目的地", stations, index=stations.index("台中朝馬"))
    with col3:
        travel_date = st.date_input("搭乘日期", datetime.today())
    with col4:
        passenger_type = st.selectbox(
            "乘客特質 / 身分",
            ["全票", "學生票 (需出示學生證)", "敬老票 (65歲以上)", "愛心票 (身心障礙及陪伴者)"]
        )

    col_t1, col_t2, col_t3, col_sort = st.columns([1.2, 1, 1, 1.2])
    with col_t1:
        time_mode = st.radio("時間篩選基準", ["依出發時間", "依抵達時間"], horizontal=True)
    with col_t2:
        start_time = st.time_input("最早時間", time(7, 0))
    with col_t3:
        end_time = st.time_input("最晚時間", time(22, 0))
    with col_sort:
        sort_by = st.selectbox("排序方式", ["票價由低到高", "出發時間由早到晚"])

# --- 資料篩選與計算邏輯 ---
if origin == dest:
    st.warning("⚠️ 出發點與目的地不能相同，請重新選擇。")
else:
    is_weekend = travel_date.weekday() >= 5
    filtered = df[(df["origin"] == origin) & (df["dest"] == dest)].copy()

    # 時間篩選
    target_col = "dep" if time_mode == "依出發時間" else "arr"
    filtered["target_time_obj"] = pd.to_datetime(filtered[target_col], format="%H:%M").dt.time
    filtered = filtered[(filtered["target_time_obj"] >= start_time) & (filtered["target_time_obj"] <= end_time)]

    if filtered.empty:
        st.info("🔍 找不到符合該時段與起訖站的班次，建議放寬時間範圍再試試。")
    else:
        # 計算該乘客特質的實際票價
        filtered["final_price"] = filtered["base_price"].apply(
            lambda p: calculate_price(p, passenger_type, is_weekend)
        )

        # 找出「尚有座位」的班次中的最低票價
        available_buses = filtered[filtered["seats"] > 0]
        min_price = available_buses["final_price"].min() if not available_buses.empty else None

        # 排序
        if sort_by == "票價由低到高":
            filtered = filtered.sort_values(by=["final_price", "dep"])
        else:
            filtered = filtered.sort_values(by=["dep"])

        st.subheader(f"搜尋結果：共 {len(filtered)} 班次（{passenger_type}）")

        # --- 逐筆渲染班次卡片 ---
        for _, row in filtered.iterrows():
            is_cheapest = (min_price is not None) and (row["final_price"] == min_price) and (row["seats"] > 0)
            is_sold_out = row["seats"] == 0

            # 最低價採用醒目琥珀黃/綠色邊框與底色標示
            if is_cheapest:
                card_bg = "#FFFBEB"
                border_color = "#F59E0B"
                badge_html = '<span style="background-color:#F59E0B; color:white; padding:3px 10px; border-radius:12px; font-weight:bold; font-size:13px;">🔥 全場最低價</span>'
                price_color = "#D97706"
            elif is_sold_out:
                card_bg = "#F3F4F6"
                border_color = "#D1D5DB"
                badge_html = '<span style="background-color:#9CA3AF; color:white; padding:3px 10px; border-radius:12px; font-size:13px;">已無座位</span>'
                price_color = "#6B7280"
            else:
                card_bg = "#FFFFFF"
                border_color = "#E5E7EB"
                badge_html = ""
                price_color = "#111827"

            # 剩餘座位顏色提示
            if row["seats"] == 0:
                seat_text = "剩餘 0 張"
                seat_color = "#9CA3AF"
            elif row["seats"] <= 5:
                seat_text = f"剩餘 {row['seats']} 張（即將客滿）"
                seat_color = "#DC2626"
            else:
                seat_text = f"剩餘 {row['seats']} 張"
                seat_color = "#059669"

            card_html = f"""
            <div style="background-color:{card_bg}; border: 2px solid {border_color}; border-radius: 12px; padding: 16px 20px; margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap;">
                <div style="min-width: 200px;">
                    <div style="font-size: 18px; font-weight: bold; color: #1F2937;">
                        {row['company']} <span style="font-size: 14px; color: #6B7280;">({row['route']} 路線)</span> {badge_html}
                    </div>
                    <div style="font-size: 13px; color: #6B7280; margin-top: 4px;">{row['note']}</div>
                </div>
                <div style="text-align: center; min-width: 180px;">
                    <span style="font-size: 20px; font-weight: bold; color: #111827;">{row['dep']}</span>
                    <span style="color: #9CA3AF; margin: 0 8px;">➔</span>
                    <span style="font-size: 20px; font-weight: bold; color: #111827;">{row['arr']}</span>
                    <div style="font-size: 12px; color: #6B7280;">{row['origin']} → {row['dest']}</div>
                </div>
                <div style="text-align: right; min-width: 150px;">
                    <div style="font-size: 24px; font-weight: 800; color: {price_color};">NT$ {row['final_price']}</div>
                    <div style="font-size: 14px; font-weight: bold; color: {seat_color};">{seat_text}</div>
                </div>
            </div>
            """
            st.markdown(card_html, unsafe_allow_html=True)
