import streamlit as st
import pandas as pd

from datetime import date, time

import bus_api as api


st.set_page_config(
    page_title="全台客運票價與時刻查詢",
    layout="wide"
)


LINKS = {
    "國光": "https://order.kingbus.com.tw/",
    "統聯": "https://www.ubus.com.tw/",
    "和欣": "https://www.ebus.com.tw/",
    "葛瑪蘭": "https://web.kamalan.com.tw/",
    "首都": "https://www.capital-bus.com.tw/",
    "臺北客運": "https://www.tpebus.com.tw/",
    "日統": "https://www.solarbus.com.tw/",
    "南投客運": "http://www.ntbus.com.tw/",
    "全航客運": "http://www.chbus.com.tw/",
    "員林客運": "http://www.ylbus.com.tw/",
    "高雄客運": "https://www.ksbus.com.tw/",
    "屏東客運": "http://www.ptbus.com.tw/"
}

DEFAULT_URL = "https://www.taiwanbus.tw/"


st.title("🚌 全台客運票價與時刻整合查詢")

st.info(
    "本系統整合交通部 TDX 客運資料，"
    "提供直達班次及全票參考價比較。"
    "實際票價、發車時間、優惠及剩餘座位，"
    "請以各客運公司官網為準。"
)


# =========================
# TDX API 金鑰
# =========================

try:
    cid = st.secrets["TDX_CLIENT_ID"]
    secret = st.secrets["TDX_CLIENT_SECRET"]

except (KeyError, FileNotFoundError):
    st.error(
        "尚未設定 TDX API 金鑰，"
        "請至 Streamlit Cloud Secrets 設定。"
    )
    st.stop()


# =========================
# 載入站點資料
# =========================

try:
    with st.spinner(
        "正在載入全台客運站點資料..."
    ):
        db = api.build_db(cid, secret)

except api.TDXError as exc:
    st.error(str(exc))
    st.stop()


origins = db["origins"]

if not origins:
    st.warning(
        "目前沒有可用的跨縣市客運站點資料。"
    )
    st.stop()


# =========================
# 使用者查詢條件
# =========================

st.subheader("🔎 查詢條件")

with st.container(border=True):

    c1, c2, c3, c4 = st.columns(4)

    origin_cities = sorted(origins)

    default_index = (
        origin_cities.index("臺北市")
        if "臺北市" in origin_cities
        else 0
    )

    oc = c1.selectbox(
        "出發縣市",
        origin_cities,
        index=default_index
    )

    os = c2.selectbox(
        "出發站點",
        origins[oc]
    )

    destination_cities = sorted({
        k[2]
        for k in db["od"]
        if k[0] == oc and k[1] == os
    })

    dc = c3.selectbox(
        "目的縣市",
        destination_cities
    )

    destination_stops = sorted({
        k[3]
        for k in db["od"]
        if (
            k[0] == oc
            and k[1] == os
            and k[2] == dc
        )
    })

    ds = c4.selectbox(
        "目的站點",
        destination_stops
    )

    d1, d2, d3, d4 = st.columns(4)

    travel = d1.date_input(
        "搭乘日期",
        date.today(),
        min_value=date.today()
    )

    fare_type = d2.selectbox(
        "票種身分",
        [
            "全票",
            "學生／敬老／愛心（需向業者確認）"
        ]
    )

    earliest = d3.time_input(
        "最早出發時間",
        time(0, 0)
    )

    latest = d4.time_input(
        "最晚出發時間",
        time(23, 59)
    )

    order = st.selectbox(
        "排序方式",
        [
            "票價由低至高",
            "出發時間由早至晚"
        ]
    )

    submit = st.button(
        "🔍 查詢最便宜客運",
        type="primary",
        use_container_width=True
    )


# =========================
# 儲存查詢條件
# =========================

if submit:

    st.session_state["query"] = {
        "oc": oc,
        "os": os,
        "dc": dc,
        "ds": ds,
        "travel": travel,
        "fare_type": fare_type,
        "earliest": earliest,
        "latest": latest,
        "order": order
    }


# =========================
# 查詢結果
# =========================

if "query" in st.session_state:

    q = st.session_state["query"]

    st.divider()

    st.subheader("🚌 客運比價結果")

    st.write(
        f"{q['oc']} {q['os']} "
        f"→ {q['dc']} {q['ds']}"
    )

    if q["earliest"] > q["latest"]:
        st.warning(
            "最早出發時間不可晚於最晚出發時間。"
        )
        st.stop()

    if q["fare_type"] != "全票":
        st.warning(
            "目前優惠票價尚未完成各業者驗證，"
            "下方僅顯示全票參考價。"
        )

    with st.spinner(
        "正在比較各客運公司票價..."
    ):

        trips, errors = api.query_trips(
            cid,
            secret,
            db,
            q["oc"],
            q["os"],
            q["dc"],
            q["ds"],
            q["travel"].weekday()
        )

    if errors:
        st.warning(
            f"有 {len(errors)} 筆路線查詢失敗，"
            "結果可能不完整。"
        )

    if not trips:

        st.info(
            "查無同時具有明確站間票價與"
            "出發時間的直達班次。"
            "建議改選其他站點，"
            "或前往客運官網確認。"
        )

    else:

        df = pd.DataFrame(trips)

        df = df.drop_duplicates(
            subset=[
                "co",
                "id",
                "o",
                "d",
                "dep",
                "arr",
                "price"
            ]
        )

        df["t"] = pd.to_datetime(
            df["dep"],
            format="%H:%M",
            errors="coerce"
        ).dt.time

        df = df.dropna(subset=["t"])

        df = df[
            (df["t"] >= q["earliest"])
            &
            (df["t"] <= q["latest"])
        ]

        if df.empty:

            st.info(
                "指定時間內沒有符合條件的班次。"
            )

        else:

            if q["order"] == "票價由低至高":

                df = df.sort_values(
                    ["price", "dep"]
                )

            else:

                df = df.sort_values(
                    ["dep", "price"]
                )

            lowest = int(
                df["price"].min()
            )

            st.success(
                f"找到 {len(df)} 筆符合條件的班次！"
            )

            st.metric(
                "🏆 最低全票參考價",
                f"NT$ {lowest}"
            )

            st.divider()

            # =====================
            # 顯示客運卡片
            # =====================

            for _, r in df.iterrows():

                with st.container(border=True):

                    a, b, c, d = st.columns(
                        [2.2, 1.7, 1.2, 1.4]
                    )

                    a.markdown(
                        f"### {r['co']}"
                    )

                    a.caption(
                        f"路線：{r['id']}"
                    )

                    a.caption(
                        f"{r['o']} → {r['d']}"
                    )

                    arrival = (
                        r["arr"]
                        if r["arr"]
                        else "未提供"
                    )

                    b.markdown(
                        f"### {r['dep']}"
                    )

                    b.caption(
                        f"抵達時間：{arrival}"
                    )

                    c.markdown(
                        f"### NT$ {int(r['price'])}"
                    )

                    if int(r["price"]) == lowest:

                        c.success(
                            "🏆 最低參考票價"
                        )

                    url = next(
                        (
                            v
                            for k, v in LINKS.items()
                            if k in r["co"]
                        ),
                        DEFAULT_URL
                    )

                    d.link_button(
                        "前往官網查詢",
                        url,
                        use_container_width=True
                    )

else:

    st.divider()

    st.info(
        "請選擇出發地、目的地、"
        "搭乘日期及時間，"
        "再點擊查詢按鈕。"
    )
