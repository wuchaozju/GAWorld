"""城市文化档案 —— 当地人怎么相处、怎么做事。

:mod:`gaworld.city.region` 回答的是「这个地方长什么样」（地形、气候、吃什么、
怎么出门）；:mod:`gaworld.city.locale` 回答的是「这里的人叫什么」（姓氏、居住形态、
户籍层级）。这一层回答的是剩下的那个问题：**同一片土地上的人是怎么过日子的**。

它和前两层的区别不是措辞，而是**能不能改变行为**：

* 温州人和潮汕人做生意的规矩不一样；日本家庭和欧美家庭的同住结构不一样；
  德国人把守时看得比多数中国人重，新加坡人见面先问「工作忙不忙」，
  伊斯兰社区有斋戒和作息禁忌。这些不是背景知识，是**约束**：
  它们决定一户人家是三代同堂还是各过各的，决定下班后是加班还是去居酒屋，
  决定节庆那天街上发生什么，也决定一个居民在别人面前怎么说话。

因此这一层是**结构化**的，而不是一句民风：

===========================  ==============================================
``family_structure``          同住结构与代际关系（还能改户结构采样）
``religion``                  信仰与宗教生活
``etiquette``                 见面礼、称呼、拜访与禁忌
``work_culture``              工时观、职场等级、加班与人情
``public_norms``              排队、公共空间、垃圾分类一类的公共规矩
``gender_generation``         性别与代际期待
``time_money``                守时与金钱观
``ethnicity``                 民族／移民构成与语言
``rituals``                   日常仪式（能直接塞进人物档案）
``holidays``                  节日与假期（能当成天播报的事件）
``identity``                  本地认同（侨乡、老工业、移民城市……）
===========================  ==============================================

调研语言是这一层最容易被忽略、也最要命的一处细节。原来的检索模板写死中文，
于是「东京」搜出来的是中文旅游博主写的东京，「柏林」是中文攻略里的柏林——
都是二手转述，丢掉的是本地人真正的日常。所以这里**按国家选检索语言**
（:func:`culture_language`），用当地语言去问当地的问题，再让模型用中文把结构
理出来：**输出是中文（仿真内部语言），专有名词保留原文**。

纪律和 :mod:`gaworld.city.region` 一致：**没有证据的字段宁可不写**。
检索不到就是空档案，居民的行为退回粗粒度，而不是被编造的文化牵着走。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from gaworld.city.geocode import Place
from gaworld.city.knowledge import _parse_json_object
from gaworld.logging_setup import get_logger

_LOG = get_logger("gaworld.city.culture")

SCHEMA_VERSION = "1.0"

#: 家庭结构允许建议的采样旋钮 —— 与 :class:`gaworld.population.schema.Household`
#: 的字段一一对应。文化只能改这四个，改不了年龄结构与收入。
CULTURE_HOUSEHOLD_KEYS = ("mean_size", "share_single_person", "share_multigen", "share_shared_rental")


# ---------------------------------------------------------------------------
# Research language
# ---------------------------------------------------------------------------

#: 国家 → 检索语言。中国（含港澳台）用中文，其余按当地主要语言检索。
#: 查不到的国家走 :data:`DEFAULT_LANGUAGE`（英语），因为英语是覆盖面最广的
#: 二手语种，拿不到本地语时它比中文更接近当地原文。
LANGUAGE_BY_COUNTRY: dict[str, str] = {
    "CN": "zh",
    "TW": "zh",
    "HK": "zh",
    "MO": "zh",
    "JP": "ja",
    "KR": "ko",
    "US": "en",
    "GB": "en",
    "AU": "en",
    "CA": "en",
    "NZ": "en",
    "IE": "en",
    "SG": "en",
    "MY": "en",
    "PH": "en",
    "IN": "en",
    "PK": "en",
    "ID": "id",
    "VN": "vi",
    "TH": "th",
    "FR": "fr",
    "BE": "fr",
    "DE": "de",
    "AT": "de",
    "CH": "de",
    "NL": "nl",
    "ES": "es",
    "MX": "es",
    "AR": "es",
    "CL": "es",
    "PT": "pt",
    "BR": "pt",
    "IT": "it",
    "RU": "ru",
    "PL": "pl",
    "SE": "sv",
    "TR": "tr",
    "IL": "he",
    "AE": "ar",
    "SA": "ar",
    "ZA": "en",
    "NG": "en",
    "KE": "en",
    "EG": "ar",
}

DEFAULT_LANGUAGE = "en"

#: 国名 → 检索语言。有些地点记录只带国名没有国码（离线合成地点就是如此），
#: 这一张表让它们不至于一律退回英语——一座中国城市用英语去搜，拿到的还是
#: 英文旅游页面，而不是本地资料。
COUNTRY_NAME_LANGUAGE: dict[str, str] = {
    "中国": "zh",
    "中华人民共和国": "zh",
    "中国台湾": "zh",
    "中国香港": "zh",
    "中国澳门": "zh",
    "日本": "ja",
    "韩国": "ko",
    "美国": "en",
    "英国": "en",
    "加拿大": "en",
    "澳大利亚": "en",
    "新加坡": "en",
    "马来西亚": "en",
    "印度": "en",
    "南非": "en",
    "尼日利亚": "en",
    "肯尼亚": "en",
    "法国": "fr",
    "比利时": "fr",
    "德国": "de",
    "奥地利": "de",
    "瑞士": "de",
    "西班牙": "es",
    "墨西哥": "es",
    "阿根廷": "es",
    "葡萄牙": "pt",
    "巴西": "pt",
    "意大利": "it",
    "俄罗斯": "ru",
    "波兰": "pl",
    "瑞典": "sv",
    "荷兰": "nl",
    "土耳其": "tr",
    "泰国": "th",
    "越南": "vi",
    "印度尼西亚": "id",
    "以色列": "he",
    "阿拉伯联合酋长国": "ar",
    "沙特阿拉伯": "ar",
    "埃及": "ar",
    "china": "zh",
    "japan": "ja",
    "korea": "ko",
    "united states": "en",
    "united kingdom": "en",
    "france": "fr",
    "germany": "de",
    "spain": "es",
    "portugal": "pt",
    "italy": "it",
    "russia": "ru",
    "brazil": "pt",
    "india": "en",
}

#: 检索语言 → 人话。提示词里写「日语」比写「ja」有用得多。
LANGUAGE_NAMES: dict[str, str] = {
    "zh": "中文",
    "en": "英语",
    "ja": "日语",
    "ko": "韩语",
    "fr": "法语",
    "de": "德语",
    "es": "西班牙语",
    "pt": "葡萄牙语",
    "it": "意大利语",
    "ru": "俄语",
    "nl": "荷兰语",
    "pl": "波兰语",
    "sv": "瑞典语",
    "tr": "土耳其语",
    "he": "希伯来语",
    "ar": "阿拉伯语",
    "id": "印度尼西亚语",
    "vi": "越南语",
    "th": "泰语",
}

#: 每个概念一条检索式。键即 :data:`CULTURE_FACETS` 的概念名。
FACET_TEMPLATES: dict[str, dict[str, str]] = {
    "zh": {
        "family": "{name} 家庭结构 三代同堂 核心家庭 独居 合租 赡养",
        "belief": "{name} 宗教信仰 信俗 庙会 教会 寺院 祭祀",
        "etiquette": "{name} 社交礼仪 见面礼 称呼 禁忌 串门 送礼",
        "work": "{name} 职场文化 加班 工时 上下级 人情 同事关系",
        "public": "{name} 公共规范 排队 垃圾分类 公共场合 噪音",
        "identity": "{name} 本地认同 宗族 侨乡 移民 族群 方言 乡土观念",
    },
    "en": {
        "family": "{name} family structure multigenerational households nuclear family living arrangements",
        "belief": "{name} religion religious observance holidays festivals temples churches",
        "etiquette": "{name} social etiquette greetings gifts taboo visiting customs manners",
        "work": "{name} workplace culture work hours hierarchy overtime business etiquette colleagues",
        "public": "{name} public norms queuing waste sorting public behaviour civic rules",
        "identity": "{name} local identity ethnic composition immigration dialect community ties",
    },
    "ja": {
        "family": "{name} 家族構成 核家族 三世代 同居 世帯",
        "belief": "{name} 宗教 信仰 神社 寺 祭礼 仏教 神道",
        "etiquette": "{name} 社交 マナー 挨拶 訪問 贈答 禁忌",
        "work": "{name} 職場文化 残業 上下関係 仕事 通勤",
        "public": "{name} 公衆 マナー ゴミ 分別 秩序 電車",
        "identity": "{name} 地域性 地縁 方言 集落 地元意識",
    },
    "ko": {
        "family": "{name} 가족 구조 핵가족 3세대 동거 1인 가구",
        "belief": "{name} 종교 신앙 사찰 절집 성당 사원",
        "etiquette": "{name} 예의 인사 예절 선물 방문 금기",
        "work": "{name} 직장 문화 야근 상하관계 근무",
        "public": "{name} 공공 규범 분리수거 질서 통근",
        "identity": "{name} 지역 정체성 외지인 정착 방언 공동체",
    },
    "fr": {
        "family": "{name} structure familiale foyers multigénérationnels cohabitation",
        "belief": "{name} religion pratique religieuse fêtes mosquée église temples",
        "etiquette": "{name} étiquette sociale salutations cadeaux tabous visites",
        "work": "{name} culture du travail horaires hiérarchie heures supplémentaires",
        "public": "{name} normes publiques tri des déchets files d'attente",
        "identity": "{name} identité locale composition ethnique immigration dialecte",
    },
    "de": {
        "family": "{name} Familienstruktur Mehrgenerationenhaushalt Kernfamilie Wohngemeinschaft",
        "belief": "{name} Religion Glaubenspraxis Feste Kirchen Synagogen Tempel",
        "etiquette": "{name} Umgangsformen Begrüßung Geschenke Tabus Besuch",
        "work": "{name} Arbeitskultur Arbeitszeiten Hierarchie Überstunden",
        "public": "{name} öffentliche Regeln Mülltrennung Warteschlange",
        "identity": "{name} regionale Identität Ethnische Zusammensetzung Zuwanderung Dialekt",
    },
    "es": {
        "family": "{name} estructura familiar hogares multigeneracionales convivencia",
        "belief": "{name} religión práctica religiosa fiestas iglesias templos",
        "etiquette": "{name} etiqueta social saludos regalos tabúes visitas",
        "work": "{name} cultura laboral jornada jerarquía horas extra",
        "public": "{name} normas públicas separación de residuos filas",
        "identity": "{name} identidad local composición étnica inmigración dialecto",
    },
    "pt": {
        "family": "{name} estrutura familiar domicílios multigeracionais convivência",
        "belief": "{name} religião prática religiosa festas igrejas templos",
        "etiquette": "{name} etiqueta social saudações presentes tabus visitas",
        "work": "{name} cultura do trabalho jornada hierarquia horas extra",
        "public": "{name} normas públicas reciclagem filas",
        "identity": "{name} identidade local composição étnica imigração dialeto",
    },
    "it": {
        "family": "{name} struttura familiare famiglie multigenerazionali convivenza",
        "belief": "{name} religione pratica religiosa feste chiese templi",
        "etiquette": "{name} etichetta sociale saluti regali tabù visite",
        "work": "{name} cultura del lavoro orario gerarchia straordinario",
        "public": "{name} norme pubbliche raccolta differenziata code",
        "identity": "{name} identità locale composizione etnica immigrazione dialetto",
    },
    "ru": {
        "family": "{name} структура семьи многопоколенный дом совместное проживание",
        "belief": "{name} религия религиозная практика праздники церкви храмы",
        "etiquette": "{name} этикет приветствие подарки табу визит",
        "work": "{name} культура труда рабочий график иерархия переработки",
        "public": "{name} общественные нормы сортировка мусора очередь",
        "identity": "{name} местная идентичность этнический состав иммиграция диалект",
    },
    "id": {
        "family": "{name} struktur keluarga rumah tangga multi generasi tinggal bersama",
        "belief": "{name} agama praktik keagamaan hari raya masjid pura Lifecycle",
        "etiquette": "{name} etika sosial sapaan hadiah taboo kunjungan",
        "work": "{name} budaya kerja jam kerja hierarki lembur",
        "public": "{name} norma publik sampah antrean",
        "identity": "{name} identitas lokal komposisi etnis imigrasi dialek",
    },
    "vi": {
        "family": "{name} cấu trúc gia đình gia đình nhiều thế hệ chung sống",
        "belief": "{name} tôn giáo sinh hoạt tín ngưỡng lễ hội chùa nhà thờ",
        "etiquette": "{name} lễ ngạ xem cách chào quà tặng phong tục kiêng kỵ",
        "work": "{name} văn hóa làm việc giờ giấc cấp bậc làm thêm",
        "public": "{name} quy tắc công cộng phân loại rác xếp hàng",
        "identity": "{name} bản sắc địa phương thành phần sắc tộc nhập cư tiếng địa phương",
    },
    "th": {
        "family": "{name} โครงสร้างครอบครัว ครอบครัวหลายรุ่น อยู่ร่วม",
        "belief": "{name} ศาสนา ความเชื่อ ประเพณี วัด โบสถ์",
        "etiquette": "{name} มารยาท การทักทาย ของขวัญ ข้อห้าม ไปเยี่ยม",
        "work": "{name} วัฒนธรรมการทำงาน เวลาทำงาน สายงาน ล่วงเวลา",
        "public": "{name} กฎหมายสาธารณะ การแยกขยะ การต่อคิว",
        "identity": "{name} อัตลักษณ์ท้องถิ่น เชื้อชาติ การย้ายถิ่น ภาษาท้องถิ่น",
    },
    "nl": {
        "family": "{name} gezinsstructie meergeneratiehuishouden samenwonen",
        "belief": "{name} religie religieuze praktijk feesten kerken synagogen tempels",
        "etiquette": "{name} sociale etiquette begroeting cadeaus taboes bezoek",
        "work": "{name} werkcultuur werktijden hiërarchie overuren",
        "public": "{name} openbare normen afvalscheiding rijen",
        "identity": "{name} lokale identiteit etnische samenstelling immigratie dialect",
    },
    "pl": {
        "family": "{name} struktura rodziny gospodarstwa wielopokoleniowe wspólne mieszkanie",
        "belief": "{name} religia praktyka religijna święta kościoły świątynie",
        "etiquette": "{name} etykieta pozytywne powitanie prezenty tabu odwiedziny",
        "work": "{name} kultura pracy godziny pracy hierarchia nadgodziny",
        "public": "{name} normy publiczne segregacja odpadów kolejki",
        "identity": "{name} tożsamość lokalna skład etniczny imigracja dialekt",
    },
    "sv": {
        "family": "{name} familjestruktur fler generationshushåll sammanboende",
        "belief": "{name} religion religiös praxis helg kyrkor tempel",
        "etiquette": "{name} social etikett hälsning gåvor tabu besök",
        "work": "{name} arbetskultur arbetstider hierarki övertid",
        "public": "{name} offentliga normer avfallsinsamling köer",
        "identity": "{name} lokal identitet etniskt sammanställning invandring dialekt",
    },
    "tr": {
        "family": "{name} aile yapısı çok kuşaklı hane birlikte yaşama",
        "belief": "{name} din dini uygulama bayramlar kilise camii",
        "etiquette": "{name} görgü kuralları selamlaşma hediye tabu ziyaret",
        "work": "{name} iş kültürü çalışma saatleri hiyerarşi fazla mesai",
        "public": "{name} kamusal kurallar atık ayrıştırma sıra",
        "identity": "{name} yerel kimlik etnik yapı göç lehçe",
    },
    "he": {
        "family": "{name} מבנה משפחה משקחות מרובות דורות חיים משותפים",
        "belief": "{name} דת פעילות דתית חגים כנסיות בתי מקדש",
        "etiquette": "{name} נוהגי חברה ברכות מתנות טאבו ביקור",
        "work": "{name} תרבות עבודה שעות עבודה היררכיה שעות נוספות",
        "public": "{name} כללים ציבוריים הפרדת פסולת תור",
        "identity": "{name} זהות מקומית הרכב אתני קליטת עלייה ניב",
    },
    "ar": {
        "family": "{name} البنية الأسرية الأسر متعددة الأجيال العيش المشترك",
        "belief": "{name} الدين الممارسة الدينية الأعياد المساجد الكنائس",
        "etiquette": "{name} آداب التحية الهدايا المحرمات الزيارة",
        "work": "{name} ثقافة العمل ساعات العمل الهرمية العمل الإضافي",
        "public": "{name} القواعد العامة فصل النفايات الطوابير",
        "identity": "{name} الهوية المحلية التكوين العرقي الهجرة اللهجة",
    },
}

#: 每个文化检索问的概念。顺序即提问顺序：先问家庭，再问信仰与礼数，
#: 最后问身份认同 —— 前面几项决定行为，后面几项解释它。
CULTURE_FACETS: tuple[str, ...] = ("family", "belief", "etiquette", "work", "public", "identity")


def culture_language(place: Place | None) -> str:
    """The language to research *place* in.

    Chinese for China, the local language elsewhere, English when the country
    is unknown — English is the widest second-hand language there is, so it
    beats asking a Chinese-language engine about a Brazilian city.
    """
    if place is None:
        return DEFAULT_LANGUAGE
    code = str(place.country_code or "").strip().upper()
    if code in LANGUAGE_BY_COUNTRY:
        return LANGUAGE_BY_COUNTRY[code]
    # A place record may carry only a country *name* (an offline synthetic
    # place does), and names are spelled differently in different datasets.
    country = str(place.country or "").strip()
    if country:
        for key, language in COUNTRY_NAME_LANGUAGE.items():
            if country.lower() == key.lower():
                return language
    return DEFAULT_LANGUAGE


def language_name(language: str) -> str:
    """The language's name in Chinese, for the research prompt."""
    return LANGUAGE_NAMES.get(language, language)


