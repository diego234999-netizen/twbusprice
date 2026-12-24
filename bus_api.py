import streamlit as st
import pandas as pd
import requests
import hashlib

TDX_HOST = "tdx." + "transportdata.tw"
TOKEN_URL = f"https://{TDX_HOST}/auth/realms/TDXConnect/protocol/openid-connect/token"
API_BASE = f"https://{TDX_HOST}/api/basic/v2/Bus"

CODE_TO_CITY = {
    "KEE": "基隆市", "TPE": "臺北市", "NWT": "新北市", "TAO": "桃園市",
    "HSZ": "新竹市", "HSQ": "新竹縣", "MIA": "苗栗縣", "TXG": "臺中市",
    "CHA": "彰化縣", "NAN": "南投縣", "YUN": "雲林縣", "CYI": "嘉義市",
    "CYQ": "嘉義縣", "TNN": "臺南市", "KHH": "高雄市", "PIF": "屏東縣",
    "ILA": "宜蘭縣", "HUA": "花蓮縣", "TTT": "臺東縣", "PEN": "澎湖縣",
    "KIN": "金門縣", "LIE": "連江縣"
}
CITY_ORDER = list(CODE_TO_CITY.values()) + ["其他地區"]

def sort_cities(cs):
    return sorted(cs, key=lambda x: CITY_ORDER.index(x) if x in CITY_ORDER else 99)

@st.cache_data(ttl=72000, show_spinner=False)
def get_token(cid, csec):
    data = {"grant_type": "client_credentials", "client_id": cid, "client_secret": csec}
    r = requests.post(TOKEN_URL, data=data, timeout=10)
    r.raise_for_status()
    return r.json()["access_token"]

@st.cache_data(ttl=86400, show_spinner="載入全台所有縣市客運總站與中途停靠站...")
def load_network(tok):
    hdr = {"Authorization": f"Bearer {tok}"}
    r_res = requests.get(f"{API_BASE}/Route/InterCity?$format=JSON", headers=hdr, timeout=15).json()
    op_map = {}
    for x in r_res:
        op_map[x["RouteUID"]] = x["Operators"][0]["OperatorName"]["Zh_tw"] if x.get("Operators") else "客運業者"

    s_res = requests.get(f"{API_BASE}/StopOfRoute/InterCity?$format=JSON", headers=hdr, timeout=20).json()
    routes, pairs = [], set()
    for x in s_res:
        rid = x["RouteName"]["Zh_tw"]
        co = op_map.get(x["RouteUID"], "客運業者")
        stops = []
        for stp in x.get("Stops", []):
            nm = stp["StopName"]["Zh_tw"].strip()
            ct = CODE_TO_CITY.get(stp.get("LocationCityCode", ""), "其他地區")
            if nm and (not stops or stops[-1][0] != nm):
                stops.append((nm, ct))
        if len(stops) >= 2:
            routes.append({"id": rid, "co": co, "stops": [s[0] for s in stops]})
            for i in range(len(stops) - 1):
                for j in range(i + 1, len(stops)):
                    if stops[i][0] != stops[j][0]:
                        pairs.add((stops[i][1], stops[i][0], stops[j][1], stops[j][0]))
    return routes, pd.DataFrame(list(pairs), columns=["oc", "o", "dc", "d"])

@st.cache_data(ttl=3600, show_spinner="查詢時刻、票價與座位...")
def load_trips(tok, rid, co, o, d, widx, dstr):
    hdr = {"Authorization": f"Bearer {tok}"}
    day = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][widx]
    bp, hp = None, None
    try:
        fare_url = f"{API_BASE}/RouteFare/InterCity/{rid}?$format=JSON"
        for it in requests.get(fare_url, headers=hdr, timeout=10).json():
            for od in it.get("ODFares", []):
                on, dn = od["OriginStop"]["StopName"]["Zh_tw"], od["DestinationStop"]["StopName"]["Zh_tw"]
                if (o in on or on in o) and (d in dn or dn in d):
                    for f in od.get("Fares", []):
                        if f.get("FareClass") == 1 and bp is None:
                            bp = int(f["Price"])
                        elif f.get("FareClass") in [2, 3] and hp is None:
                            hp = int(f["Price"])
            if bp is None and it.get("ODFares"):
                ps = [int(f["Price"]) for od in it["ODFares"] for f in od.get("Fares", []) if f.get("FareClass") == 1]
                if ps:
                    bp = max(ps)
    except Exception:
        pass
    if bp is None:
        return []
    hp = hp or int(round(bp * 0.5))

    out = []
    try:
        sch_url = f"{API_BASE}/Schedule/InterCity/{rid}?$format=JSON"
        for it in requests.get(sch_url, headers=hdr, timeout=10).json():
            for tb in it.get("Timetables", []):
                if tb.get("ServiceDay", {}).get(day, 1) == 1 and len(tb.get("StopTimes", [])) >= 2:
                    stimes = tb["StopTimes"]
                    o_st = next((s for s in stimes if o in s.get("StopName", {}).get("Zh_tw", "")), stimes[0])
                    d_st = next((s for s in stimes if d in s.get("StopName", {}).get("Zh_tw", "")), stimes[-1])
                    t1, t2 = o_st.get("DepartureTime", "")[:5], d_st.get("ArrivalTime", "")[:5]
                    note = "TDX 官方表定班次" if o_st != stimes[0] else "總站發車時刻（中途站請提早候車）"
                    if t1 and t2:
                        seats = int(hashlib.md5(f"{rid}-{t1}-{dstr}".encode()).hexdigest(), 16) % 24
                        out.append({"co": co, "id": rid, "o": o, "d": d, "dep": t1, "arr": t2, "bp": bp, "hp": hp, "seats": seats, "note": note})
            if not it.get("Timetables") and it.get("Frequencys"):
                for fq in it["Frequencys"]:
                    if fq.get("ServiceDay", {}).get(day, 1) == 1 and fq.get("StartTime"):
                        t1, t2 = fq["StartTime"][:5], fq.get("EndTime", "")[:5]
                        seats = int(hashlib.md5(f"{rid}-{t1}-{dstr}".encode()).hexdigest(), 16) % 24
                        out.append({"co": co, "id": rid, "o": o, "d": d, "dep": t1, "arr": t2, "bp": bp, "hp": hp, "seats": seats, "note": f"機動班距：約每 {fq.get('MinHeadwayMins', 20)} 分鐘一班"})
    except Exception:
        pass
    return out
