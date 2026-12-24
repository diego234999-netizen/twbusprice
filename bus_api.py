import re
import time
from collections import defaultdict
from urllib.parse import quote

import requests
import streamlit as st


# =====================================
# TDX API 設定
# =====================================

BASE = "https://tdx.transportdata.tw/api/basic/v2/Bus"

TOKEN_URL = (
    "https://tdx.transportdata.tw/auth/realms/"
    "TDXConnect/protocol/openid-connect/token"
)


# =====================================
# 全台縣市
# =====================================

CITIES = {
    "KEE": "基隆市",
    "TPE": "臺北市",
    "NWT": "新北市",
    "TAO": "桃園市",
    "HSZ": "新竹市",
    "HSQ": "新竹縣",
    "MIA": "苗栗縣",
    "TXG": "臺中市",
    "CHA": "彰化縣",
    "NAN": "南投縣",
    "YUN": "雲林縣",
    "CYI": "嘉義市",
    "CYQ": "嘉義縣",
    "TNN": "臺南市",
    "KHH": "高雄市",
    "PIF": "屏東縣",
    "ILA": "宜蘭縣",
    "HUA": "花蓮縣",
    "TTT": "臺東縣",
    "PEN": "澎湖縣",
    "KIN": "金門縣",
    "LIE": "連江縣",
}

DAYS = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]


# =====================================
# 已驗證售票站資料
# =====================================
#
# 必須確認「客運業者 + 路線 + 站點」
# 確實提供線上訂票或現場紙本購票。
#
# 格式：
#
# ("業者名稱", "RouteUID", "StopUID"): "online"
#
# 或：
#
# ("業者名稱", "RouteUID", "StopUID"): "counter"
#
# online  = 線上訂票
# counter = 現場紙本購票
#
# RouteUID 與 StopUID 請使用 TDX 的真實代碼。
#
# 注意：
# 以下預設為空，避免把未確認的站點
# 錯誤標示成可以購票。
#
# 經過業者官網或售票資訊驗證後，
# 再將資料加入此處。
# =====================================

VERIFIED_TICKETS = {

}


# =====================================
# 客運公司官網
# =====================================

OPERATOR_LINKS = {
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
    "屏東客運": "http://www.ptbus.com.tw/",
}

DEFAULT_URL = "https://www.taiwanbus.tw/"


class TDXError(RuntimeError):
    pass


# =====================================
# 文字處理
# =====================================

def zh(value):

    if isinstance(value, dict):
        return str(
            value.get("Zh_tw")
            or value.get("En")
            or ""
        ).strip()

    return str(value or "").strip()


def norm(value):

    return re.sub(
        r"\s+",
        "",
        zh(value).replace("台", "臺")
    )


def stop_name(obj):

    if not isinstance(obj, dict):
        return norm(obj)

    return norm(
        obj.get("StopName")
        or obj.get("StageName")
    )


def stop_uid(obj):

    if not isinstance(obj, dict):
        return ""

    return str(
        obj.get("StopUID")
        or obj.get("StopID")
        or ""
    )


def same_stop(a, b):

    aid = stop_uid(a)
    bid = stop_uid(b)

    if aid and bid:
        return aid == bid

    an = stop_name(a)
    bn = stop_name(b)

    return bool(an and an == bn)


# =====================================
# 售票方式判斷
# =====================================

def ticket_type(operator, route_uid, stop):

    key = (
        operator,
        route_uid,
        stop_uid(stop)
    )

    return VERIFIED_TICKETS.get(key)


def ticket_label(ticket):

    if ticket == "online":
        return "線上訂票"

    if ticket == "counter":
        return "現場紙本購票"

    return "未確認"


def operator_url(operator):

    for name, url in OPERATOR_LINKS.items():

        if name in operator:
            return url

    return DEFAULT_URL


# =====================================
# API 請求
# =====================================

def request_json(
    url,
    token=None,
    params=None,
    method="GET",
    data=None
):

    headers = {}

    if token:
        headers["Authorization"] = f"Bearer {token}"

    for attempt in range(3):

        try:

            if method == "POST":

                response = requests.post(
                    url,
                    data=data,
                    timeout=20
                )

            else:

                response = requests.get(
                    url,
                    headers=headers,
                    params=params,
                    timeout=30
                )

            if response.status_code in [
                429, 500, 502, 503, 504
            ]:

                if attempt < 2:
                    time.sleep(
                        1.5 * (attempt + 1)
                    )
                    continue

            if response.status_code == 429:

                raise TDXError(
                    "TDX API 已達流量限制，請稍後重試。"
                )

            response.raise_for_status()

            result = response.json()

            if not isinstance(
                result,
                (list, dict)
            ):
                raise TDXError(
                    "TDX 回傳格式異常。"
                )

            return result

        except (
            requests.RequestException,
            ValueError
        ) as exc:

            if attempt == 2:

                raise TDXError(
                    f"TDX 連線失敗：{exc}"
                ) from exc

            time.sleep(attempt + 1)

    raise TDXError(
        "TDX 暫時無法使用。"
    )


