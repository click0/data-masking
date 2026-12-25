#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Синтетичні маски прізвищ без витоку оригіналу (v3.0.2).

До 3.0.2 маска будувалась як original[:3] + випадкова середина + original[-5:]:
для прізвищ 5–8 літер префікс і суфікс перекривались, і ЦІЛЕ прізвище
лишалось видимим у масці (Ґудзь → Ґудузіґудзь, Коваль → Ковавриліоваль,
Сидоренко → Сидкоробренко). Це не маскування, а обфускація «на око».

Новий алгоритм:
  1. Поверхнева форма прізвища (з відмінковим закінченням, як у тексті)
     ділиться на ОСНОВУ + ЗАКІНЧЕННЯ за таблицею українських прізвищевих
     суфіксів (-енко/-енку, -ов/-ова/-ової, -ський/-ського, -ук/-ука …).
  2. Основа замінюється синтетичною — основою прізвища з faker (uk_UA),
     бажано тієї ж словотвірної родини (-енко → -енко) і схожої довжини.
  3. Закінчення оригіналу приєднується назад → відмінок і рід зберігаються
     («капітану Петренку» → «капітану Гриценку», «Іванова Марія» →
     «Грицова Марія»).
  4. Перевірки: маска ≠ оригінал, не містить оригінал/його основу,
     не збігається з жодною вже виданою маскою чи вже відомим оригіналом
     (колізія зламала б unmask). Детерміновано від seed(основа в нижньому
     регістрі): усі відмінкові форми й регістри одного прізвища дістають
     одну синтетичну основу (МАЗУРЕНКА / Мазуренко / Мазуренку).