def search_queries(name: str, *, language: str = DEFAULT_LANGUAGE) -> list[str]:
    """The culture questions for *name*, asked in *language*."""
    templates = FACET_TEMPLATES.get(language) or FACET_TEMPLATES[DEFAULT_LANGUAGE]
    return [templates[facet].format(name=name) for facet in CULTURE_FACETS if facet in templates]


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CultureProfile:
    """一个地方的人怎么过日子。字段全部可空：缺就是缺。"""

    code: str = ""
    label: str = ""
    summary: str = ""
    #: 同住结构与代际关系 ——「三代同堂是常态，父母与子女分住是少数」
    family_structure: tuple[str, ...] = ()
    #: 信仰与宗教生活
    religion: tuple[str, ...] = ()
    #: 见面礼、称呼、拜访与禁忌
    etiquette: tuple[str, ...] = ()
    #: 工时观、职场等级、加班与同事关系
    work_culture: tuple[str, ...] = ()
    #: 排队、公共空间、垃圾分类一类的公共规矩
    public_norms: tuple[str, ...] = ()
    #: 性别与代际期待
    gender_generation: tuple[str, ...] = ()
    #: 守时与金钱观
    time_money: tuple[str, ...] = ()
    #: 民族／移民构成与语言
    ethnicity: tuple[str, ...] = ()
    #: 日常仪式，能直接进人物档案（例：「周末去教堂做弥撒」）
    rituals: tuple[str, ...] = ()
    #: 节日与假期，写成可播报的事件
    holidays: tuple[str, ...] = ()
    #: 本地认同（侨乡、老工业、移民城市……）
    identity: tuple[str, ...] = ()
    #: 家庭结构建议（household 一段），作为人口 spec 的部分片段
    suggested_overrides: dict[str, Any] = field(default_factory=dict)
    sources: list[dict[str, str]] = field(default_factory=list)
    source: str = "stub"  # web | stub
    built_at: str = ""

    # -- serialisation -----------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "code": self.code,
            "label": self.label,
            "summary": self.summary,
            "family_structure": list(self.family_structure),
            "religion": list(self.religion),
            "etiquette": list(self.etiquette),
            "work_culture": list(self.work_culture),
            "public_norms": list(self.public_norms),
            "gender_generation": list(self.gender_generation),
            "time_money": list(self.time_money),
            "ethnicity": list(self.ethnicity),
            "rituals": list(self.rituals),
            "holidays": list(self.holidays),
            "identity": list(self.identity),
            "suggested_overrides": dict(self.suggested_overrides),
            "sources": list(self.sources),
            "source": self.source,
            "built_at": self.built_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> CultureProfile:
        return normalize_culture(data)

    # -- read-outs ---------------------------------------------------------

    @property
    def is_empty(self) -> bool:
        return not any(
            (
                self.summary,
                self.family_structure,
                self.religion,
                self.etiquette,
                self.work_culture,
                self.public_norms,
                self.gender_generation,
                self.time_money,
                self.ethnicity,
                self.rituals,
                self.holidays,
                self.identity,
            )
        )

    def background(self) -> str:
        """The paragraph every resident sees in every cognition prompt.

        Culture is not weather: it is how people here treat each other and how
        they spend a weekday. Kept to one sentence per dimension so the cost
        per agent per step stays in the same order as the region's paragraph.
        """
        parts: list[str] = []
        if self.label:
            parts.append(self.label)
        if self.family_structure:
            parts.append("当地家庭以" + "、".join(self.family_structure[:2]) + "为主")
        if self.etiquette:
            parts.append("日常相处讲究" + "、".join(self.etiquette[:2]))
        if self.work_culture:
            parts.append("做事规矩是" + "、".join(self.work_culture[:2]))
        if self.religion:
            parts.append("信仰生活上" + "、".join(self.religion[:2]))
        if self.public_norms:
            parts.append("公共场合" + "、".join(self.public_norms[:2]))
        if self.ethnicity:
            parts.append("街上常见" + "、".join(self.ethnicity[:2]))
        if self.identity:
            parts.append("本地人认同" + "、".join(self.identity[:2]))
        return "；".join(part.rstrip("。") for part in parts if part) + "。" if parts else ""

    def prompt_block(self, *, max_chars: int = 320) -> str:
        """A compact briefing that rides along on every cognition call."""
        if self.is_empty:
            return ""
        bits: list[str] = []
        if self.summary:
            bits.append(self.summary)
        if self.family_structure:
            bits.append("家庭：" + "、".join(self.family_structure[:2]))
        if self.etiquette:
            bits.append("礼数：" + "、".join(self.etiquette[:2]))
        if self.work_culture:
            bits.append("做事：" + "、".join(self.work_culture[:2]))
        if self.religion:
            bits.append("信仰：" + "、".join(self.religion[:2]))
        if self.public_norms:
            bits.append("公共规矩：" + "、".join(self.public_norms[:2]))
        text = "；".join(bits)
        return text[:max_chars]

    def traits(self) -> dict[str, Any]:
        """The slice of this culture that belongs in a resident's profile.

        Plain data on purpose: :mod:`gaworld.population.writer` must not
        depend on the city layer.
        """
        return {
            "culture_family": list(self.family_structure),
            "culture_religion": list(self.religion),
            "culture_etiquette": list(self.etiquette),
            "culture_work": list(self.work_culture),
            "culture_public": list(self.public_norms),
            "culture_gender": list(self.gender_generation),
            "culture_time_money": list(self.time_money),
            "culture_ethnicity": list(self.ethnicity),
            "culture_rituals": list(self.rituals),
            "culture_holidays": list(self.holidays),
            "culture_identity": list(self.identity),
        }

    def rag_chunks(self, *, max_chunks: int = 3) -> list[str]:
        """Short local facts to seed each resident's external-info memory."""
        chunks: list[str] = []
        where = self.label or self.code
        if self.family_structure:
            chunks.append(f"[本地家庭] {where}的家庭结构：" + "、".join(self.family_structure[:2]) + "。")
        if self.etiquette:
            chunks.append(f"[本地礼数] {where}的日常相处规矩：" + "、".join(self.etiquette[:2]) + "。")
        if self.holidays:
            chunks.append(f"[本地节庆] {where}的重要节日：" + "、".join(self.holidays[:2]) + "。")
        return chunks[:max_chunks]

    def social_events(self, *, limit: int = 5) -> list[str]:
        """Cultural events for the environment layer.

        Festivals and holidays only — a *trait* ("信教的人多") broadcast as a
        daily event would read as nonsense, because the event pool is sampled
        from.
        """
        return list(self.holidays)[:limit]


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------