# =====================================
# Token
# =====================================

@st.cache_data(
    ttl=300,
    show_spinner=False
)
def get_token(client_id, client_secret):

    data = request_json(
        TOKEN_URL,
        method="POST",
        data={
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret
        }
    )

    token = data.get("access_token")

    if not token:

        raise TDXError(
            "TDX 未回傳 Access Token。"
        )

    return token


# =====================================
# 分頁取得完整資料
# =====================================

def paged(endpoint, token, select=None):

    results = []

    for skip in range(0, 100000, 1000):

        params = {
            "$format": "JSON",
            "$top": 1000,
            "$skip": skip
        }

        if select:
            params["$select"] = select

        rows = request_json(
            f"{BASE}/{endpoint}",
            token,
            params
        )

        if not isinstance(rows, list):

            raise TDXError(
                "TDX 清單格式不正確。"
            )

        results.extend(rows)

        if len(rows) < 1000:
            return results

    raise TDXError(
        "TDX 資料超過分頁安全上限。"
    )


# =====================================
# 建立全台售票站路線索引
# =====================================

@st.cache_data(
    ttl=12 * 3600,
    show_spinner=False
)
def build_db(client_id, client_secret):

    token = get_token(
        client_id,
        client_secret
    )

    routes = paged(
        "Route/InterCity",
        token,
        "RouteUID,RouteID,RouteName,Operators"
    )

    operators = {}

    for route in routes:

        uid = route.get("RouteUID")

        op_list = (
            route.get("Operators")
            or [{}]
        )

        operators[uid] = (
            zh(
                op_list[0].get("OperatorName")
            )
            or "未標示業者"
        )

    records = paged(
        "StopOfRoute/InterCity",
        token,
        (
            "RouteUID,RouteID,RouteName,"
            "SubRouteUID,Direction,Stops"
        )
    )

    od = defaultdict(list)
    origins = defaultdict(set)

    for record in records:

        uid = record.get("RouteUID")

        operator = operators.get(
            uid,
            "未標示業者"
        )

        route_id = str(
            record.get("RouteID")
            or zh(record.get("RouteName"))
        )

        route_name = (
            zh(record.get("RouteName"))
            or route_id
        )

        stops = record.get("Stops") or []

        # 只保留已驗證售票站
        valid_stops = []

        for index, stop in enumerate(stops):

            city = CITIES.get(
                stop.get("LocationCityCode")
            )

            name = stop_name(stop)

            method = ticket_type(
                operator,
                uid,
                stop
            )

            if not city or not name:
                continue

            if not method:
                continue

            valid_stops.append({
                "index": index,
                "city": city,
                "name": name,
                "stop": stop,
                "ticket": method
            })

        # 建立可購票的起訖站組合
        for i, origin in enumerate(valid_stops):

            origin_stop = origin["stop"]

            # 2：僅下車
            if origin_stop.get("StopBoarding") == 2:
                continue

            for destination in valid_stops[i + 1:]:

                dest_stop = destination["stop"]

                # 1：僅上車
                if dest_stop.get("StopBoarding") == 1:
                    continue

                if origin["city"] == destination["city"]:
                    continue

                key = (
                    origin["city"],
                    origin["name"],
                    destination["city"],
                    destination["name"]
                )

                od[key].append({
                    "uid": uid,
                    "rid": route_id,
                    "route": route_name,
                    "operator": operator,
                    "origin": origin_stop,
                    "destination": dest_stop,
                    "origin_ticket": origin["ticket"],
                    "destination_ticket": destination["ticket"],
                    "subuid": record.get("SubRouteUID"),
                    "direction": record.get("Direction")
                })

                origins[origin["city"]].add(
                    origin["name"]
                )

    return {
        "od": dict(od),
        "origins": {
            city: sorted(stations)
            for city, stations in origins.items()
        }
    }


# =====================================
# 取得票價與時刻表
# =====================================

@st.cache_data(
    ttl=6 * 3600,
    show_spinner=False
)
def route_detail(
    client_id,
    client_secret,
    route_name
):

    token = get_token(
        client_id,
        client_secret
    )

    name = quote(
        route_name,
        safe=""
    )

    fares = request_json(
        f"{BASE}/RouteFare/InterCity/{name}",
        token,
        {"$format": "JSON"}
    )

    schedules = request_json(
        f"{BASE}/Schedule/InterCity/{name}",
        token,
        {"$format": "JSON"}
    )

    if not isinstance(fares, list):
        raise TDXError("票價資料格式異常。")

    if not isinstance(schedules, list):
        raise TDXError("班表資料格式異常。")

    return fares, schedules


