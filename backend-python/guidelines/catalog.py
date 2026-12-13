import json
import re
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = "https://apicr.minzdrav.gov.ru/api.ashx"
VERSION_ID = re.compile(r"\d{1,6}_\d{1,3}\Z")
ICD = re.compile(r"I\d{2}(?:\.\d{1,2})?\Z")


def adult_group(value):
    value = " ".join((value or "").casefold().replace("ё", "е").split())
    adult = bool(re.search(r"\bвзросл\w*\b|\badults?\b|\b18\s*\+", value))
    child = bool(re.search(r"\bдет\w*\b|\bребен\w*\b|\bподрост\w*\b|\bchildren\b", value))
    return ("mixed" if child else "adult") if adult else ("child" if child else "unknown")


def fetch(url, maximum=100 * 1024 * 1024, *, payload=None):
    def check(value):
        parts = urlsplit(value)
        if (
            parts.scheme != "https"
            or parts.hostname != "apicr.minzdrav.gov.ru"
            or parts.username
            or parts.password
            or parts.port not in (None, 443)
        ):
            raise ValueError("Неразрешённый адрес источника")

    class Redirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            check(newurl)
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    check(url)
    headers = {"User-Agent": "MedAudit/1.0", "Accept": "application/json, application/pdf"}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    with build_opener(Redirect()).open(Request(url, data=data, headers=headers), timeout=40) as response:
        body = response.read(maximum + 1)
    if len(body) > maximum:
        raise ValueError("Превышен размер ответа источника")
    return body


def entry(row):
    if not isinstance(row, dict) or not VERSION_ID.fullmatch(str(row.get("CodeVersion", ""))):
        raise ValueError("Каталог: отсутствует корректный CodeVersion")
    if not isinstance(row.get("Name"), str) or not row["Name"].strip():
        raise ValueError("Каталог: отсутствует название")
    if row.get("AgeCategory") not in (1, 2, 3) or not isinstance(row.get("Mkbs"), list):
        raise ValueError("Каталог: неизвестная структура возраста или МКБ")
    if type(row.get("Status")) is not int or type(row.get("ApplyStatusCalculated")) is not int:
        raise ValueError("Каталог: отсутствует статус источника")
    codes = set()
    for code in row["Mkbs"]:
        value = code.get("MkbCode") if isinstance(code, dict) else None
        if not isinstance(value, str):
            raise TypeError("Каталог: некорректная запись МКБ")
        if ICD.fullmatch(value):
            codes.add(value)
        elif re.fullmatch(r"I\d{2}[-–]I\d{2}", value):
            low, high = re.findall(r"I(\d{2})", value)
            if int(low) > int(high):
                raise ValueError("Каталог: некорректный диапазон МКБ")
            codes.update(f"I{number:02}" for number in range(int(low), int(high) + 1))
    eligible = (
        row["Status"] == 0
        and row["ApplyStatusCalculated"] == 1
        and row["AgeCategory"] in (1, 3)
        and bool(codes)
    )
    return {
        "source_id": row["CodeVersion"],
        "title": row["Name"].strip(),
        "icd_codes": sorted(codes),
        "age_group": {1: "Взрослые", 2: "Дети", 3: "Взрослые, дети"}[row["AgeCategory"]],
        "approval_year": None,
        "eligible": eligible,
        "official_metadata": row,
    }


def fetch_catalog(request=fetch, page_size=100):
    records, total, page = {}, None, 1
    while True:
        payload = {
            "filters": [
                {
                    "fieldName": "status",
                    "filterType": 1,
                    "filterValueType": 2,
                    "value1": 0,
                    "value2": "",
                    "values": [],
                }
            ],
            "sortOption": {"fieldName": "codeversion", "sortType": 1},
            "pageSize": page_size,
            "currentPage": page,
            "useANDoperator": True,
            "columns": [],
        }
        body = json.loads(request(API + "?op=GetJsonClinrecsFilterV2", 20 * 1024 * 1024, payload=payload))
        if (
            not isinstance(body, dict)
            or body.get("Erorrs")
            or body.get("Errors")
            or type(body.get("TotalRecords")) is not int
            or body["TotalRecords"] < 1
            or not isinstance(body.get("Data"), list)
            or body.get("CurrentPage") != page
        ):
            raise ValueError("Некорректный ответ каталога Минздрава")
        if total is None:
            total = body["TotalRecords"]
        if total != body["TotalRecords"] or not body["Data"]:
            raise ValueError("Каталог изменился или получен не полностью. Повторите синхронизацию")
        for raw in body["Data"]:
            item = entry(raw)
            if item["source_id"] in records:
                raise ValueError("Повтор редакции между страницами каталога")
            records[item["source_id"]] = item
        if len(records) == total:
            return list(records.values())
        page += 1
        if len(records) > total or page > 100:
            raise ValueError("Превышен лимит или нарушена пагинация каталога")