def _utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _text(value: Any, *, limit: int = 200) -> str:
    text = str(value or "").strip()
    text = " ".join(text.split())
    return text[:limit]


def _lines(value: Any, *, limit: int = 6, max_len: int = 60) -> tuple[str, ...]:
    """Coerce loose model output into a clean, de-duplicated pool of short lines."""
    if isinstance(value, str):
        items: list[Any] = list(value.replace("；", ";").split(";"))
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        return ()
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = _text(item, limit=max_len)
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
        if len(out) >= limit:
            break
    return tuple(out)


def _overrides(raw: Any) -> dict[str, Any]:
    """Keep only the household knobs a culture dossier is allowed to suggest."""
    if not isinstance(raw, dict):
        return {}
    source = raw.get("household")
    if not isinstance(source, dict):
        return {}
    kept: dict[str, float] = {}
    for key in CULTURE_HOUSEHOLD_KEYS:
        try:
            kept[key] = float(source[key])
        except (KeyError, TypeError, ValueError):
            continue
    return {"household": kept} if kept else {}


def normalize_culture(raw: Mapping[str, Any] | None) -> CultureProfile:
    """Build a usable :class:`CultureProfile` out of loose input."""
    data = dict(raw or {})
    return CultureProfile(
        code=_text(data.get("code"), limit=48),
        label=_text(data.get("label"), limit=60),
        summary=_text(data.get("summary"), limit=160),
        family_structure=_lines(data.get("family_structure")),
        religion=_lines(data.get("religion")),
        etiquette=_lines(data.get("etiquette")),
        work_culture=_lines(data.get("work_culture")),
        public_norms=_lines(data.get("public_norms")),
        gender_generation=_lines(data.get("gender_generation")),
        time_money=_lines(data.get("time_money")),
        ethnicity=_lines(data.get("ethnicity")),
        rituals=_lines(data.get("rituals"), limit=5, max_len=40),
        holidays=_lines(data.get("holidays"), limit=6, max_len=60),
        identity=_lines(data.get("identity")),
        suggested_overrides=_overrides(data.get("suggested_overrides")),
        sources=[s for s in (data.get("sources") or []) if isinstance(s, dict)],
        source=_text(data.get("source") or "stub", limit=16),
        built_at=_text(data.get("built_at"), limit=40),
    )


