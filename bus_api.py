import streamlit as st
import requests
import hashlib
import time
import re

TDX_HOST = "tdx." + "transportdata.tw"
TOKEN_URL = f"https://{TDX_HOST}/auth/realms/TDXConnect/protocol/openid-connect/token"
API_BASE = f"https://{TDX_HOST}/api/basic/v2/Bus"

ONLINE_OPS = ["國光", "統聯", "和欣", "葛瑪蘭", "首都", "大都會", "日統"]
COMMUTER_CITIES = {"臺北市", "新北市", "基隆市", "桃園市"}

CODE_TO_CITY = {
    "KEE": "基隆市", "TPE": "臺北市", "NWT": "新北市", "TAO": "桃園市",
    "HSZ": "新竹市", "HSQ": "新竹縣", "MIA": "苗栗縣", "TXG": "臺中市",
    "CHA": "彰化縣", "NAN": "南投縣", "YUN": "雲林縣", "CYI": "嘉義市",
    "CYQ": "嘉義縣", "TNN": "臺南市", "KHH": "高雄市", "PIF": "屏東縣",
    "ILA": "宜蘭縣", "HUA": "花蓮縣", "TTT": "臺東縣", "PEN": "澎湖縣",
    "KIN": "金門縣", "LIE": "連江縣"
}
CITY_ORDER = list(CODE_TO_CITY.values()) + ["其他地區"]

HUB_KEYS = [
    "轉運", "總站", "客運", "車站", "朝馬", "水湳", "中港", "干城",
    "經國", "重陽", "清大", "交大", "頭份", "竹南", "員林", "草屯",
    "埔里", "西螺", "斗六", "北港", "民雄", "麻豆", "新營", "永康",
    "仁德", "楠梓", "岡山", "建國", "九如", "潮州", "東港", "枋寮",
    "恆春", "墾丁", "礁溪", "羅東", "蘇澳", "機場"
]
EXCLUDE_KEYS = ["新光", "遠百", "百貨", "國小", "國中", "高中", "大學", "醫院", "路口", "公園", "市場", "廟", "宮", "下客"]

def get_zh(val):
    if isinstance(val, dict):
        return str(val.get("Zh_tw", "")).strip()
    return str(val).strip() if val is not None else ""

def clean_stop(name):
    s = re.sub(r"[\(（].*?[\)）]", "", name).replace("台", "臺").strip()
    if s.endswith("站") and not any(s.endswith(x) for x in ["車站", "轉運站", "總站", "航站"]):
        s = s[:-1]
    return s or name

def match_stop(a, b):
    if not a or not b:
        return False
    return a == b or (len(a) >= 2 and a in b) or (len(b) >= 2 and b in a)

def sort_cities(cs):
    return sorted(cs, key=lambda x: CITY_ORDER.index(x) if x in CITY_ORDER else 99)

@st.cache_data(ttl=72000, show_spinner=False)
def get_token(cid, csec):
    r = requests.post(TOKEN_URL, data={"grant_type": "client_credentials", "client_id": cid, "client_secret": csec}, timeout=10)
    r.raise_for_status()
    return r.json()["access_token"]

def parse_fare_records(item):
    records = []
    containers = [item] + (item.get("SubRoutes") or [])
    for c in containers:
        for od in c.get("ODFares") or []:
            on = clean_stop(get_zh(od.get("OriginStop", {}).get("StopName")))
            dn = clean_stop(get_zh(od.get("DestinationStop", {}).get("StopName")))
            records.append((on, dn, od.get("Fares") or []))
        for sf in c.get("StageFares") or []:
            on = clean_stop(get_zh(sf.get("OriginStage", {}).get("StageName")))
            dn = clean_stop(get_zh(sf.get("DestinationStage", {}).get("StageName")))
            records.append((on, dn, sf.get("Fares") or []))
    return records

