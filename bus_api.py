import re
import time
from collections import defaultdict
from urllib.parse import quote

import requests
import streamlit as st

BASE = "https://tdx.transportdata.tw/api/basic/v2/Bus"

TOKEN_URL = (
    "https://tdx.transportdata.tw/auth/realms/"
    "TDXConnect/protocol/openid-connect/token"
)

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
    "Monday", "Tuesday", "Wednesday",
    "Thursday", "Friday", "Saturday", "Sunday"
]


class TDXError(RuntimeError):
    pass


def zh(value):
    if isinstance(value, dict):
        return str(
            value.get("Zh_tw") or value.get("En") or ""
        ).strip()
    return str(value or "").strip()


def norm(value):
    return re.sub(
        r"\s+", "",
        zh(value).replace("台", "臺")
    )


def stop_name(obj):
    if not isinstance(obj, dict):
        return norm(obj)
    return norm(
        obj.get("StopName") or obj.get("StageName")
    )


def stop_key(obj):
    if not isinstance(obj, dict):
        return ""
    return str(
        obj.get("StopUID") or obj.get("StopID") or ""
    )


def same_stop(a, b):
    ak, bk = stop_key(a), stop_key(b)

    if ak and bk:
        return ak == bk

    return bool(
        stop_name(a) and stop_name(a) == stop_name(b)
    )


def request_json(
    url, token=None, params=None,
    method="GET", data=None
):
    headers = (
        {"Authorization": f"Bearer {token}"}
        if token else {}
    )

    for attempt in range(3):
        try:
            if method == "POST":
                r = requests.post(
                    url, data=data, timeout=20
                )
            else:
                r = requests.get(
                    url,
                    headers=headers,
                    params=params,
                    timeout=30
                )

            if r.status_code in (
                429, 500, 502, 503, 504
            ) and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue

            if r.status_code == 429:
                raise TDXError(
                    "TDX API 已達流量限制，請稍後重試。"
                )

            r.raise_for_status()
            result = r.json()

            if not isinstance(result, (list, dict)):
                raise TDXError("TDX 回傳格式異常。")

            return result

        except (
            requests.RequestException, ValueError
        ) as exc:
            if attempt == 2:
                raise TDXError(
                    f"TDX 連線失敗：{exc}"
                ) from exc

            time.sleep(attempt + 1)

    raise TDXError("TDX 暫時無法使用。")


@st.cache_data(ttl=300, show_spinner=False)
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

    if "access_token" not in data:
        raise TDXError(
            "TDX 未回傳 Access Token。"
        )

    return data["access_token"]


def paged(endpoint, token, select=None):
    all_rows = []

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
                "TDX 清單格式不符預期。"
            )

        all_rows.extend(rows)

        if len(rows) < 1000:
            return all_rows

    raise TDXError(
        "TDX 資料超過安全分頁上限。"
    )


@st.cache_data(
    ttl=12 * 3600,
    show_spinner=False
)
def build_db(client_id, client_secret):
    token = get_token(
        client_id, client_secret
    )

    routes = paged(
        "Route/InterCity",
        token,
        "RouteUID,RouteID,RouteName,Operators"
    )

    operator = {}

    for r in routes:
        ops = r.get("Operators") or [{}]
        operator[r.get("RouteUID")] = (
            zh(ops[0].get("OperatorName"))
            or "未標示業者"
        )

    records = paged(
        "StopOfRoute/InterCity",
        token,
        "RouteUID,RouteID,RouteName,"
        "SubRouteUID,Direction,Stops"
    )

    od = defaultdict(list)
    origin_stations = defaultdict(set)

    for rec in records:
        uid = rec.get("RouteUID")

        rid = (
            rec.get("RouteID")
            or zh(rec.get("RouteName"))
        )

        route_name = (
            zh(rec.get("RouteName"))
            or str(rid)
        )

        stops = rec.get("Stops") or []

        for i, a in enumerate(stops):
            oc = CITIES.get(
                a.get("LocationCityCode")
            )
            an = stop_name(a)

            if (
                not oc
                or not an
                or a.get("StopBoarding") == 2
            ):
                continue

            for b in stops[i + 1:]:
                dc = CITIES.get(
                    b.get("LocationCityCode")
                )
                bn = stop_name(b)

                if (
                    not dc
                    or not bn
                    or oc == dc
                    or (
                        a.get("StopUID")
                        and a.get("StopUID")
                        == b.get("StopUID")
                    )
                    or b.get("StopBoarding") == 1
                ):
                    continue

                key = (oc, an, dc, bn)

                od[key].append({
                    "uid": uid,
                    "rid": str(rid),
                    "route": route_name,
                    "operator": operator.get(
                        uid, "未標示業者"
                    ),
                    "origin": a,
                    "destination": b,
                    "subuid": rec.get("SubRouteUID"),
                    "direction": rec.get("Direction")
                })

                origin_stations[oc].add(an)

    return {
        "od": dict(od),
        "origins": {
            k: sorted(v)
            for k, v in origin_stations.items()
        }
    }