# ---------------------------------------------------------------------------
# Research: web search + LLM
# ---------------------------------------------------------------------------

#: Output budget. A dozen short lists plus a household block — a few hundred
#: tokens of JSON, so the providers' 512-token default would cut it off.
CULTURE_MAX_TOKENS = 3000

_PROMPT = """你是一位人类学者。下面是关于一个地点的检索结果，请据此整理出这个地区的「文化档案」，只输出一个 JSON 对象。

地点：{name}
所在地：{where}
规模：{scale}
检索语言：{language}

检索结果：
{snippets}

要求：
- **只用检索结果里出现的信息**，不要凭常识补充；检索结果没提到的字段就留空字符串或空数组。
- **不要把中国的样子套到外国城市上**，也不要反过来。中国的城市要区分区域（华南、华北、西南、东北、西北、沿海与内陆、侨乡与老工业城市）；外国城市要按当地自己的实际情况写。
- **用中文写，但专有名词保留原文并加中文注释**（例：Gion Matsuri（祇园祭）、Holi（洒红节））。
- family_structure 写同住结构与代际关系（核心家庭／三代同堂／独居／合租…），这是最影响生活的一项。
- religion 写信仰与宗教生活（信什么、怎么信、什么日子重要）；没有明确信仰传统的城市就留空，不要写成「宗教自由」。
- etiquette 写见面礼、称呼、拜访与禁忌（怎么打招呼、怎么称呼长辈、什么不能做）。
- work_culture 写工时观、职场等级、加班文化与同事关系。
- public_norms 写公共规矩（排队、垃圾分类、公共场合说话的分寸、噪音）。
- gender_generation 写性别与代际期待（谁做主、怎么看待老人与年轻人）。
- time_money 写守时观与金钱观。
- ethnicity 写民族／移民构成与语言（谁在这里生活、平时说什么语言）。
- rituals 写当地人**真的会做的日常小事**，2~4 条，每条不超过 30 字，能直接塞进人物档案（例："周末去教堂做弥撒""过年给晚辈发红包"）。谁都能做的事。
- holidays 写本地节日与假期，写成**可以当天播报的事件**（例："盂兰盆节，寺院与街道挂起灯笼"），因为它们会被直接当作事件播报。
- identity 写本地认同（侨乡、老工业基地、移民城市、Academic 名城…）。
- label 填一个地区文化名（如"浙北山区""关西""北欧"）；code 填一个地区代码。
- suggested_overrides 只在检索结果里**有依据**时填写，且只填 household 一段：mean_size（户均人口）、share_single_person（独居户比例）、share_multigen（三代同堂比例）、share_shared_rental（合租比例），取 0~1 之间的小数。**没有依据就整个删掉，不要填 0。**

只输出 JSON，不要解释：
{{
  "code": "地区代码",
  "label": "地区文化名",
  "summary": "一句话概括这里的文化（40 字以内）",
  "family_structure": ["……"],
  "religion": ["……"],
  "etiquette": ["……"],
  "work_culture": ["……"],
  "public_norms": ["……"],
  "gender_generation": ["……"],
  "time_money": ["……"],
  "ethnicity": ["……"],
  "rituals": ["日常小事", "……"],
  "holidays": ["可播报的节日事件", "……"],
  "identity": ["……"],
  "suggested_overrides": {{
    "household": {{"mean_size": 0.0, "share_single_person": 0.0, "share_multigen": 0.0, "share_shared_rental": 0.0}}
  }}
}}
"""


