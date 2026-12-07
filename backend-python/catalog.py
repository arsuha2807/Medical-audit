import re

DRUGS = {
    "Ацетилсалициловая кислота": ("antiplatelet", ["аспирин", "аск", "сановаск", "ацекардол", "кардиомагнил", "аспикор", "aspirin", "acetylsalicylic acid"]),
    "Клопидогрел": ("antiplatelet", ["плавикс", "зилт", "атикард", "clopidogrel"]),
    "Тикагрелор": ("antiplatelet", ["брилинта", "ticagrelor"]),
    "Прасугрел": ("antiplatelet", ["эфиент", "prasugrel"]),
    "Аторвастатин": ("statin", ["липримар", "аторис", "atorvastatin"]),
    "Розувастатин": ("statin", ["крестор", "мертенил", "rosuvastatin"]),
    "Симвастатин": ("statin", ["simvastatin"]),
    "Метопролол": ("beta_blocker", ["беталок", "эгилок", "metoprolol"]),
    "Бисопролол": ("beta_blocker", ["конкор", "bisoprolol"]),
    "Карведилол": ("beta_blocker", ["дилатренд", "carvedilol"]),
    "Лизиноприл": ("acei_arb", ["диротон", "lisinopril"]),
    "Валсартан": ("acei_arb", ["диован", "валз", "valsartan"]),
    "Зофеноприл": ("acei_arb", ["зокардис", "zofenopril"]),
    "Периндоприл": ("acei_arb", ["престариум"]),
    "Рамиприл": ("acei_arb", ["тритаце"]),
    "Эналаприл": ("acei_arb", ["энап"]),
    "Лозартан": ("acei_arb", ["лозап"]),
    "Спиронолактон": ("aldosterone_antagonist", ["верошпирон", "spironolactone"]),
    "Эплеренон": ("aldosterone_antagonist", ["инспра", "eplerenone"]),
    "Фуросемид": ("diuretic", ["лазикс"]),
    "Торасемид": ("diuretic", ["диувер"]),
    "Индапамид": ("diuretic", ["арифон"]),
    "Гидрохлоротиазид": ("diuretic", ["гипотиазид"]),
    "Омепразол": ("proton_pump_inhibitor", ["омез", "ультоп", "omeprazole"]),
    "Пантопразол": ("proton_pump_inhibitor", ["контролок", "pantoprazole"]),
    "Морфин": ("analgesic", ["morphine"]),
    "Промедол": ("analgesic", []),
    "Нитроглицерин": ("nitrate", ["nitroglycerin"]),
    "Изосорбида динитрат": ("nitrate", ["нитросорбид"]),
    "Варфарин": ("anticoagulant", ["warfarin"]),
    "Апиксабан": ("anticoagulant", ["эликвис", "apixaban"]),
    "Ривароксабан": ("anticoagulant", ["ксарелто", "rivaroxaban"]),
    "Дабигатран": ("anticoagulant", ["прадакса", "dabigatran"]),
    "Эноксапарин": ("anticoagulant", ["клексан"]),
    "Гепарин": ("anticoagulant", ["heparin"]),
    "Алтеплаза": ("thrombolytic", []),
    "Стрептокиназа": ("thrombolytic", []),
    "Тенектеплаза": ("thrombolytic", []),
    "Дапаглифлозин": ("sglt2_inhibitor", ["форсига", "dapagliflozin"]),
    "Эмпаглифлозин": ("sglt2_inhibitor", ["джардинс", "empagliflozin"]),
    "Метформин": ("biguanide", ["глюкофаж", "сиофор", "metformin"]),
    "Амлодипин": ("ccb", ["норваск"]),
    "Верапамил": ("ccb", []),
    "Дилтиазем": ("ccb", []),
    "Инсулин": ("insulin", ["инсулин аспарт", "инсулин гларгин"]),
    "Ситаглиптин": ("gliptin", ["янувия"]),
    "Глибенкламид": ("sulfonylurea", ["манинил"]),
    "Моксонидин": ("imidasoline", ["физиотенз"]),
    "Колхицин": ("antiinflammatory", ["колхамин"]),
    "Кислород": ("supportive", ["оксигенотерапия"]),
    "Натрия хлорид": ("supportive", []),
}
PROCEDURES = {
    "ЭхоКГ": ["эхокардиография", "узи сердца"],
    "КАГ": ["коронароангиография", "коронарная ангиография"],
    "Холтер": ["хмон", "суточное мониторирование экг", "холтеровское мониторирование"],
    "Рентген ОГК": ["рентген легких", "флюорография", "рентгенография органов грудной клетки"],
    "КТ": ["компьютерная томография", "мскт"],
    "МРТ": ["магнитно-резонансная томография"],
    "ЭГДС": ["гастроскопия", "фгдс", "фиброгастродуоденоскопия"],
}
LABS = {
    "Калий (K+)": ["калий", "k+"],
    "Креатинин": ["креатинин"],
    "ЛПНП": ["лпнп", "лпнп (холестерин)", "хс лнп", "ldl"],
    "МНО": ["мно", "inr"],
    "HbA1c": ["hba1c", "гликированный гемоглобин"],
    "ФВ ЛЖ": ["фв лж", "фракция выброса", "lvef"],
}
def normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value.casefold().replace("ё", "е").strip())

def aliases(entries):
    return {normalize(alias): canonical for canonical, names in entries.items()
            for alias in [canonical, *names]}

DRUG_ALIASES = aliases({name: item[1] for name, item in DRUGS.items()})
PROCEDURE_ALIASES = aliases(PROCEDURES)
LAB_ALIASES = aliases(LABS)

def canonical_name(name: str) -> str:
    key = normalize(name)
    return DRUG_ALIASES.get(key, PROCEDURE_ALIASES.get(key, LAB_ALIASES.get(key, name.strip())))

def alias_pattern(entries):
    return re.compile(r"(?<!\w)(?:" + "|".join(
        re.escape(alias) for alias in sorted(entries, key=len, reverse=True)
    ) + r")(?!\w)", re.IGNORECASE)