"""

import functools
import random
import re
from typing import Dict, Iterable, List, Optional, Set, Tuple

from datamasking.masking import constants as _cfg
from datamasking.masking.helpers import clean_word, get_deterministic_seed

# Закінчення → словотвірна родина. Порядок: довші першими (перший збіг).
# Основа після відрізання має бути ≥ MIN_STEM літер, інакше закінчення
# не вважається закінченням (щоб «Рак» не став «Р»+«ак»).
_ENDINGS: Tuple[Tuple[str, str], ...] = (
    # -енко (усі відмінки чоловічого роду; жіночий — незмінюване)
    ("енкові", "енко"), ("енком", "енко"), ("енка", "енко"), ("енку", "енко"), ("енко", "енко"),
    # -ський / -цький (прикметникові)
    ("ського", "ський"), ("ському", "ський"), ("ським", "ський"), ("ською", "ський"),
    ("ської", "ський"), ("ській", "ський"), ("ська", "ський"), ("ський", "ський"),
    ("цького", "цький"), ("цькому", "цький"), ("цьким", "цький"), ("цькою", "цький"),
    ("цької", "цький"), ("цькій", "цький"), ("цька", "цький"), ("цький", "цький"),
    # -ов / -ев / -єв / -ів / -ин (присвійні)
    ("овим", "ов"), ("овою", "ов"), ("ової", "ов"), ("овій", "ов"), ("ова", "ов"), ("ову", "ов"), ("ов", "ов"),
    ("евим", "ев"), ("евою", "ев"), ("евої", "ев"), ("евій", "ев"), ("ева", "ев"), ("еву", "ев"), ("ев", "ев"),
    ("євим", "єв"), ("євою", "єв"), ("євої", "єв"), ("євій", "єв"), ("єва", "єв"), ("єву", "єв"), ("єв", "єв"),
    ("івим", "ів"), ("івою", "ів"), ("івої", "ів"), ("івій", "ів"), ("іва", "ів"), ("іву", "ів"), ("ів", "ів"),
    # «-ином», «-инові» — орудний і давальний іменникової відміни (Литвином,
    # Литвинові); до 3.2.0 вони розбирались як основа «литвин» + «-ом», і
    # маска мала іншу основу, ніж «Литвин» / «Литвина»
    ("инові", "ин"), ("иним", "ин"), ("ином", "ин"), ("иною", "ин"), ("иної", "ин"), ("иній", "ин"),
    ("ина", "ин"), ("ину", "ин"), ("ин", "ин"),
    ("іним", "ін"), ("іною", "ін"), ("іної", "ін"), ("іній", "ін"), ("іна", "ін"), ("іну", "ін"), ("ін", "ін"),
    # -ук / -юк / -чук / -ак / -як / -ик / -ець / -ун (приголосні основи)
    ("укові", "ук"), ("уком", "ук"), ("ука", "ук"), ("уку", "ук"), ("ук", "ук"),
    ("юкові", "юк"), ("юком", "юк"), ("юка", "юк"), ("юку", "юк"), ("юк", "юк"),
    ("акові", "ак"), ("аком", "ак"), ("ака", "ак"), ("аку", "ак"), ("ак", "ак"),
    ("якові", "як"), ("яком", "як"), ("яка", "як"), ("яку", "як"), ("як", "як"),
    ("икові", "ик"), ("иком", "ик"), ("ика", "ик"), ("ику", "ик"), ("ик", "ик"),
    ("ецеві", "ець"), ("ецем", "ець"), ("еця", "ець"), ("ецю", "ець"), ("ець", "ець"),
    ("єцеві", "єць"), ("єцем", "єць"), ("єця", "єць"), ("єцю", "єць"), ("єць", "єць"),
    ("унові", "ун"), ("уном", "ун"), ("уна", "ун"), ("уну", "ун"), ("ун", "ун"),
    # -ко (Сірко, Бойко) — після -енко, щоб не перехопити
    ("кові", "ко"), ("ком", "ко"), ("ка", "ко"), ("ку", "ко"), ("ко", "ко"),
    # прикметникові -ий / -ій (Білий, Заболотній); м'яка відміна —
    # «-нього», «-ньому», «-нім», «-ньої», «-ньою» (до 3.2.0 «Задорожнього»
    # мало основу «задорожнь», а «Задорожнім» не розпізнавалось зовсім:
    # три відмінки — три різні синтетичні основи)
    ("ього", "ий"), ("ьому", "ий"), ("ьої", "я"), ("ьою", "я"), ("ім", "ий"),
    ("ого", "ий"), ("ому", "ий"), ("им", "ий"), ("ий", "ий"), ("ій", "ий"),
    # жіночий родовий прикметникових (Білої, Довгої): до 3.1.20 включно не
    # розпізнавався, і маска «Білої» мала іншу основу, ніж «Біла» / «Білій»
    ("ої", "а"),
    # родові -а/-я (Сорока, Гмиря) та відмінкові -и/-і/-ою/-ею
    ("ою", "а"), ("ею", "я"), ("и", "а"), ("і", "а"), ("а", "а"), ("я", "я"),
    # інші відмінкові закінчення приголосних основ (Коваля, Ковалем, Ковалю)
    ("ові", ""), ("еві", ""), ("ом", ""), ("ем", ""), ("єм", ""), ("у", ""), ("ю", ""),
)

MIN_STEM = 3
_ATTEMPTS = 24
_FAKER_DRAWS = 12

# ---------------------------------------------------------------------------
# Словник документа: маска не має збігатися з жодним словом вхідного тексту
# (інакше unmask замінить і чужі входження — реальне прізвище іншої особи,
# яке ще не встигло потрапити в mapping, або звичайне слово). Рушій
# реєструє словник на час обробки документа; після виходу він очищується,
# щоб маски лишались детермінованими між документами.
# ---------------------------------------------------------------------------
_WORD_RE = re.compile(r"[А-ЯІЇЄҐа-яіїєґ][А-ЯІЇЄҐа-яіїєґ'’ʼ" + _cfg.JOINER_CHARS + r"]+")
_document_vocab: Set[str] = set()
_document_long_words: Set[str] = set()
_document_text: str = ""
# Слова/числа документа (нижній регістр), які після маскування лишаться
# відкритими — визначає пробний прогін у engine (None — ще не визначено:
# тоді document_contains шукає по всьому тексту)
_residue_tokens: Optional[Set[str]] = None
_depth = 0


def enter_document(text: str) -> None:
    """Реєструє слова документа (зовнішній виклик); вкладені — лише лічильник."""
    global _depth, _document_vocab, _document_long_words, _document_text
    if _depth == 0:
        words = {clean_word(m.group(0)).lower() for m in _WORD_RE.finditer(text)}
        # Апостроф чи «`» на краю слова — лапка, а не його частина: до 3.2.2
        # слово в лапках («`Ковар`») було у словнику лише з нею, маска могла
        # з ним збігтися, і unmask заміняв це слово оригіналом
        words |= {w.strip("'") for w in words}
        words.discard("")
        _document_vocab = words
        _document_long_words = {w for w in words if len(w) >= 5}
        _document_text = text
    _depth += 1


def set_residue(tokens: Optional[Set[str]]) -> None:
    """Слова/числа, що лишаться незамаскованими (нижній регістр); None — скинути."""
    global _residue_tokens
    _residue_tokens = tokens


def residue_vocabulary() -> Set[str]:
    """Слова, яких має уникати маска імені: ті, що лишаться відкритими
    (якщо визначено), інакше — всі слова документа."""
    return _residue_tokens if _residue_tokens is not None else _document_vocab


def document_contains(token: str) -> bool:
    """Чи лишиться *token* у документі відкритим словом/числом (без
    урахування регістру). Маска, що збігається з таким словом (звання
    «капітан» у «Командир роти капітан», число 778 у «778 одиниць», дата
    закону), після розмаскування мінялась місцями з ним (v3.1.9)."""
    if not _document_text or not token:
        return False
    if _residue_tokens is not None and " " not in token:
        return token.lower() in _residue_tokens
    return _token_re(token).search(_document_text) is not None


@functools.lru_cache(maxsize=4096)
def _token_re(token: str) -> "re.Pattern[str]":
    join = _cfg.JOINER_CHARS
    before = r"(?<!\d)" if token[0].isdigit() else r"(?<![\w'’ʼ])(?<!\w[" + join + r"])"
    after = r"(?!\d)" if token[-1].isdigit() else r"(?![\w'’ʼ])(?![" + join + r"]\w)"
    return re.compile(before + re.escape(token) + after, re.IGNORECASE)


def exit_document() -> None:
    global _depth, _document_vocab, _document_long_words, _document_text
    _depth = max(0, _depth - 1)
    if _depth == 0:
        _document_vocab = set()
        _document_long_words = set()
        _document_text = ""
        set_residue(None)
        set_document_surnames(())


def document_vocabulary() -> Set[str]:
    return _document_vocab


_YIN_RE = re.compile(r"(.+)їн(им|ою|ої|ій|а|у)?")


def split_surname(word: str) -> Tuple[str, str, str]:
    """Повертає (основа, закінчення, родина) для нижнього регістру *word*.

    Якщо жодне закінчення не підходить (Ґудзь, Коваль, Шамрай) —
    закінчення порожнє, основа = усе слово, родина "".
    """
    w = clean_word(word).lower()
    # «Ільїн», «Мар'їна», «Ільїним»: «-їн» після «ь», апострофа чи голосної —
    # та сама родина «-ін». Основа маски закінчується на приголосну, тож її
    # закінчення — з «і» («Ілусіна»). До 3.2.4 такі форми не мали родини, і
    # «Ільїна» та «Ільїним» діставали різні основи
    yin = _YIN_RE.fullmatch(w)
    if yin and len(yin.group(1)) >= MIN_STEM:
        return yin.group(1), "ін" + (yin.group(2) or ""), "ін"
    for ending, family in _ENDINGS:
        if w.endswith(ending) and len(w) - len(ending) >= MIN_STEM:
            # «-ім» — лише м'яка відміна після «н» (Задорожнім), не «Акім»
            if ending == "ім" and not w[:-2].endswith("н"):
                continue
            return w[: -len(ending)], ending, family
    return w, "", ""


_CONSONANTS = "бвгджзклмнпрстфхцчшщ"
# … і «ґ»: у випадкових основах її немає, але основа маски може нею
# закінчуватись («Бареґа») — до 3.2.2 така основа не вважалась приголосною,
# і «Барабашем» після «Барабаша» діставало іншу маску
_ANY_CONSONANT = _CONSONANTS + "ґ"
_VOWELS = "аеиіоу"
# Родини, чиє закінчення приєднується до основи на приголосну: основа з
# м'яким знаком/й/голосною дала б «Заєцьуком», «Журавельий»
_CONSONANT_FAMILIES = frozenset({
    "енко", "ко", "ський", "цький", "ов", "ев", "єв", "ів", "ин", "ін",
    "ук", "юк", "ак", "як", "ик", "ець", "єць", "ун", "ий",
})


def _stem_fits(stem: str, family: str) -> bool:
    if family in _CONSONANT_FAMILIES:
        return stem[-1] in _CONSONANTS
    return True


def _draw_candidates(seed: int, bare: bool) -> Iterable[Tuple[str, str]]:
    """Кандидати з faker uk_UA: (основа, родина).

    Для «голих» оригіналів (без розпізнаного закінчення — Ґудзь, Коваль,
    Шамрай) кандидат — ЦІЛЕ faker-прізвище, інакше обрізана основа
    («Девдюк» → «Девд») виглядала б каліцтвом.
    """
    _cfg.fake_uk.seed_instance(seed)
    for _ in range(_FAKER_DRAWS):
        # Апостроф — ASCII «'», як у масках імен (v3.1.8): faker дає «ʼ»
        # (U+02BC), якого немає в cp1251, і документ у cp1251 з такою маскою
        # прізвища не зберігався (до 3.2.0)
        candidate = _cfg.fake_uk.last_name().lower().replace("ʼ", "'").replace("’", "'")
        if bare:
            if len(candidate) >= MIN_STEM and "'" not in candidate and " " not in candidate:
                yield candidate, ""
            continue
        stem, _ending, family = split_surname(candidate)
        if len(stem) >= MIN_STEM:
            yield stem, family


def _pick_stem(seed: int, target_len: int, family: str, ending: str, forbidden: Set[str],
               prefix: str = "", consonant_end: bool = False) -> str:
    """Обирає синтетичну основу: тієї ж родини, придатну до закінчення
    і схожої довжини, якщо є. Якщо задано *prefix* — основа починається
    з нього (перші символи оригінального прізвища), а решта синтетична."""
    same_family: list = []
    others: list = []
    p = len(prefix)
    for cand, fam in _draw_candidates(seed, bare=(ending == "")):
        # хвіст кандидата після префікса має бути хоч 2 символи, щоб маска
        # не була «префікс + 1 літера»
        if p and len(cand) < p + 2:
            continue
        # Стик префікса й хвоста має бути вимовним: після голосної —
        # приголосна і навпаки («іва»+«анов» → «іваанов», «тк»+«мак» → «ткмак» — ні)
        if p and not _joint_ok(prefix, cand[p:]):
            continue
        stem = prefix + cand[p:] if p else cand
        if stem in forbidden or not _stem_fits(stem, family):
            continue
        (same_family if fam == family and family else others).append(stem)

    def closest(pool):
        return min(pool, key=lambda s: abs(len(s) - target_len)) if pool else None

    # «Голе» прізвище на приголосний (Бондар, Мороз) — маска теж на
    # приголосний, якщо такий кандидат є: інші відмінки (Бондаря, Морозом)
    # беруть цю основу (paradigm_mask), і «Бонуба» давала б «Бонубая»
    if consonant_end:
        same_family = [s for s in same_family if s[-1] in _CONSONANTS] or same_family
        others = [s for s in others if s[-1] in _CONSONANTS] or others
    return closest(same_family) or closest(others) or _random_stem(seed, target_len, prefix)


_ALL_VOWELS = "аеиіоуюяєї"


def _joint_ok(prefix: str, tail: str) -> bool:
    """Голосна + приголосна (або навпаки) на стику; ь/й/апостроф — як приголосна."""
    if not prefix or not tail:
        return True
    last_vowel = prefix[-1] in _ALL_VOWELS
    first_vowel = tail[0] in _ALL_VOWELS
    return last_vowel != first_vowel


def _random_stem(seed: int, target_len: int, prefix: str = "") -> str:
    """Запасний варіант: вимовна псевдооснова з чергуванням приголосна/голосна
    (після *prefix*, якщо він є)."""
    rnd = random.Random(seed)
    length = max(MIN_STEM, min(target_len, 8))
    tail_len = max(2, length - len(prefix))
    start_with_vowel = bool(prefix) and prefix[-1] not in _ALL_VOWELS
    tail = "".join(
        rnd.choice(_VOWELS if (i % 2 == 0) == start_with_vowel else _CONSONANTS)
        for i in range(tail_len)
    )
    return prefix + tail


def prefix_length_for(original: str, configured: Optional[int] = None,
                      minimum: Optional[int] = None) -> int:
    """Скільки перших символів оригіналу лишити в масці.

    Правило (ТЗ): N з конфігу (SURNAME_PREFIX_LENGTH, типово 3), але з
    оригіналу в масці лишається НЕ БІЛЬШЕ ПОЛОВИНИ прізвища — і префікс,
    і збережене закінчення разом (v3.0.16; раніше закінчення не рахувалось,
    і в «Мазуренка → Мазиденка» збігались 7 із 9 літер). Половина береться
    від базової (називної) форми — основа + родинне закінчення, — щоб
    префікс не залежав від відмінка (Іванов / Іванова / Івановим → 1).

    Але не менше SURNAME_PREFIX_MIN (типово 2, v3.1.4/3.1.5): інакше прізвища на
    «-енко» лишались без жодної літери оригіналу. *minimum* — для тестів.

    Коваль → 3, Ґудзь → 2, Ткач → 2, Іванов → 1, Кравчук → 1,
    Бондаренко → 1, Петренко → 1 (за правилом половини було б 0).
    """
    n = _cfg.SURNAME_PREFIX_LENGTH if configured is None else configured
    if n <= 0:
        return 0
    lo = _cfg.SURNAME_PREFIX_MIN if minimum is None else minimum
    stem, _ending, family = split_surname(original)
    base_len = len(stem) + len(family)
    budget = base_len // 2 - len(family)
    p = max(min(n, budget), min(lo, n))
    # Хоча б один символ основи має змінитись (Лис-енко: основа «лис» — префікс
    # 2, не 3), інакше маска містить усю основу і no-leak відкидає всі спроби
    return max(0, min(p, len(stem) - 1))


def _leaks(masked: str, original: str, stem: str) -> bool:
    """Маска не має розкривати оригінал: ні цілком, ні основою (≥ MIN_STEM),
    і не має містити жодного довгого слова документа (чуже прізвище)."""
    m, o = masked.lower(), original.lower()
    if m == o or o in m or (len(m) >= MIN_STEM and m in o):
        return True
    if len(stem) >= MIN_STEM and stem in m:
        return True
    # Підрядки маски довжиною ≥5 проти множини довгих слів документа:
    # O(len(m)^2) lookup-ів замість перебору всього словника на кожну спробу
    if _document_long_words:
        for i in range(len(m)):
            for j in range(i + 5, len(m) + 1):
                if m[i:j] in _document_long_words:
                    return True
    return False


# Відміна на приголосний (Коваль, Ткач, Бондар): закінчення її відмінків
# (-а/-я, -у/-ю, -ем) збігаються з закінченнями родин «-а»/«-я» (Сорока,
# Гмиря), і без словника форма «Ткача» не відрізняється від «Сороки». Тож
# кожна форма діставала свою синтетичну основу: Коваль → Ковар, але
# Коваля → Кобіля (до 3.2.0). У межах документа форма бере основу з маски
# іншої форми того самого прізвища, якщо та вже є
# «ий» — прикметникові: «Головата» / «Головатій» (жіночий давальний
# розбирається як «-ій» родини «ий») мають ділити основу маски; до 3.2.0
# у них різнився навіть префікс («Голудна» / «Горудній»)
_PLAIN_FAMILIES = frozenset({"", "а", "я", "ий"})


def _plain_paradigm(word: str) -> Optional[Tuple[str, str]]:
    """(основа без м'якого знака, закінчення) для прізвищ «простих» родин,
    інакше None. «коваль» → («ковал», ""), «коваля» → («ковал», «я»)."""
    stem, ending, family = split_surname(word.lower())
    if family not in _PLAIN_FAMILIES:
        return None
    if not ending and stem.endswith("ь"):
        stem = stem[:-1]
    return (stem, ending) if len(stem) >= MIN_STEM else None


# Закінчення відмінка — за останнім приголосним нової основи: після
# задньоязикових і губних — тверді (Ткака → Ткака, Ткаком), після шиплячих —
# «-а/-у/-ем» (Ткача, Ткачем), після інших — як в оригіналі (Коваря, Ковар)
_HARD_ONLY = frozenset("кгґхпбфвм")
_HUSHING = frozenset("жчшщ")
_TO_HARD = {"я": "а", "ю": "у", "ем": "ом", "єм": "ом", "еві": "ові"}
_TO_HUSHING = {"я": "а", "ю": "у", "ом": "ем", "єм": "ем", "ові": "еві"}
# М'які прикметникові закінчення — лише після «н» нової основи, інакше
# тверді («задашт» + «ього» → «Задаштого», не «Задаштього»)
_SOFT_TO_HARD = {"ього": "ого", "ьому": "ому", "ім": "им", "ьої": "ої", "ьою": "ою"}


def _soft_ending(ending: str, stem: str) -> str:
    return ending if stem.endswith("н") else _SOFT_TO_HARD.get(ending, ending)


def _harmonize(ending: str, stem: str) -> str:
    if ending in _SOFT_TO_HARD:
        return _soft_ending(ending, stem)
    last = stem[-1:]
    if last in _HARD_ONLY:
        return _TO_HARD.get(ending, ending)
    if last in _HUSHING:
        return _TO_HUSHING.get(ending, ending)
    return ending


def _velar(stem: str, ending: str) -> Optional[str]:
    """Основа на к/г/х для форми на «-ці» / «-зі» / «-сі» (сороц + і → сорок)."""
    if ending != "і" or stem[-1:] not in "цзс":
        return None
    return stem[:-1] + {"ц": "к", "з": "г", "с": "х"}[stem[-1]]


def paradigm_mask(original: str, masking_dict: Dict, forbidden: Set[str]) -> Optional[str]:
    """Маска (нижній регістр) для *original* з основою маски іншої форми того
    самого прізвища в цьому документі — або None, якщо такої форми немає чи
    похідна маска не годиться (витік, збіг зі словом документа)."""
    original = clean_word(original)
    own = _plain_paradigm(original)
    if own is None:
        return None
    stem, ending = own
    # Інші форми — цілі прізвища і частини подвійних («Квітки-Основ'яненка»
    # поруч із «Квітці-Основ'яненку»: до 3.2.4 частини зводились лише до
    # називного, а без нього діставали різні маски)
    others: List[Tuple[str, Dict[str, str]]] = []
    for other, info in masking_dict.get("mappings", {}).get("surname", {}).items():
        if not isinstance(info, dict) or not info.get("masked_as"):
            continue
        others.append((other, info))
        whole, mask_parts = clean_word(str(other)).split("-"), str(info["masked_as"]).split("-")
        if len(whole) == 2 and len(mask_parts) == 2 and all(len(part) >= 3 for part in whole):
            others += [(part, {"masked_as": mask}) for part, mask in zip(whole, mask_parts)]
    for other, info in others:
        if clean_word(other).lower() == original.lower():
            continue
        theirs = _plain_paradigm(other)
        if theirs is None:
            continue
        if theirs[0] != stem:
            # «Сороці» поруч із «Сороки» / «Сорокою» (називного в документі
            # немає): к/г/х перед «-і» — ц/з/с. До 3.2.2 — дві різні маски
            if _velar(stem, ending) == theirs[0]:
                theirs_mask = str(info["masked_as"]).lower()
                if theirs[1] and theirs_mask.endswith(theirs[1]):
                    hard = theirs_mask[:len(theirs_mask) - len(theirs[1])]
                    masked = (hard[:-1] + _K_TO_C[hard[-1]] if hard[-1:] in _K_TO_C else hard) + "і"
                    if (not _leaks(masked, original, stem) and masked not in forbidden
                            and masked not in _document_vocab):
                        return masked
            elif _velar(theirs[0], theirs[1]) == stem and ending:
                theirs_mask = str(info["masked_as"]).lower()
                if theirs_mask.endswith("і") and len(theirs_mask) > 3:
                    soft = theirs_mask[:-1]
                    back = {v: k for k, v in _K_TO_C.items()}
                    hard = soft[:-1] + back[soft[-1]] if soft[-1] in back else soft
                    masked = hard + _harmonize(ending, hard)
                    if (hard[-1] in _ANY_CONSONANT and not _leaks(masked, original, stem)
                            and masked not in forbidden and masked not in _document_vocab):
                        return masked
            continue
        other_mask = str(info["masked_as"]).lower()
        other_ending = theirs[1]
        if other_ending and not other_mask.endswith(other_ending):
            continue
        new_stem = other_mask[:len(other_mask) - len(other_ending)] if other_ending else other_mask
        new_stem = new_stem[:-1] if new_stem.endswith("ь") else new_stem
        # Основа на голосну з відмінковим закінченням — «Бонубая», «Мойдаа»
        if not new_stem or "-" in new_stem or (ending and new_stem[-1] not in _ANY_CONSONANT):
            continue
        masked = new_stem + _harmonize(ending, new_stem)
        if original.lower().endswith("ь") and not ending and new_stem[-1:] in _ANY_CONSONANT:
            masked += "ь"   # Коваль → Кобіль, як Коваля → Кобіля
        if (not _leaks(masked, original, split_surname(original)[0])
                and masked not in forbidden and masked not in _document_vocab):
            return masked
    return None


# ---------------------------------------------------------------------------
# Відмінкові форми прізвища — від маски його називного відмінка (v3.2.2).
#
# Таблиця закінчень дає одну основу не всім прізвищам: «Вовк» / «Вовка»
# (читається як родовий від «Вовко»), «Сорока» / «Сороки» / «Сороці», «Сало» /
# «Сала», «Гай» / «Гая» / «Гаєм», «Кравець» / «Кравця», «Орел» / «Орла»,
# «Кисіль» / «Киселя» — кожна форма діставала свою синтетичну основу, і одна
# людина мала в замаскованому документі кілька різних прізвищ. Якщо називний
# відмінок прізвища є в документі (їх збирає пробний прогін), маска іншої
# форми — це маска називного, провідміняна за власним закінченням маски.
# ---------------------------------------------------------------------------
_GEN, _DAT, _DAT_OVI, _ACC, _INS = "gen", "dat", "dat_ovi", "acc", "ins"
_GEN_ADJ, _DAT_ADJ = "gen_adj", "dat_adj"       # прикметникові жіночі: Гребінної, Гребінній
_document_surnames: Dict[str, List[str]] = {}   # перші дві літери -> форми прізвищ документа
_base_masks: Dict[str, str] = {}                # називний (нижній регістр) -> його маска в цьому прогоні
_K_TO_C = {"к": "ц", "г": "з", "х": "с"}


def _surname_parts(word: str) -> List[str]:
    """Слово і, для подвійного прізвища, його частини — у нижньому регістрі."""
    w = clean_word(word).lower()
    parts = w.split("-")
    return [w] + (parts if len(parts) == 2 and all(len(p) >= 3 for p in parts) else [])


def set_document_surnames(forms: Iterable[str]) -> None:
    """Прізвища документа (як їх знайшов пробний прогін); порожньо — скинути."""
    global _document_surnames
    _document_surnames = {}
    _base_masks.clear()
    for form in forms:
        for part in _surname_parts(str(form)):
            if len(part) >= 3 and part not in _document_surnames.setdefault(part[:2], []):
                _document_surnames[part[:2]].append(part)
    for group in _document_surnames.values():
        group.sort()


_document_names: Set[str] = set()       # імена й по батькові документа: називний відмінок, нижній регістр


def set_document_names(lemmas: Iterable[str]) -> None:
    """Імена й по батькові осіб документа (як їх знайшов пробний прогін);
    порожньо — скинути. Маска імені не має бути справжнім іменем іншої особи
    цього ж документа: до 3.3.0 «Іван» ставав «Ігор», а «Ігор» — «Іван», і
    замаскований текст містив ті самі імена, лише при інших прізвищах."""
    global _document_names
    _document_names = {str(lemma).lower() for lemma in lemmas if lemma}


def document_names() -> Set[str]:
    return _document_names


def reserved_masks(except_for: str = "") -> Set[str]:
    """Маски називних відмінків, уже обрані в цьому прогоні, але ще не записані в mapping."""
    own = clean_word(except_for).lower()
    return {mask for nominative, mask in _base_masks.items() if nominative != own}


def _noun_stems(nominative: str) -> List[str]:
    """Основи непрямих відмінків іменника на приголосний: «коваль» → «ковал»,
    «гай» → «га», «кравець» → «кравц» (випадний голосний), «заєць» → «зайц»,
    «кисіль» → «кисел» (і → е/о в закритому складі)."""
    n = nominative
    soft = n.endswith("ь")
    core = n[:-1] if soft or n.endswith("й") else n
    stems = [core]
    if not n.endswith("й") and len(core) >= 3 and core[-1] in _ANY_CONSONANT:
        vowel, last = core[-2], core[-1]
        if vowel in "ео" and len(core) >= 4 and core[-3] in _ANY_CONSONANT:
            stems.append(core[:-2] + last)                 # орел → орл, садок → садк, кравець → кравц
            # Без голосної основи не буває: «швець» → «шевц» (Шевця), «жнець» →
            # «женц». До 3.2.4 «Швець» і «Шевця» мали різні маски
            if not any(ch in "аеєиіїоуюя" for ch in stems[-1]):
                stems.append(stems[-1][:1] + "е" + stems[-1][1:])
        if vowel == "є" and len(core) >= 4:
            stems.append(core[:-2] + "й" + last)           # заєць → зайц
        if vowel == "і":
            stems += [core[:-2] + "о" + last, core[:-2] + "е" + last]   # чобіт → чобот, кисіль → кисел
    return stems


def _oblique_case(nominative: str, form: str) -> Optional[Tuple[str, str]]:
    """(відмінок, закінчення) *form*, якщо це непряма форма прізвища
    *nominative* (обидва — у нижньому регістрі), інакше None. Лише іменникові
    відміни: на приголосний (-ь, -й теж), на -а / -я, на -о. Кличного немає:
    «Сало» читалось би як кличний від «Сала»."""
    n, f = nominative, form
    # Друга літера може чергуватись: «кіт» — «кота», «швець» — «шевця»
    if n == f or len(n) < 3 or n[:1] != f[:1]:
        return None
    last = n[-1]
    if last == "а":
        base = n[:-1]
        endings = {"и": _GEN, "і": _DAT, "у": _ACC, "ою": _INS, "ею": _INS, "ої": _GEN_ADJ, "ій": _DAT_ADJ}
        if base[-1:] in _K_TO_C and f == base[:-1] + _K_TO_C[base[-1]] + "і":
            return _DAT, "і"                               # сорока → сороці, шульга → шульзі
    elif last == "я":
        base = n[:-1]
        endings = {"і": _DAT, "ї": _DAT, "ю": _ACC, "ею": _INS, "єю": _INS}
    elif last == "о":
        base = n[:-1]
        endings = {"а": _GEN, "у": _DAT, "ом": _INS, "ові": _DAT_OVI}
    elif last in _ANY_CONSONANT or last in "ьй":
        endings = {"а": _GEN, "я": _GEN, "у": _DAT, "ю": _DAT, "ом": _INS, "ем": _INS, "єм": _INS,
                   "ові": _DAT_OVI, "еві": _DAT_OVI, "єві": _DAT_OVI}
        for base in _noun_stems(n):
            if f.startswith(base) and endings.get(f[len(base):]):
                return endings[f[len(base):]], f[len(base):]
        return None
    else:
        return None
    if not f.startswith(base) or f[len(base):] not in endings:
        return None
    return endings[f[len(base):]], f[len(base):]


def _inflect(mask: str, case: str, ending: str, soft_original: bool) -> Optional[str]:
    """Маска в називному відмінку → у відмінку *case*, за її власним
    закінченням. *ending* — закінчення оригіналу; *soft_original* — оригінал
    на «-ь» чи на приголосний: тоді після приголосного маски закінчення
    лишається таким, як в оригіналі, де це можливо («Коваля» → «Коваря»)."""
    last = mask[-1:]
    # Маска на «-ій» іменника («Лебідь» → «Лебій») відмінюється як іменник на
    # «-й» («Лебія»): до 3.2.4 її вважали прикметником, і «Лебедя» діставало
    # іншу основу. Маска на «-ий» — прикметник, його так не провідміняти
    if mask.endswith("ий") or (mask.endswith("ій") and not soft_original) or not last:
        return None
    if last == "а":
        base = mask[:-1]
        hushing = base[-1:] in _HUSHING
        if case in (_DAT, _DAT_OVI) and base[-1:] in _K_TO_C:
            return base[:-1] + _K_TO_C[base[-1]] + "і"
        tail = {_GEN: "і" if hushing else "и", _DAT: "і", _DAT_OVI: "і", _ACC: "у",
                _INS: "ею" if hushing else "ою", _GEN_ADJ: "ої", _DAT_ADJ: "ій"}[case]
    elif case in (_GEN_ADJ, _DAT_ADJ):
        return None                     # прикметникова форма — лише від маски на «-а»
    elif last == "я":
        base = mask[:-1]
        tail = {_GEN: "і", _DAT: "і", _DAT_OVI: "і", _ACC: "ю", _INS: "ею"}[case]
    elif last == "о":
        base = mask[:-1]
        tail = {_GEN: "а", _DAT: "у", _DAT_OVI: "ові", _ACC: "а", _INS: "ом"}[case]
    elif last == "ь":
        base = mask[:-1]
        tail = {_GEN: "я", _DAT: "ю", _DAT_OVI: "еві", _ACC: "я", _INS: "ем"}[case]
    elif last == "й":
        base = mask[:-1]
        tail = {_GEN: "я", _DAT: "ю", _DAT_OVI: "єві", _ACC: "я", _INS: "єм"}[case]
    elif last in _ANY_CONSONANT:
        base = mask
        if soft_original:
            tail = _harmonize(ending, mask)
        else:
            hushing = last in _HUSHING
            tail = {_GEN: "а", _DAT: "у", _DAT_OVI: "еві" if hushing else "ові", _ACC: "а",
                    _INS: "ем" if hushing else "ом"}[case]
    else:
        return None
    return base + tail


def _mask_in_mapping(nominative: str, masking_dict: Dict) -> Optional[str]:
    """Маска (нижній регістр) прізвища *nominative*, якщо воно вже є в mapping —
    саме або частиною подвійного прізвища."""
    for original, info in masking_dict.get("mappings", {}).get("surname", {}).items():
        if not isinstance(info, dict) or not info.get("masked_as"):
            continue
        originals = clean_word(str(original)).lower().split("-")
        masks = str(info["masked_as"]).lower().split("-")
        if len(originals) == len(masks) and nominative in originals:
            return masks[originals.index(nominative)]
    return None


_CONSONANT_ONLY_ENDINGS = ("ом", "ем", "єм", "ові", "еві", "єві")


def _is_oblique_of_absent_nominative(candidate: str, group: Iterable[str]) -> bool:
    """«бондаря» схоже на називний відміни на «-я», але поруч стоїть
    «бондарем» — форма, якої така відміна не має: це родовий від «Бондар»,
    якого в документі немає."""
    if candidate[-1:] not in "ая":
        return False
    base = candidate[:-1]
    return any(form.startswith(base) and form[len(base):] in _CONSONANT_ONLY_ENDINGS for form in group)


def _nominative_of(word: str) -> Optional[Tuple[str, str, str]]:
    """(називний, відмінок, закінчення) для форми *word* серед прізвищ
    документа. З кількох кандидатів — той, що сам не є непрямою формою іншого
    («салу»: від «сало», а не від «сала» — це теж форма «сало»)."""
    group = list(_document_surnames.get(word[:2], ()))
    if len(word) > 2 and word[1] in "ое":
        # «кота» — від «кіт» (і → о/е в закритому складі), «шевця» — від
        # «швець»: називний стоїть під іншими першими літерами. До 3.2.4 такі
        # форми не зводились до називного й діставали власну маску
        for key in (word[0] + "і", word[0] + word[2]):
            group += [n for n in _document_surnames.get(key, ()) if n not in group]
    found = [(n,) + relation for n in group for relation in [_oblique_case(n, word)] if relation
             and not _is_oblique_of_absent_nominative(n, group)]
    if not found:
        return None
    roots = [item for item in found
             if not any(_oblique_case(other, item[0]) for other in group if other != item[0])]
    return min(roots or found)


def base_mask(original: str, masking_dict: Dict, forbidden: Set[str]) -> Optional[str]:
    """Маска (нижній регістр) для *original* від маски називного відмінка
    того самого прізвища, якщо він є в документі; None — якщо його немає,
    якщо таблиця закінчень і так дає обом формам одну основу або якщо похідна
    маска не годиться (витік, збіг з іншим словом)."""
    word = clean_word(original).lower()
    if word in _base_masks:
        return _base_masks[word]            # це сам називний, маску якого вже обрано
    if not _document_surnames or "-" in word:
        return None
    relation = _nominative_of(word)
    if relation is None:
        return None
    nominative, case, ending = relation
    stem, _own_ending, family = split_surname(word)
    base_stem, _base_ending, base_family = split_surname(nominative)
    # Родини з таблиці (-енко, -ук, -ський, -ов …) дають обом формам одну
    # основу самі; «прості» (на приголосний, -а, -я) — ні
    if stem == base_stem and family == base_family and family not in _PLAIN_FAMILIES:
        return None
    mask = _mask_in_mapping(nominative, masking_dict) or _base_masks.get(nominative)
    if mask is None:
        mask = synthesize_surname(nominative, forbidden=forbidden | reserved_masks())
        _base_masks[nominative] = mask
    derived = _inflect(mask, case, ending, soft_original=nominative[-1] in _ANY_CONSONANT or nominative.endswith("ь"))
    if (derived and not _leaks(derived, word, stem) and derived not in forbidden
            and derived not in _document_vocab):
        return derived
    return None


def known_surname_forms(masking_dict: Dict, except_original: Optional[str] = None) -> Set[str]:
    """Усі вже відомі оригінали та маски прізвищ (нижній регістр) —
    нова маска не повинна з ними збігатися, інакше unmask неоднозначний.

    *except_original* — маски інших регістрових форм ТОГО Ж прізвища
    (Сидоренко / СИДОРЕНКО) не заборонені: вони мають дати ту саму основу
    (до 3.1.9 ВЕЛИКА форма діставала іншу основу)."""
    forms: Set[str] = set()
    same = (except_original or "").lower()
    for original, info in masking_dict.get("mappings", {}).get("surname", {}).items():
        forms.add(original.lower())
        if isinstance(info, dict) and info.get("masked_as") and original.lower() != same:
            forms.add(info["masked_as"].lower())
    return forms


def synthesize_surname(original: str, forbidden: Optional[Set[str]] = None,
                       prefix_length: Optional[int] = None) -> str:
    """Детермінована синтетична маска (нижній регістр) для поверхневої форми *original*.

    Зберігає перші N символів оригіналу (див. prefix_length_for) і його
    відмінкове/родове закінчення; не містить оригінал і не збігається з
    жодним рядком із *forbidden*.
    """
    # Невидимі символи й написання апострофа («Дем‘янчук», «Пет\u00adренко»)
    # не впливають на маску: усі написання дають ту саму основу
    original = clean_word(original)
    forbidden = {f.lower() for f in (forbidden or set())} | _document_vocab
    stem, ending, family = split_surname(original)
    # Seed — від основи в нижньому регістрі, а не від поверхневої форми:
    # «рядового МАЗУРЕНКА» у шапці й «Мазуренко І.П.» у тексті — одна людина,
    # тож МАЗУРЕНКА / Мазуренка / Мазуренко / Мазуренку мають діставати одну
    # синтетичну основу (закінчення й регістр накладаються окремо)
    base_seed = get_deterministic_seed(stem)
    prefix = original.lower()[:prefix_length_for(original, prefix_length)]

    last = ""
    for attempt in range(_ATTEMPTS):
        seed = base_seed if attempt == 0 else get_deterministic_seed(f"{stem}\x00{attempt}")
        new_stem = _pick_stem(seed, len(stem), family, ending, forbidden={stem}, prefix=prefix,
                              consonant_end=(not ending and not family
                                             and (stem[-1:] in _CONSONANTS or stem.endswith("ь"))))
        masked = new_stem + _soft_ending(ending, new_stem)
        last = masked
        if not _leaks(masked, original, stem) and masked not in forbidden:
            return masked

    # Теоретично недосяжно (24 спроби × 12 faker-кандидатів), але краще
    # гарантовано унікальна форма, ніж витік
    suffix = _random_stem(base_seed ^ 0xA5A5, 3)
    return last + suffix