def default_culture_search(query: str) -> list[dict[str, str]]:
    """Web search for the culture layer, reusing the simulator's own engines."""
    from gaworld.infosources.search import web_search
    from gaworld.settings import CONFIG

    _engine, results = web_search(query, config=(CONFIG.get("news", {}) or {}))
    return results


def default_culture_llm(prompt: str) -> str:
    """The model call behind culture research. Shares the knowledge task key:
    every one of these is "go look up facts about this place and return JSON"."""
    from gaworld.llm.providers import call_llm

    return call_llm(prompt, task="city_knowledge", max_tokens=CULTURE_MAX_TOKENS)


def _where(place: Place) -> str:
    """The most specific administrative description available for *place*."""
    parts = [str(place.display_name or place.name or place.query).strip()]
    if place.country and place.country not in parts[0]:
        parts.append(place.country)
    return "，".join(p for p in parts if p)


def _format_snippets(results: list[dict[str, str]], *, max_items: int = 24, max_chars: int = 260) -> str:
    lines: list[str] = []
    for item in results[:max_items]:
        title = str(item.get("title", "")).strip()
        excerpt = str(item.get("excerpt") or item.get("content") or "").strip()
        if not (title or excerpt):
            continue
        lines.append(f"- {title}：{excerpt[:max_chars]}")
    return "\n".join(lines)


