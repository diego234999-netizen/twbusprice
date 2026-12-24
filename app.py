import streamlit as st
import pandas as pd

from datetime import date, time

import bus_api as api


# =====================================
# 網站設定
# =====================================

st.set_page_config(
    page_title="全台客運票價智慧比價系統",
    page_icon="🚌",
    layout="wide"
)


# =====================================
# 網站標題
# =====================================

st.title("🚌 全台客運票價智慧比價系統")

st.markdown(
    """
    比較全台客運票價，尋找符合需求的搭乘方案。

    **支援的購票方式：**
    - 🎫 客運公司官網線上訂票
    - 🏪 客運站現場購買紙本車票
    """
)

st.info(
    "本網站僅收錄已確認購票方式的客運站點。"
    "票價與時刻為 TDX 資料參考值，"
    "實際售票價格、班次及剩餘座位"
    "請以客運公司公告為準。"
)


# =====================================
# TDX API 金鑰
# =====================================

try:

    CLIENT_ID = st.secrets["TDX_CLIENT_ID"]

    CLIENT_SECRET = st.secrets[
        "TDX_CLIENT_SECRET"
    ]

except (KeyError, FileNotFoundError):

    st.error(
        "尚未設定 TDX API 金鑰。"
        "請至 Streamlit Cloud Secrets 設定。"
    )

    st.stop()


# =====================================
# 取得客運資料
# =====================================

try:

    with st.spinner(
        "正在載入全台客運資料..."
    ):

        db = api.build_db(
            CLIENT_ID,
            CLIENT_SECRET
        )

except api.TDXError as exc:

    st.error(
        f"客運資料載入失敗：{exc}"
    )

    st.stop()


origins = db["origins"]


# =====================================
# 售票站資料檢查
# =====================================

if not origins:

    st.warning(
        "目前尚無已驗證的售票站點。"
    )

    st.markdown(
        """
        ### 如何啟用查詢？

        請在 `bus_api.py` 的
        `VERIFIED_TICKETS` 中加入
        已確認支援線上訂票或現場紙本購票的站點。

        每筆資料必須包含：

        - 客運業者名稱
        - TDX RouteUID
        - TDX StopUID
        - 購票方式

        系統不會把未確認的普通站牌
        自動視為售票站。
        """
    )

    st.stop()


# =====================================
# 查詢介面
# =====================================

st.divider()

st.subheader("🔎 查詢客運")

with st.container(border=True):

    c1, c2, c3, c4 = st.columns(4)

    origin_cities = sorted(
        origins.keys()
    )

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

    origin_stations = origins.get(
        oc,
        []
    )

    os = c2.selectbox(
        "出發站點",
        origin_stations
    )

    destination_cities = sorted({
        key[2]
        for key in db["od"]
        if (
            key[0] == oc
            and key[1] == os
        )
    })

    dc = c3.selectbox(
        "目的縣市",
        destination_cities
    )

    destination_stations = sorted({
        key[3]
        for key in db["od"]
        if (
            key[0] == oc
            and key[1] == os
            and key[2] == dc
        )
    })

    ds = c4.selectbox(
        "目的站點",
        destination_stations
    )

    st.divider()

    d1, d2, d3, d4 = st.columns(4)

    travel_date = d1.date_input(
        "搭乘日期",
        date.today(),
        min_value=date.today()
    )

    earliest = d2.time_input(
        "最早出發時間",
        time(0, 0)
    )

    latest = d3.time_input(
        "最晚出發時間",
        time(23, 59)
    )

    ticket_filter = d4.selectbox(
        "購票方式",
        [
            "全部",
            "線上訂票",
            "現場紙本購票"
        ]
    )

    sort_by = st.selectbox(
        "排序方式",
        [
            "票價由低至高",
            "出發時間由早至晚"
        ]
    )

    search = st.button(
        "🔍 搜尋最便宜客運",
        type="primary",
        use_container_width=True
    )


# =====================================
# 儲存查詢條件
# =====================================

if search:

    st.session_state["query"] = {
        "oc": oc,
        "os": os,
        "dc": dc,
        "ds": ds,
        "date": travel_date,
        "earliest": earliest,
        "latest": latest,
        "ticket": ticket_filter,
        "sort": sort_by
    }