@st.cache_data(
    ttl=6 * 3600,
    show_spinner=False
)
def route_detail(
    client_id, client_secret,
    rid, route_name
):
    token = get_token(
        client_id, client_secret
    )

    name = quote(route_name, safe="")

    fare = request_json(
        f"{BASE}/RouteFare/InterCity/{name}",
        token,
        {"$format": "JSON"}
    )

    schedule = request_json(
        f"{BASE}/Schedule/InterCity/{name}",
        token,
        {"$format": "JSON"}
    )

    if (
        not isinstance(fare, list)
        or not isinstance(schedule, list)
    ):
        raise TDXError(
            "票價或班表格式異常。"
        )

    return fare, schedule


def nodes(record):
    yield record

    for sub in record.get("SubRoutes") or []:
        if isinstance(sub, dict):
            yield sub


def price_for(fares, entry):
    candidates = []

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

                dest = (
                    row.get("DestinationStop")
                    or row.get("DestinationStage")
                    or {}
                )

                if not (
                    same_stop(
                        origin, entry["origin"]
                    )
                    and same_stop(
                        dest, entry["destination"]
                    )
                ):
                    continue

                for f in row.get("Fares") or []:
                    if str(
                        f.get("FareClass")
                    ) != "1":
                        continue

                    try:
                        price = float(f["Price"])

                        if price > 0:
                            candidates.append(
                                round(price)
                            )

                    except (
                        TypeError,
                        ValueError,
                        KeyError
                    ):
                        pass

    return (
        min(candidates)
        if candidates else None
    )


def clock(value):
    s = str(value or "")[:5]

    if not re.fullmatch(
        r"(?:[01]\d|2[0-3]):[0-5]\d",
        s
    ):
        return None

    return s


def schedule_trips(
    schedules, entry, weekday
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

            for table in (
                node.get("Timetables") or []
            ):
                service = (
                    table.get("ServiceDay")
                    or node.get("ServiceDay")
                    or item.get("ServiceDay")
                    or {}
                )

                if service.get(day) != 1:
                    continue

                times = (
                    table.get("StopTimes") or []
                )

                oi = next(
                    (
                        i for i, s
                        in enumerate(times)
                        if same_stop(
                            s, entry["origin"]
                        )
                    ),
                    None
                )

                di = next(
                    (
                        i for i, s
                        in enumerate(times)
                        if (
                            oi is not None
                            and i > oi
                            and same_stop(
                                s,
                                entry["destination"]
                            )
                        )
                    ),
                    None
                )

                if oi is None or di is None:
                    continue

                dep = clock(
                    times[oi].get("DepartureTime")
                    or times[oi].get("ArrivalTime")
                )

                arr = clock(
                    times[di].get("ArrivalTime")
                    or times[di].get("DepartureTime")
                )

                if dep:
                    results.append({
                        "dep": dep,
                        "arr": arr
                    })

    return results


def query_trips(
    client_id, client_secret,
    db, origin_city, origin,
    dest_city, dest, weekday
):
    entries = db["od"].get(
        (
            origin_city,
            origin,
            dest_city,
            dest
        ),
        []
    )

    seen = set()
    output = []
    errors = []

    for entry in entries:
        identity = (
            entry["uid"],
            entry.get("subuid"),
            entry.get("direction"),
            stop_key(entry["origin"]) or origin,
            stop_key(entry["destination"]) or dest
        )

        if identity in seen:
            continue

        seen.add(identity)

        try:
            fares, schedules = route_detail(
                client_id,
                client_secret,
                entry["rid"],
                entry["route"]
            )

        except TDXError as exc:
            errors.append(str(exc))
            continue

        price = price_for(
            fares, entry
        )

        if price is None:
            continue

        trips = schedule_trips(
            schedules,
            entry,
            weekday
        )

        for t in trips:
            output.append({
                "co": entry["operator"],
                "id": entry["route"],
                "o": origin,
                "d": dest,
                "dep": t["dep"],
                "arr": t["arr"],
                "price": price
            })

    return output, errors