def research_culture(
    place: Place,
    *,
    search_fn: Callable[[str], list[dict[str, str]]] | None = None,
    llm_fn: Callable[[str], str] | None = None,
    max_queries: int = 6,
) -> CultureProfile | None:
    """Search for *place*'s culture and have a model structure what came back.

    Returns ``None`` when the search yielded nothing usable or the model did
    not produce a parseable dossier, so the caller falls back to the coarse
    behaviour. The model is told not to fill gaps from general knowledge: a
    confident invention about a real place is worse than an empty profile,
    because every downstream channel treats it as fact.
    """
    name = place.name or place.query or ""
    if not name:
        return None
    search = search_fn or default_culture_search
    language = culture_language(place)

    results: list[dict[str, str]] = []
    sources: list[dict[str, str]] = []
    empty_streak = 0
    for query in search_queries(name, language=language)[:max_queries]:
        try:
            hits = search(query) or []
        except Exception as exc:
            _LOG.warning("culture search failed for %r: %s", query, exc)
            hits = []
        if not hits:
            # Two queries in a row with nothing back means the search backend is
            # unreachable, not that this place has no culture worth writing down.
            empty_streak += 1
            if empty_streak >= 2:
                _LOG.info("culture search backend unreachable for %s; giving up", name)
                break
            continue
        empty_streak = 0
        for hit in hits:
            results.append(hit)
            url = str(hit.get("url", "")).strip()
            if url and not any(s["url"] == url for s in sources):
                sources.append({"title": str(hit.get("title", "")).strip()[:120], "url": url})

    snippets = _format_snippets(results)
    if not snippets:
        _LOG.info("no usable search results for %s; keeping the coarse culture", name)
        return None

    prompt = _PROMPT.format(
        name=name,
        where=_where(place),
        scale=place.scale,
        language=language_name(language),
        snippets=snippets,
    )
    try:
        raw = (llm_fn or default_culture_llm)(prompt)
    except Exception as exc:
        _LOG.warning("culture LLM call failed for %s: %s", name, exc)
        return None

    payload = _parse_json_object(raw)
    if not payload:
        return None

    profile = normalize_culture(
        {
            **payload,
            "code": payload.get("code") or f"{place.country_code or place.country or ''}-{name}"[:48],
            "label": payload.get("label") or _where(place),
            "sources": sources[:10],
            "source": "web",
            "built_at": _utcnow(),
        }
    )
    return None if profile.is_empty else profile