def nodes(record):

    yield record

    for sub in record.get("SubRoutes") or []:

        if isinstance(sub, dict):
            yield sub


# =====================================
# 站間全票價格
# =====================================

def price_for(fares, entry):

    prices = []

    for item in fares:

        if (
            item.get("RouteUID")
            and item["RouteUID"] != entry["uid"]
        ):
            continue

        for node in nodes(item):

            if (
                entry.get("subuid")
                and node.get("SubRouteUID")
                and node["SubRouteUID"]
                != entry["subuid"]
            ):
                continue

            rows = (
                (node.get("ODFares") or [])
                + (node.get("StageFares") or [])
            )

            for row in rows:

                origin = (
                    row.get("OriginStop")
                    or row.get("OriginStage")
                    or {}
                )

                destination = (
                    row.get("DestinationStop")
                    or row.get("DestinationStage")
                    or {}
                )

                if not same_stop(
                    origin,
                    entry["origin"]
                ):
                    continue

                if not same_stop(
                    destination,
                    entry["destination"]
                ):
                    continue

                for fare in row.get("Fares") or []:

                    # 一般全票類別
                    if str(
                        fare.get("FareClass")
                    ) != "1":
                        continue

                    try:

                        price = float(
                            fare["Price"]
                        )

                        if price > 0:
                            prices.append(
                                round(price)
                            )

                    except (
                        TypeError,
                        ValueError,
                        KeyError
                    ):
                        continue

    if not prices:
        return None

    return min(prices)


# =====================================
# 時間處理
# =====================================

def clock(value):

    value = str(value or "")[:5]

    if not re.fullmatch(
        r"(?:[01]\d|2[0-3]):[0-5]\d",
        value
    ):
        return None

    return value


# =====================================
# 查詢班次
# =====================================

def schedule_trips(
    schedules,
    entry,
    weekday
):

    day = DAYS[weekday]

    results = []

    for item in schedules:

        if (
            item.get("RouteUID")
            and item["RouteUID"] != entry["uid"]
        ):
            continue

        for node in nodes(item):

            if (
                entry.get("subuid")
                and node.get("SubRouteUID")
                and node["SubRouteUID"]
                != entry["subuid"]
            ):
                continue

            if (
                entry.get("direction") is not None
                and node.get("Direction") is not None
                and node["Direction"]
                != entry["direction"]
            ):
                continue

            tables = node.get("Timetables") or []

            for table in tables:

                service = (
                    table.get("ServiceDay")
                    or node.get("ServiceDay")
                    or item.get("ServiceDay")
                    or {}
                )

                if service.get(day) != 1:
                    continue

                times = (
                    table.get("StopTimes")
                    or []
                )

                origin_index = next(
                    (
                        i
                        for i, stop in enumerate(times)
                        if same_stop(
                            stop,
                            entry["origin"]
                        )
                    ),
                    None
                )

                if origin_index is None:
                    continue

                dest_index = next(
                    (
                        i
                        for i, stop in enumerate(times)
                        if (
                            i > origin_index
                            and same_stop(
                                stop,
                                entry["destination"]
                            )
                        )
                    ),
                    None
                )

                if dest_index is None:
                    continue

                origin_stop = times[origin_index]
                dest_stop = times[dest_index]

                dep = clock(
                    origin_stop.get("DepartureTime")
                    or origin_stop.get("ArrivalTime")
                )

                arr = clock(
                    dest_stop.get("ArrivalTime")
                    or dest_stop.get("DepartureTime")
                )

                if not dep:
                    continue

                results.append({
                    "dep": dep,
                    "arr": arr
                })

    return results


# =====================================
# 客運比價主函式
# =====================================

def query_trips(
    client_id,
    client_secret,
    db,
    origin_city,
    origin,
    destination_city,
    destination,
    weekday
):

    key = (
        origin_city,
        origin,
        destination_city,
        destination
    )

    entries = db["od"].get(
        key,
        []
    )

    results = []
    errors = []
    seen = set()

    for entry in entries:

        identity = (
            entry["uid"],
            entry.get("subuid"),
            entry.get("direction"),
            stop_uid(entry["origin"]),
            stop_uid(entry["destination"])
        )

        if identity in seen:
            continue

        seen.add(identity)

        try:

            fares, schedules = route_detail(
                client_id,
                client_secret,
                entry["route"]
            )

        except TDXError as exc:

            errors.append(str(exc))
            continue

        price = price_for(
            fares,
            entry
        )

        if price is None:
            continue

        trips = schedule_trips(
            schedules,
            entry,
            weekday
        )

        for trip in trips:

            results.append({
                "co": entry["operator"],
                "id": entry["route"],
                "o": origin,
                "d": destination,
                "dep": trip["dep"],
                "arr": trip["arr"],
                "price": price,
                "ticket": entry["origin_ticket"],
                "url": operator_url(
                    entry["operator"]
                )
            })

    return results, errors