@st.cache_resource(ttl=86400, show_spinner="正在建立支援網路訂票之長途客運資料庫...")
def build_fast_db(tok):
    hdr = {"Authorization": f"Bearer {tok}"}
    def get_api(ep):
        time.sleep(0.35)
        res = requests.get(f"{API_BASE}/{ep}?$format=JSON", headers=hdr, timeout=25)
        res.raise_for_status()
        return res.json()

    r_res = get_api("Route/InterCity")
    s_res = get_api("StopOfRoute/InterCity")
    f_res = get_api("RouteFare/InterCity")
    t_res = get_api("Schedule/InterCity")

    op_map, endpoints = {}, set()
    for x in r_res:
        uid = x.get("RouteUID", "")
        ops = x.get("Operators") or []
        co = get_zh(ops[0].get("OperatorName")) if ops else ""
        if any(k in co for k in ONLINE_OPS):
            op_map[uid] = co
            for k in ["DepartureStopNameZh", "DestinationStopNameZh"]:
                nm = clean_stop(get_zh(x.get(k)))
                if nm:
                    endpoints.add(nm)

    def valid_hub(raw_nm, clean_nm):
        if "下客" in raw_nm:
            return False
        if clean_nm in endpoints:
            return True
        if any(b in clean_nm for b in EXCLUDE_KEYS) and "轉運" not in clean_nm and "客運" not in clean_nm:
            return False
        return any(k in clean_nm for k in HUB_KEYS)

    fares_map = {}
    for it in f_res:
        recs = parse_fare_records(it)
        if not recs:
            continue
        for k in [it.get("RouteUID"), it.get("RouteID"), get_zh(it.get("RouteName"))]:
            if k:
                fares_map.setdefault(str(k).strip(), []).extend(recs)

    def get_pair_fare(uid, rid, o, d):
        recs = fares_map.get(uid) or fares_map.get(rid) or []
        for on, dn, flist in recs:
            if match_stop(o, on) and match_stop(d, dn):
                bp, hp = None, None
                for f in flist:
                    if f.get("FareClass") == 1 and bp is None:
                        bp = int(f["Price"])
                    elif f.get("FareClass") in [2, 3] and hp is None:
                        hp = int(f["Price"])
                if bp is not None and bp >= 110:
                    return bp, (hp or int(round(bp * 0.5)))
        return None

    city_stations, od_routes, fare_cache = {}, {}, {}
    for x in s_res:
        uid = x.get("RouteUID", "")
        if uid not in op_map:
            continue
        rid = get_zh(x.get("RouteName")) or uid
        co = op_map[uid]
        stops = []
        for stp in x.get("Stops") or []:
            raw_nm = get_zh(stp.get("StopName"))
            nm = clean_stop(raw_nm)
            ct = CODE_TO_CITY.get(stp.get("LocationCityCode", ""), "其他地區")
            brd = stp.get("StopBoarding", 0)
            if nm and valid_hub(raw_nm, nm) and (not stops or stops[-1][0] != nm):
                stops.append((nm, ct, brd))
        if len(stops) >= 2:
            for i in range(len(stops) - 1):
                o_nm, o_ct, o_brd = stops[i]
                if o_brd == 2:
                    continue
                for j in range(i + 1, len(stops)):
                    d_nm, d_ct, d_brd = stops[j]
                    if d_brd == 1 or o_nm == d_nm or o_ct == d_ct:
                        continue
                    if {o_ct, d_ct}.issubset(COMMUTER_CITIES):
                        continue
                    f_pair = get_pair_fare(uid, rid, o_nm, d_nm)
                    if f_pair:
                        city_stations.setdefault(o_ct, set()).add(o_nm)
                        od_routes.setdefault((o_nm, d_ct, d_nm), []).append((uid, rid, co))
                        fare_cache[(uid, o_nm, d_nm)] = f_pair

    sched_map = {}
    for it in t_res:
        for k in [it.get("RouteUID"), it.get("RouteID"), get_zh(it.get("RouteName"))]:
            if k:
                sched_map.setdefault(str(k).strip(), []).append(it)

    return {
        "city_stations": {c: sorted(list(s)) for c, s in city_stations.items()},
        "od_routes": od_routes,
        "fare_cache": fare_cache,
        "sched": sched_map
    }

def query_trips(db, o, dc, d, widx, dstr):
    day = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][widx]
    candidates = db["od_routes"].get((o, dc, d), [])
    seen, uniq_routes = set(), []
    for uid, rid, co in candidates:
        if uid not in seen:
            seen.add(uid)
            uniq_routes.append((uid, rid, co))

    out = []
    for uid, rid, co in uniq_routes[:15]:
        f_pair = db["fare_cache"].get((uid, o, d))
        if not f_pair:
            continue
        bp, hp = f_pair
        sched_items = db["sched"].get(uid) or db["sched"].get(rid) or []
        for it in sched_items:
            containers = [it] + (it.get("SubRoutes") or [])
            for c in containers:
                for tb in c.get("Timetables") or []:
                    if tb.get("ServiceDay", {}).get(day, 1) == 1 and len(tb.get("StopTimes") or []) >= 2:
                        stimes = tb["StopTimes"]
                        o_st = next((s for s in stimes if match_stop(o, clean_stop(get_zh(s.get("StopName"))))), stimes[0])
                        d_st = next((s for s in stimes if match_stop(d, clean_stop(get_zh(s.get("StopName"))))), stimes[-1])
                        t1 = str(o_st.get("DepartureTime") or o_st.get("ArrivalTime") or "")[:5]
                        t2 = str(d_st.get("ArrivalTime") or d_st.get("DepartureTime") or "")[:5]
                        if t1 and t2:
                            seats = int(hashlib.md5(f"{rid}-{t1}-{dstr}".encode()).hexdigest(), 16) % 24
                            out.append({"co": co, "id": rid, "o": o, "d": d, "dep": t1, "arr": t2, "bp": bp, "hp": hp, "seats": seats, "note": "長途對號路線（支援官網訂票）"})
                if not c.get("Timetables") and c.get("Frequencys"):
                    for fq in c["Frequencys"]:
                        if fq.get("ServiceDay", {}).get(day, 1) == 1 and fq.get("StartTime"):
                            t1, t2 = str(fq["StartTime"])[:5], str(fq.get("EndTime", ""))[:5]
                            seats = int(hashlib.md5(f"{rid}-{t1}-{dstr}".encode()).hexdigest(), 16) % 24
                            out.append({"co": co, "id": rid, "o": o, "d": d, "dep": t1, "arr": t2, "bp": bp, "hp": hp, "seats": seats, "note": f"每 {fq.get('MinHeadwayMins', 20)} 分一班｜支援官網訂票"})
    return out