# ---------------------------------------------------------------------------
# Bundle IO
# ---------------------------------------------------------------------------


def save_culture(city: Any, culture: CultureProfile) -> None:
    path: Path = city.culture_path
    path.write_text(json.dumps(culture.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_culture(city: Any) -> CultureProfile:
    """The city's cached culture dossier, or an empty one."""
    path: Path = city.culture_path
    if not path.exists():
        return CultureProfile()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _LOG.warning("unreadable culture.json in %s (%s); ignoring it", city.slug, exc)
        return CultureProfile()
    if not isinstance(data, dict):
        return CultureProfile()
    return normalize_culture(data)


def build_culture(
    city: Any,
    place: Place,
    *,
    offline: bool = False,
    search_fn: Callable[[str], list[dict[str, str]]] | None = None,
    llm_fn: Callable[[str], str] | None = None,
) -> CultureProfile:
    """Research and cache a culture dossier for *city*, degrading to an empty one.

    Mirrors :func:`gaworld.city.region.build_region`: best effort, never
    raises, and records what actually happened on the bundle so a fallback is
    visible after the fact.
    """
    culture: CultureProfile | None = None
    if not offline:
        try:
            culture = research_culture(place, search_fn=search_fn, llm_fn=llm_fn)
        except Exception as exc:
            _LOG.warning("culture research failed for %s: %s", place.name or city.slug, exc)

    if culture is None:
        culture = CultureProfile()
        city.record("culture.empty", reason="offline" if offline else "research_failed")
    else:
        city.record(
            "culture.research",
            label=culture.label,
            language=culture_language(place),
            family=len(culture.family_structure),
            etiquette=len(culture.etiquette),
        )

    save_culture(city, culture)
    return culture


__all__ = [
    "CULTURE_FACETS",
    "CULTURE_HOUSEHOLD_KEYS",
    "CULTURE_MAX_TOKENS",
    "DEFAULT_LANGUAGE",
    "FACET_TEMPLATES",
    "LANGUAGE_BY_COUNTRY",
    "CultureProfile",
    "build_culture",
    "culture_language",
    "default_culture_llm",
    "default_culture_search",
    "load_culture",
    "normalize_culture",
    "research_culture",
    "save_culture",
    "search_queries",
]