# =====================================
# 顯示查詢結果
# =====================================

if "query" in st.session_state:

    q = st.session_state["query"]

    st.divider()

    st.subheader("🏆 客運比價結果")

    st.markdown(
        f"""
        **出發：** {q['oc']} {q['os']}

        **目的：** {q['dc']} {q['ds']}

        **日期：** {q['date']}
        """
    )

    if q["earliest"] > q["latest"]:

        st.warning(
            "最早出發時間不可晚於最晚出發時間。"
        )

        st.stop()

    with st.spinner(
        "正在搜尋符合條件的客運班次..."
    ):

        trips, errors = api.query_trips(
            CLIENT_ID,
            CLIENT_SECRET,
            db,
            q["oc"],
            q["os"],
            q["dc"],
            q["ds"],
            q["date"].weekday()
        )

    if errors:

        st.warning(
            f"有 {len(errors)} 筆路線查詢失敗，"
            "目前結果可能不完整。"
        )

    if not trips:

        st.info(
            "目前查無符合條件、"
            "且具有明確票價與時刻資料的班次。"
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
                "price",
                "ticket"
            ]
        )

        # =============================
        # 購票方式篩選
        # =============================

        if q["ticket"] == "線上訂票":

            df = df[
                df["ticket"] == "online"
            ]

        elif q["ticket"] == "現場紙本購票":

            df = df[
                df["ticket"] == "counter"
            ]

        # =============================
        # 時間篩選
        # =============================

        df["time_obj"] = pd.to_datetime(
            df["dep"],
            format="%H:%M",
            errors="coerce"
        ).dt.time

        df = df.dropna(
            subset=["time_obj"]
        )

        df = df[
            (df["time_obj"] >= q["earliest"])
            &
            (df["time_obj"] <= q["latest"])
        ]

        if df.empty:

            st.info(
                "指定條件內沒有符合的客運班次。"
            )

        else:

            # =============================
            # 排序
            # =============================

            if q["sort"] == "票價由低至高":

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

            # =============================
            # 統計
            # =============================

            a, b, c = st.columns(3)

            a.metric(
                "最低全票參考價",
                f"NT$ {lowest}"
            )

            b.metric(
                "符合條件班次",
                len(df)
            )

            c.metric(
                "客運業者數量",
                df["co"].nunique()
            )

            st.divider()

            # =============================
            # 客運卡片
            # =============================

            for _, row in df.iterrows():

                with st.container(border=True):

                    c1, c2, c3, c4 = st.columns(
                        [2.2, 1.8, 1.4, 1.6]
                    )

                    # 客運公司
                    c1.markdown(
                        f"### {row['co']}"
                    )

                    c1.caption(
                        f"路線：{row['id']}"
                    )

                    c1.caption(
                        f"{row['o']} → {row['d']}"
                    )

                    # 時間
                    c2.markdown(
                        f"### {row['dep']}"
                    )

                    arrival = (
                        row["arr"]
                        if row["arr"]
                        else "未提供"
                    )

                    c2.caption(
                        f"抵達：{arrival}"
                    )

                    # 票價
                    c3.markdown(
                        f"### NT$ {int(row['price'])}"
                    )

                    if int(row["price"]) == lowest:

                        c3.success(
                            "🏆 最低參考價"
                        )

                    # 購票方式
                    ticket = row["ticket"]

                    if ticket == "online":

                        c4.success(
                            "🎫 線上訂票"
                        )

                        button_text = "前往官網訂票"

                    else:

                        c4.info(
                            "🏪 現場紙本購票"
                        )

                        button_text = "查看客運官網"

                    c4.link_button(
                        button_text,
                        row["url"],
                        use_container_width=True
                    )

            st.caption(
                "以上為 TDX 提供的全票參考價與"
                "靜態班表，並非即時售票結果。"
                "實際資訊以客運公司為準。"
            )

else:

    st.divider()

    st.info(
        "請選擇出發地、目的地、"
        "日期與時間後開始查詢。"
    )
