# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [3.3.0] - 2026-12

Minor release with three new kinds of data — phone numbers, IBAN and e-mail
addresses — and with what was still open after 3.2.4: abbreviated ranks, the
mask of a first name that was the real name of somebody else in the
document, and a range of dates with a capitalised month.

### Added
- **Phone numbers** (`masking_rules.enable_phones`, type `phone`):
  `+380501234567`, `+38 (050) 123-45-67`, `+380 50 123 45 67`,
  `(050) 123-45-67`, `(0432) 12-34-56`, `050 123 45 67`, `050-123-45-67`.
  Ten digits in a row are a phone only after a word about a phone (`тел.
  0501234567`, the JSON key `phone`); otherwise they are an IPN, as before.
  The last seven digits change; the country and operator codes and the
  punctuation stay. One number written in several ways gets the same digits.
- **IBAN** (`masking_rules.enable_iban`, type `iban`): `UA` and 27 digits,
  with or without spaces. The bank code stays, the account is new, and the
  check digits are recalculated, so the mask is a correct IBAN too.
- **E-mail addresses** (`masking_rules.enable_emails`, type `email`):
  letters and digits are replaced by made-up words of the same length and
  letter case (`ivan.petrenko@ukr.net` → `zuva.uvufihan@gev.net`); only the
  top-level domain stays.
- The three switches are on by default and are in `config.yaml`, the
  examples and the `--init-config` template. `--only` and `--exclude` take
  `phone`, `iban`, `email` (also `телефони`, `рахунок`, `пошта` …) and the
  group `contacts` (phone and e-mail). The new phases stand first in
  `router_rules.processing_order` (`email`, `iban`, `phone`).

### Compatibility
- Mappings made by earlier versions are unmasked as before. A mapping made
  by this version has three more categories (`phone`, `iban`, `email`);
  earlier versions restore them like any other category.
- Documents with phones, IBAN or e-mail addresses are masked differently:
  these values were left as they are before. Set the switches to `false` to
  keep the behaviour of 3.2.4.
- A `config.yaml` copied from an earlier version that lists
  `router_rules.processing_order` gets the new phases after its own list;
  then ten digits after `тел.` are still taken by the IPN phase. Add
  `email`, `iban`, `phone` to the top of the list for the default order.
- Masks of first names and patronymics change in documents with several
  people (see below); surnames, numbers and dates are masked as in 3.2.4.
  In 142 of the 617 documents of the test corpus something is masked
  differently; all 617 are restored exactly.

### Fixed — one person, one mask
- The mask of a first name or a patronymic could be the real one of another
  person of the same document (`Іван` → `Ігор` and `Ігор` → `Іван`): the
  masked text then carried the real names, only next to other surnames. The
  names of a document are collected first and are not used as masks; when no
  name on the same letter is left, the mask starts with another letter.
- Two similar first names (`Юлія`, `Юліана`) could share one mask, and
  after the lines of the masked text were moved unmasking mixed them up.

### Fixed — data left unmasked
- Abbreviated ranks with a hyphen or a dot were not ranks: `к-н`, `л-т`,
  `м-р`, `п-к`, `п/п-к`, `с-т`, `пр-к` with a case ending (`к-на Петренка`,
  `л-ту Ковалю`), `серж.`, `прап.`, `солд.`, `ряд.`, `ген.-майор`, `ст. л-т`.
  The rank stayed open, and a surname alone after it (`к-н Петренко прибув`)
  was not masked. The mask is a full rank; unmasking gives the abbreviation
  back.
- `з 5 по 15 Березня 2024`: with a capitalised month only the end of the
  range was masked.

### Changed — development tools
- `python -m fuzz numbers` makes phones, IBAN and e-mail addresses;
  `layout` writes ranks in their short form; `morph` reports `real-name`
  when a mask is the real name of another person of the document. On 1500
  documents (seed 1) version 3.2.4 gives 21 such masks in `morph`, leaves 6
  surnames open after a short rank in `layout` and 1293 phones, accounts and
  addresses open in `numbers`; this version gives none.

### Still open
- Phone numbers of other countries and IBANs that do not start with `UA`
  are not recognised.
- A short rank is restored as it was written, but its mask is a full rank:
  the masked text does not keep the abbreviated style.

## [3.2.4] - 2026-12

Patch release that removes the known limitations of 3.2.3 and earlier
versions one by one: fields with a label, names broken by a line end, ranges
of dates, abbreviated ranks, surnames whose stem changes between cases, and
text that is not a name but was masked as one.

### Compatibility
- Mappings made by earlier versions are unmasked as before. Mappings made by
  this version are read by earlier ones: a range of dates is an ordinary
  entry of the `date` category.
- Masks change where the cases below apply — in 124 of the 617 documents of
  the test corpus; all 617 are restored exactly. The largest groups: a
  range of dates is one mask now, the case forms of some surnames share a
  stem, and a labelled field is masked.
- A rank after the label `Звання:` and a rank under the JSON key `rank` are
  masked without a name next to them. A rank word in running text is left
  as it is, as before.
- The words of `dictionaries.words` now include the labels of form fields
  (`прізвище`, `ім'я`, `посада`, `дата`, `підпис` …), the secrecy marking
  (`таємно`, `цілком`) and post titles in more cases (`начальнику`,
  `командувачу`, `головнокомандувачу` …). A `config.yaml` copied from an
  earlier version keeps its own list; add the words to get the same result.

### Fixed — data left unmasked
- Fields with a label: `Прізвище: Петренко`, `Ім'я<Tab>Іван`, `По батькові |
  Петрович`, `Звання: сержант` — one word after a label was never masked,
  because a name was looked for as two or three words, and a rank only next
  to a name. With a tab or a table bar the label itself was masked as a
  surname and the value as a first name. The value is now masked in the role
  its label names; a surname after the label of a person (`Виконавець:
  Коваль`, `Склав — Петренко`) too.
- JSON: a value under a key that names its role — `surname`, `last_name`,
  `прізвище`, `first_name`, `ім'я`, `patronymic`, `middle_name`, `rank`,
  `звання` — stayed open when it was a single word. Under the key `name` only
  a known first name is masked.
- A surname and a first name broken by a line end (`сержанта Петренка` /
  `Івана медаллю`, `Коваль` / `Тетяна прибула`, a name written one word per
  line): the part on the other line stayed open, or both did. The lines are
  joined when the first name is a known one and its case fits the surname
  and the rank in front of it.
- `ВРУЧИТИ ГРАМОТУ ОЛЕГУ ПЕТРОВИЧУ ПЕТРЕНКУ`, `ГРАМОТА ОЛЕГУ ПЕТРОВИЧУ
  ПЕТРЕНКУ`: the word before the first name was masked as the surname, and
  the surname after the patronymic stayed open. The word before the name is
  not the surname when it is the object of the verb in front of it or stands
  in another case than the name.
- The start of a range of dates without a year — `з 01.03 по 10.03.2024`,
  `01-10.03.2024`, `з 5 по 15 березня 2024 року` — stayed open and exact.
  The range is masked as one value; its start moves by as many days as its
  end.
- `майстер-сержанта Чорновола | МАР'ЯНЕНКА Валентина Георгійовича`: the
  surname after the rank got the mask of a first name; in `прапорщику
  КАПУСТІ;Емма КАПУСТА` the second surname was masked as a patronymic.

### Fixed — one person, one mask
- Surnames whose first letters change between cases — `Кіт` / `Кота`,
  `Швець` / `Шевця` — and `Лебідь` / `Лебедя`, `Ільїн` / `Ільїним` got a
  different mask stem for the nominative and for the other cases. With the
  nominative in the document all forms now take its mask (`Кота` → `Кі…`).
- The case forms of a double surname without its nominative in the document
  (`Квітки-Основ'яненка`, `Квітці-Основ'яненку`) got different stems.
- `Кирил` and `Кирилом` (one first name with two nominatives, `Кирил` and
  `Кирило`) got different mask names. So did the forms of a first name in a
  document that uses up the names on its letter (`Юліана` → `Юстина`,
  `Юліані` → `Олені`): a form now takes the mask another form of the same
  name already has.
- `ст. сержант Петренко` was masked as `ст. старший сержант …`: the
  abbreviation stayed and the rest became a rank of two words. `ст.`, `мол.`
  and `гол.` before a rank are the first word of that rank; the mask is a
  full rank and unmasking gives the abbreviation back.

### Fixed — ranges of dates
- `з 01.03.2024 по 10.03.2024`: each date was shifted on its own, so the
  masked range could run backwards (`з 19.03.2024 по 03.03.2024`). Two full
  dates joined by `по`, `до` or a dash are shifted together.

### Fixed — unmasking of edited text
- A number masked as a single digit (`№ 2` → `№ 1`) was confused with other
  numbers added to the masked text — line numbering `1.`, `2.` first of all:
  the added `1.` was restored as the number of the order. When a mask made
  of digits stands both right after `№` (or further in a list of numbers)
  and elsewhere, only the occurrences in the place of a number are restored.

### Fixed — text changed where there is no personal data
- Words in Latin letters (`Instance Tracking`, `Data Masking System`,
  `GitHub Actions`) were masked as a name, with masks that mixed two
  alphabets. Latin words are a name only when one of them is a
  transliterated first name (`Petrenko Ivan`).
- `ТАЄМНО Головнокомандувачу Збройних Сил`, `Командувачу Сухопутних військ`
  at the top of a document were masked as a surname with a first name.
- `Посада: командир` on the line after a rank: the label was masked as a
  surname.

### Changed — development tools
- `python -m fuzz layout` also makes cards of a person with labelled fields;
  `numbers` makes ranges of dates and checks their start; `morph` accepts
  the first letters of the nominative for a surname whose letters change.
  On 1500 documents (seed 1) version 3.2.3 gives: `layout` — 1044 words left
  open, 323 labels changed and 302 ranks left as they are; `numbers` — 533
  ranges with the start open or after the end; `morph` — 24 surnames with
  two masks. This version gives none of them.

### Still open
- Rank abbreviations with a hyphen (`к-н`, `л-т`, `п/п-к`) are not
  recognised as ranks.
- A text range with a capitalised month (`з 5 по 15 Березня 2024`) is masked
  as before: the end only.
- The mask of a first name keeps its first letter, so in a document with
  several people it can be the real first name of another of them, and two
  similar names (`Юлія`, `Юліана`) can share one mask.
- Phone numbers, IBAN and e-mail addresses are not masked: there are no
  such data types yet.

## [3.2.3] - 2026-12

Patch release with what was found while checking the 3.2.2 release files,
and with a new fuzzer written for it: names in text copied from tables and
forms. It fixes names that stayed open right after a number or on a line
next to another name, the letter index of a number that was not restored,
and two dates or two brigades of a document getting the same mask. All of
it is present in 3.2.2 and earlier versions.

### Compatibility
- Mappings made by earlier versions are unmasked as before.
- Masks are the same as in 3.2.2 except in the cases below: 3 of the 617
  documents of the test corpus are masked differently, and all 617 are
  restored exactly.

### Fixed — data left unmasked
- A name typed right after a number (`№430Петру  Сергійовичу`,
  `12Петренко<Tab>Іван<Tab>Петрович`, `№5Петренко | Іван | Петрович`,
  `22.10.2004Іванов Петро` with `Іванович` on the next line) stayed open —
  its first word or the whole name — when the words were separated by
  anything but a single space: several spaces, a tab, a no-break space, a
  table bar or a line break.
- A line that starts with its own first name and patronymic was joined to
  the last word of the line above, as if that word were its surname
  (`капітаном Поліщук` / `Ірині Петрівні ЛИТВИН`, `Литвин Віталій` /
  `Віталія Сергійовича Литвина`): the surname of one of the two lines stayed
  open. The lines are kept apart when the line above ends with a surname and
  a first name, when the rank or the surname above stands in another case
  than the patronymic below, or when the surname of the line below shows in
  the way it is written (capitals after a regular-case name, table cells).
  A name wrapped to the next line (`капітана Петренка` / `Івана Івановича`)
  is joined as before.
- `Мельнику Юрію` on two lines one after another: the surname of the second
  line was masked as the patronymic of the first, and the first name after
  it stayed open. Two lines are joined over a patronymic only when the word
  is one.
- `Білого Олександра`, `Білого Валерія`: a first name whose form is also the
  nominative of another name (`Олександра`, `Валерія`) made the engine drop
  the whole name after a surname such as `Білого`. The mask is a man's name
  in the same case.

### Fixed — unmasking did not restore the original
- `наказ №123ДСК Міністерства оборони`, `№12ВИХ Начальнику штабу`: the
  letter index of a number, typed before a capitalised word, was masked
  twice — as a part of the number and as a surname — and unmasking gave
  back neither.
- `№5ХМАРИ ВІТАЛІЯ БОГДАНОВИЧА`, `№430МОРОЗ | Ользі`: a surname in capitals
  typed right after a number was taken for the letter index of the number
  and not restored. One rule now decides for the number and for the name:
  capitals after `№…` are the start of a name when they are a word of four
  or more letters with a vowel and a first name or a patronymic follows;
  otherwise they are the index. A rank there (`№5майор Коваль`) is masked as
  before.

### Fixed — one value, one mask
- Two dates of a document could get the same mask: a date is shifted by up
  to 30 days, so two dates of one month met often (in a third of the test
  documents with eight dates of one month). The same for two brigades
  (`40 окремої механізованої бригади` and `66 окремої механізованої
  бригади`) and for two dates written with the name of the month. Unmasking
  told them apart only by the order of occurrences, so after the lines of
  the masked text were moved it swapped them. A mask already given to
  another date or brigade of the document is not used again.

### Fixed — text changed where there is no personal data
- A Cyrillic word without a vowel (`ДСК`, `ДШВ`, `МВС`) is an abbreviation
  and never a surname: `наказ ДСК Міністерства оборони` was masked as a
  surname with a first name. Such an abbreviation no longer needs a line in
  `exclusions.abbreviations`.
- The first word of a line (`Each occurrence…` under `### Instance
  Tracking`) was masked as the patronymic of two capitalised words on the
  line above.

### Added — development tools
- `python -m fuzz layout`: names right after a number and with tabs, wide
  spaces, no-break spaces or table bars between the words, next to numbers
  with a letter index before official text. On 1500 documents (seed 1)
  version 3.2.2 leaves 2233 words open, does not restore 70 documents and
  changes 70 lines without personal data; this version — none.
- `python -m fuzz edits` also makes documents with many dates close to each
  other: 20 masks shared by two dates on 1500 documents (seed 1) in 3.2.2,
  none now.

## [3.2.2] - 2026-12

Patch release with the results of the sixth and seventh bug hunts after
3.2.1. It fixes names and ranks that stayed open (first names that look like
other words, a first name with a SURNAME in quotes, the rank written as
`капітан 1 рангу`), text that was not restored (`--re-mask`, masked text
edited before unmasking, names and ranks typed right next to numbers), and
one person getting several different masks in a document. A release no
longer needs a tag made by hand, and the fuzzers used in the bug hunts are
part of the repository.

### Compatibility
- Mappings made by earlier versions are unmasked as before, with two
  corrections described below: a `--re-mask` chain written by 3.2.0–3.2.1 is
  now restored fully, and an occurrence of a mask that the mapping does not
  count is restored when the mask has one original.
- Masks change in more documents than in the previous patch releases (78 of
  the 617 documents of the test corpus): a document no longer gives one mask
  to two different values, a first name gets the same mask in capitals and
  in regular case, `Name Surname` pairs get a name mask and a surname mask
  in the right places, and all case forms of a surname share one mask stem.
  Where none of this applies, masks are the same as in 3.2.1.
- `Доповів Юлія ПЕТРЕНКО`, `Виконавець Олег КОВАЛЬ`: a first name with a
  SURNAME in capitals is a complete name, and the word before it is no
  longer masked as a surname. The surname now gets a surname mask (it used
  to get the mask of a patronymic).
- A rank whose words stand in different table cells (`капітану 2-го|рангу`)
  is no longer masked: it could not be restored.
- `повагою` and `рангу` are added to the words that are never part of a
  name (`dictionaries.non_name_words` in `config.yaml`). A private copy of
  that list needs the same words to give the same result.

### Fixed — data left unmasked
- A first name whose form looks like another kind of word made the whole
  name stay open: the genitive of names in `-ита`, `-ата`, `-іта`
  (`Рапорт Петренко Маргарити Іванівни`, `Коваля Микити Петровича`, `Ренати`,
  `Злати`) was taken for an infinitive, the dative `Пахому` for an
  adjective, the vocatives `Серафимо` and `Іполите` for verbs. A known first
  name is now a name in every case form.
- The first name `Ян` is two letters long, and words shorter than three
  letters were never part of a name: in `Орел Ян Артемович` the first name
  and the patronymic stayed open. A known first name of two letters is now
  accepted.
- A surname right after a rank that looks like an infinitive
  (`сержанта Лопати Івана Петровича`) left the whole name open.
- The mask of a first name could be another spelling of the same name
  (`Сергей` masked as `Сергій`). Such a candidate is no longer used.
- The rank written as in the law, without `-го` (`капітан 1 рангу`,
  `капітана 2 рангу`, `КАПІТАНУ 3 РАНГУ`), was not recognised and stayed
  open. It is now the same rank as `капітан 1-го рангу`; the spelling of
  the document is kept in the mapping (`"exact"`) and comes back exactly.
  3.2.0 and earlier ignore that key and restore such a rank with `-го`.
- First name and SURNAME in quotes (`Доповів "Юлія ПЕТРЕНКО"`,
  `відповідальний „Галина ПЕТРЕНКО“`, `«Ярослав ПЕТРЕНКО»`): the first name
  stayed open, and so did the surname unless it was masked elsewhere in the
  document. Two capitalised words in quotes without a known first name are
  still a title (`«Золота Зірка»`).
- Lines that start with `Згідно…`, `Відповідно…` or `На підставі…` were
  parsed only when they had a rank or a patronymic. A known first name next
  to a surname is now enough: `Згідно з рапортом Петренка Івана`,
  `згідно з рапортом «Олена СИДОРОВА»`. Legal preambles without a person
  (`Згідно з Указом Президента України`) are left as they are.
- A lone surname after a rank followed by another person's full name
  (`старший матрос Хмара, Мельник Сергій Іванович`,
  `старший сержант ГНАТЮК | БІЛИЙ Ярослав Дмитрович`, or the same across a
  line break): the three words after the rank were taken for one name, the
  second surname was masked as a first name, and the patronymic stayed
  open.
- `Дорошенко Максим<tab>Максим ДОРОШЕНКО` after a rank: the second first
  name was masked as a patronymic and the SURNAME after it stayed open.
- A name after a slash that follows a number
  (`наказ № 12/Петренку Івану Петровичу`) and a first name after a dash
  glued to initials (`Мороз Д.Д.—Дмитро МОРОЗ`) stayed open.
- `З ПОВАГОЮ М.І. БОНДАР` in one line: the word before the initials was
  masked as the surname, and the surname after them stayed open.

### Fixed — one person, one mask
- `Іван Петренко`, `Ренаті Коваль`, `ЮХИМ ПЕТРЕНКО` (first name first, no
  patronymic): the first name was masked as a surname and the surname as a
  first name, so the same person had other masks than in
  `Петренко Іван`. A known first name followed by a word that is not one is
  now the first name.
- A first name in capitals and the same name in regular case (`ЮХИМ` in a
  heading, `Юхима` in the text) got two different mask names.
- The case forms of many surnames got unrelated masks, so one person had
  several surnames in the masked text: `Вовк` / `Вовка`, `Сорока` / `Сороки`
  / `Сороці`, `Сало` / `Сала`, `Гай` / `Гая` / `Гаєм`, `Палій` / `Палія`,
  `Кравець` / `Кравця`, `Заєць` / `Зайця`, `Орел` / `Орла`, `Садок` /
  `Садка`, `Кисіль` / `Киселя`, the second part of `Дорошенко-Ґудзь` /
  `Дорошенку-Ґудзю`, and `Коваль` / `Ковалю` when the dative came first.
  When the nominative of the surname stands in the document, every other
  form now takes the stem of its mask, in whatever order the forms appear.
  Still not linked: `Швець` / `Шевця` and `Кіт` / `Кота`.
- `майор Коваль<tab>Марко КОВАЛЬ`, `Ткач Йосип|Ткачем Йосипом Леонідовичем`,
  `Скляр Данна,СКЛЯР ДАННИ САВІВНИ`: the surname of the next person in the
  line was masked as the patronymic of the first one.

### Fixed — unmasking did not restore the original
- `--re-mask N` (since 3.2.0): each pass of the chain lost the note that
  occurrences of a mask are counted regardless of letter case. A mask that
  stood in the text both in regular case and in capitals (a surname in a
  heading and in the text) was restored wrongly, and the document did not
  come back. New chains keep the note; chains written by 3.2.0–3.2.1 are
  read correctly.
- Masked text that was edited before unmasking — a line repeated, a name
  mentioned once more: an occurrence beyond those counted in the mapping
  stayed masked. It is now restored whenever the mask has one original.
- Two different values of a document could get the same mask: two ranks
  (`капітан-лейтенант` and `молодший лейтенант`), two case forms of a first
  name (`Людмили` and `Людмилі`, `Іване` and `Івану`), two first names or
  patronymics, two pairs of initials, two numbers. Only the order of the
  text told them apart, so after lines of the masked text were moved they
  were restored the other way round. Masks are now distinct within a
  document as long as a free one exists.
- A word of the document that stays open could become a mask when a quote
  mark, a backtick or a hyphen followed it in the text — and unmasking then
  replaced that word too. This is how the changelog of this project, which
  quotes masks, failed to round-trip.
- A rank in quotes whose mask was shared with another rank was restored as
  that other rank; such a rank is now left as it is.
- `Н.СТАРШОГО ЛЕЙТЕНАНТА`: the first word of the rank was masked as a
  surname with an initial. `Сержанту СТАРШИЙ`: with the surname `Старший`
  known, the first word of a rank mask (`Старшому сержанту`) was masked as
  that surname. `№БР-174/99-К/П.К. Андріївну`: the initial was taken for the
  letter index of the number.
- A first name typed right after a number (`№430Петру Сергійовичу`) was
  taken for the letter index of the number and then masked again as a name;
  the number came back wrong. A letter index is now only capitals or only
  small letters (`№ 45-ОС`, `№ 123дск`, `№ 12/ОКП`). An initial after a
  slash (`№БР57-К/І.Литвина`, `№БР908-К/Б. Василівну`) is not an index
  either.
- A rank whose first word is glued to the text before it
  (`2047/старший матрос`, `М.О.—старшим матросом`): only the last word was
  masked, and the two words together were read back as another rank.
- A word that forms a longer rank with the mask (`старший капітан` masked
  as `старший лейтенант`) made the rank unrecoverable. Such a mask is no
  longer chosen.
- A rank at the end of a line right after another rank
  (`капітана 3-го рангу СТАРШОГО ЛЕЙТЕНАНТА`): its first word was masked as
  a surname, and the rest of it was later taken for the mask of another
  rank.
- A word of a rank of several words was taken into a name
  (`Морозу Головному майстер-сержанту`): the rank lost its first word.
- `підполковнику медичної служби юстиції`: the second service phrase
  disappeared from the masked text.
- A capitalised word in the name of a brigade (`5 Бригади Василю
  Петровичу`, `2 БРИГАДИ`) was masked as a surname or a first name, and the
  brigade number was not restored.
- The mask of a number with letters could be equal to such a number left
  open in the text (`капітану 3-го рангу … наказ № 4-го` masked as
  `№ 3-го`): the wrong occurrence was restored.
- A mask was found inside a word that continues after an apostrophe: with
  the mask `Любов` in the mapping, `Любов'ю` in the text got another
  person's name. On the masking side, `Ю.Мар'яниВасильович` (words glued
  together) no longer has `Мар` masked as a surname.

### Fixed — command line
- Windows: `data-mask`, `data-unmask` and `data-masking-diagnose` crashed
  with `AttributeError` before reading their arguments when standard output
  was replaced by the calling program (a text buffer without an encoding, as
  Python's `redirect_stdout` gives). Such a stream is now left as it is; a
  console in another code page is still reopened in UTF-8.

### Fixed — installation hints
- The error shown when `--encrypt` is used without the `cryptography`
  package, and `docs/config-examples/README.md`, advised
  `pip install "data-masking[security]"` / `"data-masking[full]"`. The
  package is not published on PyPI, so that command installs nothing. They
  now say `pip install cryptography`, like the other messages do. The
  package itself is installed from the release files or from the source
  directory (`docs/INSTALL.md`).

### Changed — release pipeline
- A release no longer needs a tag made by hand. Running the Release workflow
  on `main` with the version (Actions → Release → Run workflow, field
  `version`, or the same through the API) builds everything, creates the
  release with all files, `SHA256SUMS` and the provenance attestation, and
  publishes it; GitHub puts the tag `vX.Y.Z` on the commit of the run at
  that moment. With the field left empty the run is a dry-run build, as
  before.
- Such a request is checked before anything is built
  (`.github/scripts/release_request.py`): the run must be on `main`, the
  version must be the one in `datamasking/_version.py`, the tag must not
  exist yet, and the latest CI run for the commit must be green. A release
  that is already published is never changed by such a run.
- Publishing from a tag (a release drafted in the GitHub form, or a pushed
  tag) works as before.

### Added — development tools
- The fuzzers that found the problems fixed in 3.1.x–3.2.x are now part of
  the repository: `python -m fuzz --help`, described in `fuzz/README.md`.
  They generate documents (realistic orders, numbers of every kind, names
  behind list markers and labels, random token soup, edited example
  documents, random combinations of the masking switches), mask and unmask
  them, and report crashes, hangs, text that is not restored exactly and
  data left open. A failing document is reduced to its smallest failing
  part. `DM_REPO=<path>` runs the same documents against another version,
  and `corpus` / `corpus-diff` show where two versions mask differently.
  The directory is not part of the wheel or the sdist.
- Four fuzzers look where the first ones do not: `morph` (every kind of
  surname, every known first name and a wide list of patronymics in every
  case — leaks, roles, one mask per person), `edits` (masked text with lines
  deleted, moved, repeated or marked up before unmasking), `files` (both
  command lines on files: line ends, encodings, JSON, `--encrypt`,
  `--re-mask`, `--only`) and `broken` (damaged mappings, files that are not
  text, arguments that make no sense — always an exit code, never a
  traceback).

## [3.2.1] - 2026-11

Patch release with the results of the fifth bug hunt after 3.2.0. It fixes
names and ranks that stayed open when a list marker, a label or punctuation
was typed without a space before them, occurrences that unmasking did not
restore next to a number sign or a digit, and words in mixed letter case.
Unmasking a large document is about three times faster.

### Compatibility
- Masks are the same as in 3.2.0 except where 3.2.0 left data open or
  masked part of a word (see below). Mappings made by earlier versions are
  unmasked as before.
- Where the mask of a rank cannot carry its spelling, the spelling is now
  also recorded in the mapping under `"exact"` (occurrence number → spelling
  in the document): a rank in unusual letter case (`Старший Лейтенант`,
  `старшому ЛЕЙТЕНАНТУ`), a feminine form whose mask has none, a rank with
  a look-alike Latin letter, and any rank not in lower case when
  `preserve_case` is `false`. 3.2.0 and earlier ignore the key and restore
  such a rank as they did before: in regular case and in the masculine form.

### Fixed — data left unmasked
- A list marker, a number or a label typed without a space before the name
  (`-Петренко Іван Петрович`, `•Петренко …`, `1)Петренко …`, `12.Петренко …`,
  `ПІБ:Петренко Іван Петрович`): the surname stayed open, and with initials
  (`-Петренко І.П.`) the whole name did. A rank after such a marker
  (`-майор Петренко`, `Звання:майор Петренко …`) was not masked.
- A name of two words in brackets or in Markdown emphasis
  (`(Петренко Іван)`, `[Петро БІЛИЙ]`, `**Петренко Іван**`,
  `_Петренко Іван Петрович_`), and a name in single quotes
  (`‘Петренко Іван Петрович’`, `'Петренко І.П.'`) stayed open or lost the
  surname. Two capitalised words in double quotes are still not taken for a
  name: they are more often a title (`«Золота Зірка»`).
- A line in capitals that ends with a colon was skipped as a heading even
  when it was a full name (`ПЕТРЕНКО ІВАН ПЕТРОВИЧ:`).
- Surnames with a capital letter after an apostrophe (`О'Коннор`,
  `Д'Артаньян`) were not recognised: the surname and the rank before it
  stayed open. All their case forms now share one mask stem.
- Two people in one line with a dash, a slash or a bracket between them and
  no spaces (`Ярошенко Олег Васильович—підполковнику Мельнику …`,
  `полковника Савчук Євген/Савчук Євген Олександрович`,
  `Коваль Тетяна Дмитрівна,майором Руденком …`,
  `Доповів [Петро БІЛИЙ]`): a patronymic or a first name stayed open, or
  nothing in the line was masked. In the first example 3.2.0 also dropped
  the dash and the rank from the masked text.
- `Сергій РУДЕНКО<tab>Василь ДОРОШЕНКО` (first name and SURNAME, twice): the
  second first name was masked as a patronymic and the second surname
  stayed open.
- `С.Б. Зінченко|Світлана ЗІНЧЕНКО`: a first name next to a surname already
  masked with initials stayed open.
- A surname already masked in the document stayed open where it stood alone
  in another case: `Мороза`, `Коваля`, `Ковалю`, `Ковалем`, `Бондаря`,
  `Ткача`, `Шамрая`, `Хмару` after `сержант Мороз`, `сержант Коваль` and so
  on. Only surnames in `-енко`, `-ук`, `-ов`, `-ський` and the like were
  found in every case.
- Text with decomposed letters (`й` and `ї` stored as two characters, as
  macOS and some PDF exports do): in `БОЙКОМ В.М.` only `КОМ` was taken for
  the surname, `Бойком В.М.` stayed open, and initials `Й.` were not
  recognised.
- A hyphen or a dash glued to the end of a name (`Петренко Іван Петрович-
  командир`) left the last word open.
- No space after the full stop of the previous sentence
  (`… вибув.Петренко Іван Петрович прибув`): the surname stayed open.
- When a name found by the line parser could not be located in the line, the
  rest of the line was skipped. Now only that word is skipped.

### Fixed — unmasking did not restore the original
- A number sign typed right after a word (`наказ№14дск`, `Наказ№5`,
  `123№БР456`): the number was masked and not restored.
- A word typed right after a number or a date (`22.10.2004Іванов Петро
  Іванович`, `28.02.1950капітану 2-го рангу Ткаченку`): the surname or the
  rank was masked and not restored. A mask made of letters is now found
  next to a digit or `_` as well; initials are still matched as whole words,
  so `2024р.` is never taken for a masked initial.
- A rank typed right after a colon, a slash, a full stop or a digit
  (`Звання:старший матрос Петренко …`, `посада/старший лейтенант …`,
  `1991старшого матроса …`) was taken without its first word. The mask could
  read `старший старший прапорщик`, and for `старший матрос` the rank was
  not restored.
- Initials next to something that is not a surname: in `П.ГРИЦЕНКОкомандир`
  and `Т.СавчукаОлегівні` part of the word was masked; in `буд. 12А.
  Петренко` and `№ 953-К.Миколаївни` a letter after a number was masked as
  an initial. Neither was restored. A letter glued to a digit or a hyphen is
  no longer an initial, and a surname after initials ends where the word
  ends.
- `наказ №764Сидоренко О.П.`, `№ 907/Поліщуку`: the surname was taken for
  the letter index of the order number. The index is at most five letters
  and ends where the word ends. In `БР208Капітану` the `К` was taken for the
  index `к`.
- A mask was masked again: in `Олег Лисенко<tab>Коваль П.П.` the surname
  masked with the initials became the “patronymic” of the two words before
  it, and unmasking returned the first mask.
- Words in mixed letter case came back in lower case or capitalised: a
  double surname in the place of a patronymic (`Анна Марія Петренко-Коваль`
  → `петренко-коваль`), a rank with each word capitalised or partly in
  capitals (`Старший Лейтенант`, `старшому ЛЕЙТЕНАНТУ`).
- A feminine rank form (`Капітанці`) came back masculine (`Капітану`) when
  every rank with a feminine form was taken and the mask had none.
- With `preserve_case: false` a rank in capitals or with a capital first
  letter came back in lower case.
- A rank in quotes lost the spaces inside the quotes (`«сержант »`).
- The mask of a first name could be a word that stays open in the document
  in the same case form: in `Івану сержанту Гриценку Ігорю` the name `Ігорю`
  was masked as `Івану`, and unmasking swapped the two. A rejected candidate
  is no longer offered again.
- The same rank twice in a row, at the end of one line and the start of
  the next (`… доповів старший лейтенант` / `Старший лейтенант Мороз Ігор
  Петрович`): the second `Старший` was masked as a surname and the rank of
  the person became `лейтенант`; in capitals the result did not unmask.
- A Latin letter that looks like a Cyrillic one inside a rank
  (`cтарший лейтенант` with a Latin `c`): only `лейтенант` was taken for the
  rank, `cтарший` was masked as a surname, and the rank came back as
  `старший старший прапорщик`. The rank is now recognised, and its spelling
  is kept under `"exact"`.
- `матросом …БР 123`: `БР` after an ellipsis was masked as a surname, and
  the number was not restored.

### Performance
- Unmasking a large document is about three times faster (2000 lines with
  300 people: from about 1.5 s to 0.45 s). Masks are grouped by their first
  character, so a mask made of letters is never tried in the middle of a
  word, and rank forms that do not occur in the text are skipped. The
  occurrences found are the same.

## [3.2.0] - 2026-11

Minor release with the results of two bug hunts after 3.1.21. Most changes
are fixes: data that stayed open in tables, in text copied from Word, PDF or
web pages, and in many forms of dates and numbers; occurrences that unmasking
did not restore; tracebacks and unsafe file handling on the command line.
Masks of the same document now differ from 3.1.21, and new mappings record
how occurrences are numbered. Mappings from earlier versions are unmasked as
before.

### Compatibility
- Masks differ from 3.1.21 for the same input. All case forms of a surname
  now share one synthetic stem. Names are found in more places (CSV cells,
  words with invisible characters). Some numbers and dates are masked
  differently. Unmasking depends only on the mapping, so mappings made by
  earlier versions still restore exactly.
- New mappings contain `"instance_case": "insensitive"`. Unmask them with
  3.2.0 or later: 3.1.21 and earlier ignore the key and can leave an
  occurrence unrestored when two masks differ only in letter case.
- `data-unmask` now rejects a JSON file without `mappings` and a mask with
  no letter or digit. `--log-file` naming the input, the output or the
  mapping is a usage error (exit code 2).
- New in the Python API: `rank_data.RANK_DATIVE_OVI` and the case name
  `dative_ovi` in `RANK_TO_NOMINATIVE`, for the dative in `-ові`
  (`майорові`). `RANK_DECLENSIONS` is unchanged.

### Fixed — data left unmasked
- Tables exported from Excel as CSV (`Петренко Іван Петрович;сержант;1234567890`,
  `Петренко;Іван;Петрович;сержант`): a `;` with no space after it now
  separates cells like `|` does, so the name, the rank and the patronymic
  in the last cell are masked. Before, the patronymic glued to the next cell
  stayed open. A `;` followed by a space still ends a name, as in prose.
  CSV cells separated by a comma with no space (`Петренко,Іван,Петрович,сержант`)
  and quoted cells (`"Петренко";"Іван";"Петрович"`, `"Петренко","Іван"`) are
  read the same way; before, such names stayed open. A comma followed by a
  space still ends a name.
- A surname with an invisible character inside it (a soft hyphen, a
  zero-width space or joiner, a byte order mark left in the middle of joined
  files — common in text copied from Word, PDF or web pages), or with `‘` or
  `` ` `` typed for the apostrophe (`ДЕМ‘ЯНЧУК`, `П`ЯТНИЧУК`), could stay
  partly or fully open, and its occurrences were not restored by unmasking.
  Such characters are now part of the word wherever names are searched, the
  mask is made from the word without them, and the mapping keeps the
  spelling of the document.
- Dates after `законодавства`, `законних` or a law mentioned earlier in the
  sentence (`на підставі закону, рапорт від 01.02.2025`) were taken for the
  date of a law and stayed open. A date is kept only right after the name of
  an act: its number, `України`, a quoted title of any length and a line
  break may come in between, a comma may not. The date of a law with a long
  quoted title, or with `від` on the next line, is now kept as well; before
  it was shifted.
- `БР566` and `БР: 566` stayed open; `БР 566` and `БР-566` were masked.
- In a list of order numbers (`накази № 12, 13 та 14`) only the first number
  was masked.
- `наказ № 15.01.2025`: the day was masked as an order number, and the month
  and year stayed open. It is now masked as a date.
- Unit numbers written with a non-breaking space or a hyphen
  (`в/ч А 1234` with a non-breaking space, `в/ч А-1234`) stayed open.
- With `--only passport` (or the military ID type turned off), old passports
  (`АА123456`, `АА 123456`) stayed open: they were masked only as military IDs.
- Text dates in single quotes (`'28' вересня 2025`, `‘28’ вересня 2025`)
  were not recognised.
- A Latin letter that looks like a Cyrillic one inside a name (`Ярoслав`
  with a Latin `o`, typical of text pasted from elsewhere) made the name
  unrecognised. Its mask could then be the real name (`Ярослав`), and a
  surname in an oblique case next to it (`Литвином`) stayed open. Names and
  patronymics are now analysed with such letters read as Cyrillic; the
  mapping keeps the original spelling.
- Ranks followed by `запасу` or `резерву` (`майор запасу Петренко …`) and
  ranks in the dative ending in `-ові` (`майорові`, `солдатові`,
  `старшому лейтенантові`) were not recognised and stayed open next to a
  masked name. The `-ові` form gets a mask that has the same form.
- After a rank at the end of a line, a rank at the start of the next line
  (`… капітаном` / `СТАРШИЙ ЛЕЙТЕНАНТ ПИЛИП'ЮК …`) had its first word masked
  as a surname, also inside the rank's mask (`СТЕМИЙ СТЕМИЙ ПРАПОРЩИК`). A
  rank of several words right after another rank is now the person's rank.

### Fixed — unmasking did not restore the original
- When two values got masks that differ only in letter case (a patronymic
  first seen in a line in capitals, `ГОРДІЇВНИ`, and another one,
  `Гордіївни`), one occurrence was not restored: masking numbered the
  occurrences by the mask's case at its first use, while the text shows the
  mask in the case of each occurrence. Occurrences are now numbered
  regardless of case, and new mappings say so (`"instance_case":
  "insensitive"`); mappings from earlier versions are unmasked as before.
- A double surname that also appears in a line in capitals came back in
  capitals in an ordinary line (`ДОРОШЕНКУ-ҐУДЗЮ` instead of
  `Дорошенку-Ґудзю`); the case of each part is now taken from the text.
  A double first name came back with a lower-case second part
  (`Анна-марія`).
- In a long order that mentions many ranks without names, a rank's mask could
  equal one of those open ranks: only the neighbours two steps up or down
  were tried. Unmasking then replaced the open rank (`доповіла капітану роти`
  came back as `майору`). The nearest free rank of the hierarchy is now taken.
  When every rank of the hierarchy is open in the document, the rank is left
  as it is rather than masked with a rank that unmasking would confuse.
- A one-digit order number (`наказ № 5`) in a document with open numbered
  items 1–9 got a mask equal to one of the item numbers, and unmasking
  swapped them. Such a number now gets a two-digit mask when every one-digit
  mask is taken.
- A text date with no space before the month (`«28»вересня 2025 року`,
  `28вересня 2025`) was masked but not restored.

### Fixed — older mapping files
- A v2.0 mapping (entries without `instances`) restored nothing, with exit
  code 0 and no warning. Such an entry now restores every occurrence of its
  mask.
- Ranks in v2.0 mappings were never restored; they now are, as for 2.1+.
- A mapping without a `version` key was read as v1 and restored nothing; its
  format is now taken from its structure.
- v1 mappings (plain `"original": "mask"` pairs) were restored by replacing
  one mask after another. A restored value that was itself another mask was
  replaced again (`Сидоренко` → `Петренко` → …), and a mask was also found
  inside longer words (`Петро` inside `Петрович`). They are now restored in
  one pass, whole words only.

### Fixed — masks
- The case forms of one surname in a document now share one synthetic stem
  (`Коваль`/`Коваля`/`Ковалем` → `Ковар`/`Коваря`/`Коварем`), as the
  documentation promises. Surnames declined like nouns ending in a consonant
  (Коваль, Ткач, Бондар, Мороз, Ґудзь) got a different stem in each case:
  their case endings match those of surnames ending in `-а`/`-я`. A form now
  takes the stem of another form already masked in the document. The `-ин`
  and `-ін` families also cover `Литвином`, `Литвинові` and `Кузьміним`.
  A bare surname ending in a consonant gets a mask ending in a consonant
  where possible.
- Surnames declined like soft adjectives (`Задорожній`, `Задорожнього`,
  `Задорожньому`, `Задорожнім`, `Задорожня`, `Задорожньої`) got a different
  stem in each case, and `Задорожнім` lost its ending. Feminine adjective
  surnames in the dative (`Головатій` next to `Головата`, `Головатої`) also
  got a different stem. They now share the stem of the other forms; a soft
  ending stays soft only after `н` (`Задаштого`, not `Задаштього`).
- Text dates kept the day when the shift went past the 1st or the 28th
  (`1 березня` → `1 …`, `28 вересня` → `28 …`); the shift now goes the other
  way.
- `У 2025 році`, `В 2024 р.`, `А 2000 грн` were masked as military unit
  numbers (`У 9309 році`). A letter and four digits with a space between them
  are now a unit number only after `в/ч` or `частина`; `А1234` is always one.
- A surname mask could contain the apostrophe `ʼ` (U+02BC) from the name
  dictionary. A document in cp1251 with such a mask then failed to save.
  Surname masks now use the ASCII apostrophe, as name masks already did.

### Fixed — Python API
- `data_masking` (compatibility module): `MASK_NAMES = False` left surnames
  and patronymics masked, and `MASK_DATES = False` left text dates masked;
  they now switch the related flags too, as the configuration does.
  `MASK_SURNAMES`, `MASK_PATRONYMICS`, `MASK_DATE_TEXT` and
  `MASK_DOCUMENT_NUMBERS` can be read and set.
  `apply_filter_to_globals(f, data_masking.__dict__)`, as its docstring
  suggested, had no effect; it now sets the engine's flags.
- `tools.mask_name_direct`, `mask_patronymic_direct` and `mask_value` for
  names and patronymics assumed a male name unless told otherwise
  (`Марія` → a male name). The gender now comes from the value, as in
  `data-mask`. `mask_value("", "name")` no longer fails.
- `generate_password(ensure_variety=True)` could leave out a character class
  (about one short password in ten). A length below 1 is now an error instead
  of an empty password, and the generator's `-l 0` / `-n 0` are rejected.
- `MappingChain.get_chain_mapping(a, b)` forward was off by one pass
  (`(1, 2)` mapped the original text, not pass 1, to pass 2).
  `ChainUnmasker` restored nothing for a chain whose passes have no `"pass"`
  number, or after `chain.passes = [...]`. `MappingChain.from_dict` no longer
  changes the dictionary it was given.

### Fixed — command line
- `--only ,` (an empty list) enabled every type; an empty `--only` or
  `--exclude` list is now an error (exit code 2).
- `--log-file` naming the input file, the output file or the mapping wrote
  log lines into it: into the original document (they then appeared in the
  masked output) or into the mapping (an encrypted mapping could no longer be
  decrypted). This is now an error (exit code 2).
- `data-unmask` accepted any JSON object as a mapping (a configuration file,
  `{}`, the masked JSON itself) and reported success. A file without
  `mappings` is now rejected, as is a mask that is only spaces or punctuation
  (unmasking inserted originals between words) and a malformed legacy
  `re_mask_passes` key (a traceback before).
- A mapping saved by an editor with a UTF-8 byte order mark is now read.
- A mapping larger than 100 MB could not be read even with a higher size
  limit in the configuration, so a long `--re-mask` chain could not be
  unmasked. The limit for a mapping is now 30 times the configured input
  limit.
- In automatic mode (no masked file given) `data-unmask` ignored `-o` and
  `--map`; they now apply.
- `base64`, `hex`, `rot13` and other codecs that are not text encodings, in
  the configuration or in the mapping, gave a traceback; they are now a
  configuration error. JSON nested too deeply to process is an error too
  (exit code 1), not a traceback.
- `-o` naming a directory said to use `--force`; it is now an error saying
  that it is a directory. `-o` in a directory that does not exist failed only
  after all the masking; `data-mask` now checks it first.
- A forged encrypted mapping (format 2) could ask for scrypt parameters that
  take about a minute of computing before the wrong-password error; such
  parameters are now rejected.

### Performance
- Text dates were searched with a pattern that took quadratic time on long
  runs of spaces or empty lines, in masking and unmasking (80 000 spaces in a
  document: about 4 minutes).
- Files whose lines end in a carriage return only (old Mac files) or in
  U+2028 / U+2029 were processed as one long line, tens of times slower; their
  lines are now processed one by one.

## [3.1.21] - 2026-11

### Fixed — names left unmasked
- A full name before a rank that is followed by more words was not masked
  at all: `Петренко Іван Іванович доповів капітану про виконання.`,
  `Петренко Іван Іванович, 1990 р.н., солдат за контрактом`. The parser
  looked for a name only after the first rank of the line.
- A line break inside a name left part of it open: the surname in
  `Петренка\nІвана Івановича`, the patronymic in `Петренка Івана\nІвановича`,
  `Шановний Віталію\nРомановичу!`, the rank in `старшого сержанта\nПетренка …`.
  Such lines are now parsed together, and the line break stays where it was.
- Initials and a surname on adjacent lines (`… Л.І.\nКоваль`,
  `Петренко\nО.П.`) are masked; one initial at the end of a line
  (`Додаток А.`) is still not taken for a name.
- In a run of initials and surnames (`Ю.А. Зінченко Н.І. Савчук`) only the
  middle pair was masked, and `Ю.А.` and `Савчук` stayed open; the masker now
  takes the set of matches that covers the most names.
- A double surname in capitals with initials (`ПЕТРЕНКО-КОВАЛЬ І.М.`) kept
  one part open; a surname in capitals with an apostrophe (`ПИЛИП'ЮК О.І.`)
  was not masked.
- The surname stayed open after a heading in capitals (`ВИТЯГ З НАКАЗУ
  Коваль Сергій Васильович`) and for an adjective surname in an oblique case
  (`Рапорт Білого Ярослава Миколайовича`).
- `Шановна Любове Андріївно!`: the vocative `Любове` was not recognised, so
  the name got a surname mask and the patronymic a male name.
- A name in brackets, slashes or asterisks (`(Петренко Іван Петрович)`,
  `/Петренко І.П./`) kept the surname open, masked the name as a surname and
  dropped the closing bracket from the masked text. The rank in
  `(сержант Петренко)` was not masked either.
- An infinitive opening an order item was taken for a surname when no
  patronymic followed: `Видати Петренку Івану` became
  `Вильчи Павлу Хомович`, with the surname masked as a first name.

### Fixed — numbers left unmasked
- A mask could equal the original, and the number stayed open. Masks of
  military IDs change two digits out of six, so about one ID in a hundred
  (`АА 585285`) was not masked. A one-digit BR number (`№5дск`) was not
  masked one time in ten. Passport numbers, tax numbers (ІПН) and military
  units were also affected, more rarely. Each of these masks is now
  regenerated until it differs from the original and from the open text.
  Masks that already differed stay the same as before.

### Fixed — unmasking did not restore the original
- A rank `… медичної служби` masked as `генерал-майор медичної служби` was
  not restored (the unmasker found `майор медичної служби` inside it).
- A rank written with a non-breaking space, a tab or several spaces between
  its words (`старший майстер-сержант`) came back with a plain space when
  the mask had a different number of words. The mask now keeps the number of
  words, so the separators carry over and back.
- A rank broken across lines (`старшого\nсержанта`) came back joined with a
  space; the line break is now restored. `normalize_broken_ranks()` itself
  is unchanged.
- An open rank `… медичної служби` (one without a name) could become the
  mask of another rank, and unmasking then replaced it.
- A patronymic before initials (`Мороз Ольги Богданівни Л.А. Мороз`) was
  masked as a surname and then masked again.
- Two different forms with the same mask in one line (`Іване` and `Івану`
  both masked as `Ігорю`) were restored the wrong way round: masks in a line
  are now recorded in text order.
- A brigade number broken across lines lost the rest of its name in the
  masked text (`60 окремої\nмеханізованої бригади` → `30 окремої`).
- JSON files: unmasking counted the occurrences of each mask anew in every
  string, while masking numbers them across the whole document. When two
  different values in different strings got the same mask (`№ 2` and `№ 6`
  both masked as `№ 4`), the second one came back as the first. Masking also
  checked a new mask only against the open words of its own string. Both now
  treat all the strings of a file as one text.
- An order number mask could equal part of an open number (`№ 2` masked as
  `1` next to `п. 1.2`), and unmasking gave its value to the wrong place.
- A naval rank after `*` or `/` (`*старший матрос Кравченко …*`) was masked
  without its first word, and the result (`*старший моряк`) was not restored.
- A text date with a capitalised month came back in lower case
  (`06 Жовтня 2025` → `06 жовтня 2025`). A month in capitals is now masked in
  capitals and restored in capitals too. The end of a longer number was taken
  for a day (`123 травня 2025` masked as `125 серпня 2026`) and was not
  restored.
- A value listed in `exclusions.always_mask` or matched by a custom pattern
  with `action: mask` was masked once more as a surname (`сержант Сокіл` →
  `Цуліж` → `Цулій`), and unmasking returned the first mask instead of
  `Сокіл`. A custom pattern such as `[A-Z]{3,}` also matched the placeholder
  of a protected phrase, which then disappeared from both texts.

### Fixed — configuration
- `exclusions` (words, phrases, always_mask, remove) now match every
  apostrophe: `Дем'ян` in the list also covers `Дем’ян` and `Демʼян`. Before,
  `always_mask` left those spellings open, and `phrases`/`words` did not
  protect them.
- `config_local.example.yaml` set every `exclusions` list to `[]`. A copy of
  the template therefore erased the lists from the shared `config.yaml`,
  `always_mask` included. The template now uses `null`, which keeps the
  shared value.
- `config.yaml` and `config_example.yaml` set `validation.max_name_length: 50`,
  so with them a longer double surname stayed open, while without a
  configuration it was masked. The value is now `null` (no limit), and masks
  with the shared file are again the same as without it.
- An environment variable with an unknown boolean word turned the option off:
  `DATA_MASKING_ENCRYPT_OUTPUT=y` wrote a plaintext mapping even with
  `encrypt_output: true` in the file. Such a value is now skipped with a
  warning, like an invalid number.
- `DATA_MASKING_PRESERVE_CASE` lost to `masking_rules.preserve_case` from the
  file; the environment now wins, as for every other key.
- `router_rules.skip_types` / `only_types` in a file made the same file's
  `masking_rules.enable_*` switches ignored. Both now apply: a type is masked
  only when neither turns it off. `--only` / `--exclude` on the command line
  still override `enable_*`.
- `security.password_generation: "false"` (a quoted string) was ignored and
  replaced the whole section. It is now read as a boolean, and any other
  string is an error.
- A fractional value of an integer key (`hash_digest_size: 2.9`) was cut down
  silently; it is now an error.
- With `--re-mask N`, the count of matches left open by a custom pattern with
  `action: warn` was multiplied by N.
- An empty section (`exclusions:` with only comments, `masking_rules: {}`)
  was reported as a key with no effect, and `strict_mode` stopped the run.
- Configuration errors that ended in a traceback now give a message and exit
  code 1: `system.hash_algorithm` in capitals (`SHA256`), `backup_suffix`
  with a path separator, `logging.level` that is not a string, and a section
  key that is not a string (YAML `on:`, `yes:`, a number). An unknown
  `logging.level` (`verbose`) now gives a warning instead of silently
  becoming `INFO`.
- `python -m datamasking.diagnose` returned 0 for an unreadable or encrypted
  file and for a JSON array, and stopped with a traceback on
  `{"mappings": null}` or on an entry without `masked_as`. It now reports the
  problem and returns 1.

### Fixed — command line and files
- With `system.encoding: auto`, a UTF-16 file was read as cp1251, so nothing
  was masked and the run still exited with 0. A byte order mark (UTF-8,
  UTF-16, UTF-32) now decides the encoding, and the output and the restored
  file keep it byte for byte. Text that decodes only with NUL characters
  (UTF-16 without a BOM) is now an error instead of being guessed as cp1251.
- `--only` / `--exclude` did not control the numbers of other documents
  (`довідку № 4567`): `--only surname` still masked them, and
  `--exclude order_number` did not stop it. They now follow `order_number`,
  as with `enable_orders` in the configuration.
- Unmasking chose between JSON and text by the masked file's extension, while
  masking chose by the input's extension. Masked text saved as `out.json`
  could not be unmasked, and JSON saved as `.txt` came back only in part. The
  mapping now records the input format (`input_format`); older mappings
  still use the extension.
- A JSON input with a UTF-8 BOM was rejected; it is now read like a text
  file with a BOM.
- `unmask` could not read files over 100 MB even when
  `validation.max_input_size_mb` allowed them, while `mask` did read them.
  Both now apply the same limit.
- `--password` (or `--password-env`) with `security.encrypt_output: true` in
  the configuration was rejected as if `--encrypt` were missing.
- A password that is not valid UTF-8 (from a terminal in another encoding)
  failed only when the mapping was being encrypted. By then the masked file
  was already written, and its mapping was not. Such a password is now
  rejected before any file is written.
- `-o` pointing to a hard link of the input, with `--force`, overwrote the
  original document; it is now refused like `-o` equal to the input.
- A mapping entry with an empty mask made unmasking insert the original
  value between all characters of the text; such a mapping is now rejected.
- With `--re-mask 50`, the report said 50 passes, although the run was capped
  at `remask.max_passes` (10). It now shows the passes actually made.
- Tracebacks replaced with error messages (exit code 1): a damaged header of a
  format-2 `.enc` file, and `--init-config -c` with a missing folder or a
  folder as the target.
- `unmask` now exits with 2 (wrong usage), as `mask` does, when
  `--password-env` names an unset variable, when no `--map` is given for a
  file that is not named `output_*`, and when `--to-version` is out of range
  or used with a mapping that is not a chain. Before, it exited with 1.

### Changed — masks
- Naval ranks get naval masks: `капітан 1-го рангу` and `капітан-лейтенант`
  were masked as army ranks (`майор`, `лейтенант`).
- The feminine genitive of an adjective surname (`Білої`) gets the same
  synthetic stem as its other forms (`Біла`, `Білій`).

### Changed — release process
- The version is bumped at release time, not on every commit. Changes
  collect under `## [Unreleased]`, and the release commit sets the version
  in `datamasking/_version.py` and `data_masking.py` and renames the section
  to `## [X.Y.Z]`. The test run on every push accepts one `[Unreleased]`
  section at the top and still requires a section for the current version.
  A release from a tag stops before publishing when `[Unreleased]` still
  holds entries (`release_notes.py --strict`) or when the tag's version has
  no section.

### Deprecated
- The root compatibility shims (`masking/`, `unmasking/`, `modules/`,
  `rank_data.py`), deprecated since 3.0, now name the version that removes
  them: their `DeprecationWarning` says they will be removed in **4.0.0**,
  the next major version. Use `datamasking.*` imports; README (EN/UK) says
  the same.

## [3.1.20] - 2026-10

### Changed — documentation
- `pip install ".[full]"` and the other extras are written with double
  quotes in README (EN/UK), INSTALL.md, `requirements.txt`, the
  config-examples README, the CLI hints and CI: single quotes are not
  quoting characters in Windows `cmd.exe`, where `pip install '.[full]'`
  fails with "Invalid requirement"; double quotes work in bash, zsh,
  PowerShell and cmd alike. The README install snippet says the command is
  run from the repository root.

## [3.1.19] - 2026-10

### Changed — documentation
- README (EN/UK) describes the 3.1.17–3.1.18 rules for position titles and
  unit names in capitals: a block of three or more words in capitals without
  a patronymic and without a rank, word endings that must fit the roles, two
  words in capitals needing a known first name, headings in capitals; the
  trade-off (`ПЕТРЕНКО АЙДЕР`) and the known limitation (`ВРУЧИТИ ГРАМОТУ
  ОЛЕГУ ПЕТРОВИЧУ ПЕТРЕНКУ`) are stated. The exceptions list gets a bullet
  for them.

## [3.1.18] - 2026-10

### Fixed — more position titles in capitals, with a wider test set
- The 3.1.17 rule for a block of capitals counted the words only from the
  candidate onwards: `з посади СТАРШОГО ОПЕРАТОРА РОЗРАХУНКУ` was rejected
  from the first word and then taken again from the second (`ОПЕРАТОРА
  РОЗРАХУНКУ` → `ОПЕРІЙЧА РОМАНУ`). The block is now counted in both
  directions, so any candidate inside a run of three or more words in
  capitals without a patronymic is a title.
- A first name in `-их` / `-ів` (`Авіаційних`, `Комплексів`) must be a known
  name (`Яків`), otherwise the candidate is not a name: `Оператора
  Відділення Безпілотних Авіаційних Комплексів` stays as it is in capitals
  and in title case.
- **Two words in capitals without a rank and without a patronymic** are a
  name only when the second word is a known first name (`КОВАЛЬ ТЕТЯНА`,
  `ПЕТРЕНКО ЗИНОВІЙ`): `ПОМІЧНИКА ГРАНАТОМЕТНИКА`, `ЗАХИСНИКУ ВІТЧИЗНИ`,
  `ЗА ВІЙСЬКОВУ ДОБЛЕСТЬ` were masked as surname + first name. Trade-off:
  `ПЕТРЕНКО АЙДЕР` (a rare first name, capitals, no rank, no patronymic) is
  no longer masked; `Петренко Айдер` and `рядового ПЕТРЕНКА АЙДЕРА` still are.
- A line in capitals is a heading only when it has no known first name next
  to another word (`КОВАЛЬ ТЕТЯНА — ІВАНОВ ПЕТРО` is masked; `НАКАЗ
  КОМАНДИРА ВІЙСЬКОВОЇ ЧАСТИНИ`, `ВІРА НАДІЯ ЛЮБОВ` are not).
- Known limitation: in `ВРУЧИТИ ГРАМОТУ ОЛЕГУ ПЕТРОВИЧУ ПЕТРЕНКУ` the first
  name and patronymic are masked, the surname `ПЕТРЕНКУ` is not — a word in
  capitals before a name-first order cannot be told from a surname.
- `tests/test_position_titles.py`: 90+ cases — position titles and unit
  names in capitals and title case, headings, award names, a whole order,
  real names in capitals in tables, with tabs, quotes, labels, dates and
  IDs, initials, name-first order, shifted windows, two-word names, ranks.

## [3.1.17] - 2026-10

### Fixed — position titles in capitals were taken for a name
- `на посаду МАСКУВАЛЬНИКОМ ІМІТАЦІЙНОГО ВІДДІЛЕННЯ ІНЖЕНЕРНО-МАСКУВАЛЬНОГО
  ВЗВОДУ` became `на посаду МАСАҐАНИКОМ ІГОР ОРЕСТОВИЧ ІНЖЕНЕРНО-…`: three
  capitalised words in a row were enough for a name, and in capitals
  nothing told a position title from a surname. Two rules now reject such
  candidates (the real name on the same line is still masked):
  - **three or more words in capitals in a row without a patronymic and
    without a rank in front** are a position or a unit name, not a name
    (`ПЕТРЕНКО ОЛЕГ ПЕТРОВИЧ`, `ОЛЕГУ ПЕТРОВИЧУ ПЕТРЕНКУ`, `ПІДПИС КОВАЛЬ
    ТЕТЯНА СЕРГІЇВНА` and `солдата ПЕТРЕНКА ОЛЕГА` are unaffected);
  - **the word endings must fit the roles**: a first name never ends in
    `-ого`/`-ому` (`Імітаційного`, `Старшого`); a surname in the
    instrumental (`Маскувальником`, `Начальником`) needs a first name in the
    instrumental (`Петренком Олегом`); an adjective surname in the genitive
    (`Ковальського`) needs a first name that is not in the nominative;
    words in `-ння`/`-ття`/`-ість` (`Відділення`, `Призначення`,
    `Відповідальність`) are neither names nor surnames.
- Masks of ordinary documents are unchanged. Tests:
  `tests/test_position_titles.py`.

## [3.1.16] - 2026-10

### Fixed — tests
- `test_full_example_config_changes_nothing` (and any test that loads a
  configuration file from the repository) picked up the developer's private
  `config_local.yaml` lying next to it in the repository root — the loader
  reads `config_local.yaml` beside the configuration file, so with a local
  file that sets e.g. `hash_algorithm` the masks differed from a run without
  configuration and the test failed on that machine only. The test fixtures
  now hide the repository-root `config_local.yaml` from the loader, as they
  already hide the one in the user's configuration directory. Local files
  that tests create in their own temporary directories are still honoured.

## [3.1.15] - 2026-10

### Fixed — tests
- The tests that start the CLI in a child Python (`tests/test_integration.py`,
  `tests/test_compat_shims.py`) failed on a machine where `faker` was
  importable by the pytest process but not by a plain `python` — the IDE or
  `PYTHONPATH` had added its location to `sys.path` of pytest only
  (`ModuleNotFoundError: No module named 'faker'` from `data_masking.py -V`,
  `--init-config` wrote no file). The child interpreter now receives the
  module search path of pytest through `PYTHONPATH`
  (`conftest.child_python_env()`), and `--init-config` reports the child's
  error instead of a bare "file does not exist".

### Changed — ranks have the masculine form only
- Military ranks are written in the masculine form for everyone (`сержанту
  Коваль Тетяні Сергіївні`), so the examples and the README no longer show
  feminine rank forms: `input_example.2.txt` uses masculine ranks with
  female names, `input_example.txt` says `Сержанту`, the README "Gender"
  block shows a woman with a masculine rank and the list of masked data says
  so. A feminine form that happens to be in the input (`сержантці`) is still
  recognised and restored as it was (the 3.1.14 fix stays).

## [3.1.14] - 2026-10

### Changed — project description
- README (EN/UK): the opening paragraph describes what the tool does today
  — personal data recognised in Ukrainian military documents (names in every
  grammatical case and word order, ranks, tax IDs, passports and military
  IDs, units, order and BR numbers, dates), one mask per person with the
  grammatical form of the original, restoration from a mapping file
  independent of the algorithm version, CLI / Python module / Windows build,
  `config.yaml` and `config_local.yaml`.
- `pyproject.toml`: the package description on PyPI says the same in one line.
- `input_example.txt` is now a short order and a letter that use what the
  tool recognises (names in oblique cases, forms of address without a
  surname, name-first order, a document word before a name, initials, a lone
  surname, feminine rank forms, dates glued to letters, a legal act date that
  stays); `input_example.2.txt` adds the cases of one person, forms of
  address, name-first order and initials to the gender tests.

### Fixed
- **A feminine rank form masked by a rank without a feminine form** lost
  its gender: `солдатки` became `рядового`, `сержантці` became `сержанту`
  (the mask of `сержант` was `головний сержант`), and unmasking restored
  `солдата` / `сержанту` — the round trip was not exact. When a document uses
  a rank in a feminine form, its mask is now the nearest rank of the
  hierarchy that has a feminine form. Masks of documents without feminine
  rank forms are unchanged.

## [3.1.13] - 2026-10

### Fixed — names without a surname, name-first order, words in front of a name
- **A first name with a patronymic and no surname** (`Шановний Олегу
  Петровичу!`, `Шановна Тетяно Петрівно!`, `за підписом Олега Петровича`,
  `Олег Петрович повідомив`) was parsed as "surname + first name": the first
  name received a surname mask that kept its first letters, the patronymic
  received a first-name mask. Such a pair is now masked as a first name and a
  patronymic in the original case (`Шановний Омеляну Степановичу!`). A known
  first name followed by a patronymic also marks the line as containing a
  name, like a full name does (`Згідно … Петро Іванович` was skipped before).
- **The order `Ім'я По батькові Прізвище`** (`Олегу Петровичу Петренку`,
  `ОЛЕГУ ПЕТРОВИЧУ ПЕТРЕНКУ`, `Тетяні Петрівні Коваль`) is recognised; the
  all-capitals form was not masked at all, the others were masked with the
  roles mixed up (`Оляну Павлу Омелянівна`).
- **A capitalised word in front of a full name** (`Заява Петренка Олега
  Петровича`, `Рапорт …`, `Характеристика Коваль Тетяни Сергіївни`,
  `Протокол Петренко Олег Петрович`) was taken as the surname: the real
  surname got a first-name mask and the real patronymic stayed open
  (`Заляша Пріска Лук'янівна Петровича`). The three-word window now moves
  onto the name when the word after it is a patronymic.
- Forms of address and document names before a name are in the built-in
  list of non-name words (`config.yaml`, `dictionaries.non_name_words`):
  `вельмишановний`, `високоповажний`, `пан / пане / пані / панове`,
  `добродію`, `доповідь`, `рапорт`, `заява`, `характеристика`, `довідка`,
  `подання`, `клопотання`, `звернення`, `повідомлення`, `витяг`, `протокол`,
  `пропозиція`, `висновок`, `рішення`, `розпорядження`, `директива` (with
  their common case forms). `Вельмишановний Іване Івановичу` was masked as
  `Велуриний Ігорю Леонідовичу`.
- Patronymics in the vocative (`Петрівно`) are recognised only after a known
  first name (`Тетяно`), so ordinary words with the same ending (`Рівно`) are
  not taken for a patronymic.
- `context.assign_pib_roles()`, `is_name_patronymic_pair()`,
  `is_patronymic_word()`, `has_name_patronymic_pair()`; `has_full_pib()`
  accepts the name-first order. Masks of texts without these constructs are
  unchanged. Tests: `tests/test_name_patronymic_pairs.py`.

## [3.1.12] - 2026-10

### Added — first-name and patronymic masks follow the grammatical case
- **Masks of first names and patronymics are declined like the original:**
  `капітана Петренка Петра Івановича → лейтенанта Пебоженка Павла
  Леонідовича`, `сержантом Коваль Тетяною Сергіївною → старшим сержантом
  Ковар Катериною Павлівною`. Before, the genitive of a first name was taken
  for a feminine nominative (`Петра → Павло`) and every patronymic mask was
  in the nominative (`Петровича → Лук'янович`).
- **All case forms of one name share one mask** (`Петро / Петра / Петру /
  Петром → Павло / Павла / Павлу / Павлом`, `Іванович / Івановича →
  Леонідович / Леонідовича`): the mask is derived from the nominative of the
  original. Masks of nominative forms are unchanged, so documents masked
  earlier keep the same masks for them.
- The gender and case of a first name are taken from the patronymic
  (`Петра Івановича` is a masculine genitive; `Наталі Петрівни` is genitive,
  `Наталі Петрівні` dative). Without a patronymic they come from the adjacent
  rank: `рядового Петренка Богуслава` is the genitive of Богуслав, not the
  feminine name Богуслава; a feminine rank form (`сержантки`) marks a woman.
  Forms in `-ові` / `-єві` (`Петрові`), the vocative (`Петре`, `Олеже`), the
  third declension (`Любові`, `Любов'ю`) and consonant alternations
  (`Ользі → Ольга`, `Вероніці → Вероніка`) are recognised; `Васильу` is no
  longer produced for a dative.
- Patronymics in the accusative (`Сергіївну`) count as part of a name.
- Unmasking is unaffected: it restores by the mapping, not by grammar.
- New module `datamasking/masking/declension.py` (`analyze_name`,
  `decline_name`, `analyze_patronymic`, `decline_patronymic`);
  `detect_name_case_and_gender()` accepts a gender hint,
  `apply_case_to_name()` delegates to the new module; `mask_name()` takes
  `case_hint`. Tests: `tests/test_name_declension.py`. README (EN/UK): the
  limitation paragraph is replaced by real output.

## [3.1.11] - 2026-10

### Fixed — programmatic API and documentation (audit, part 5)
- **`datamasking.extras.tools`** (the documented API: `mask_*_direct`,
  `mask_pib_force`, `mask_value`) had its own outdated implementation:
  surname masks kept the first 3 and last 5 letters of the original
  (`Петренко → Петірченкренко`), ranks were recognised only in the
  nominative (`mask_rank_direct("капітана")` returned the input), dates
  outside 2015–2035 were not masked. Every function now delegates to the
  masking engine and gives the same masks as `data-mask`.
- `MappingChain.get_chain_mapping()` failed with `TypeError` on every real
  chain (mapping values are objects, not strings). `MappingChain.save()` and
  `MappingSecurityManager.save_mapping(encrypt=False)` write atomically with
  mode 0600, like the CLI.
- Four OCR artefacts (`неналежііе`, `инутрішньої`, …) removed from the
  built-in word list and `config.yaml`.
- README (EN/UK): commands that did not exist (`data-mask input.txt`,
  `diagnose_mapping.py --verify`, `unmask_data.py -i`, `--exclude date_text`,
  `setup_logging(json_output=True)`) are corrected; the examples of rank,
  name and case handling show real output and state the known limitation
  (first-name masks in the genitive and all patronymic masks are in the
  nominative); ranks are masked next to a name, lowercase names are not
  recognised, `--init-config` writes a short file while `config.yaml` has
  every key; mapping example and troubleshooting refer to the current keys
  and versions; 27 army ranks; the security note mentions the surname
  prefix. `config.yaml` / examples: version 3.1, military ID format,
  command examples.
- Tests: `tests/test_tools_api.py`.

## [3.1.10] - 2026-10

### Fixed — configuration, CLI and error handling (audit, part 4)
- **The strings `"false"` / `"true"` in a configuration file** were taken
  as Python truthiness (`bool("false")` is `True`): `enable_ranks: "false"`
  kept masking ranks and `encrypt_output: "false"` encrypted the mapping,
  while `strict_mode: "true"` did not enable strict mode. Values are now
  coerced to the field type (`"false"`, `"no"`, `"off"`, `0` → false; digit
  strings → integers); anything else is a configuration error naming the key.
- **Tracebacks on expected errors**: an unknown `system.hash_algorithm`,
  `validation.allowed_encodings` that is not a list, and a damaged mapping
  file (a category that is not an object, `masked_as: null`, `instances`
  that is not a list) now give a one-line error and exit code 1.
- `null` for `remask.max_passes`, `validation.min_date_year` /
  `max_date_year` means the default instead of an error;
  `validation.max_input_size_mb`, `surname_prefix_length` /
  `surname_prefix_min` and `security.password_file` are type-checked.
- `--password` / `--password-env` without `--encrypt` were ignored silently
  and the mapping was written in plain text; now exit code 2. Both flags
  together are also an error. `data-mask` accepts `-c` like `data-unmask`.
- `--init-config` writes to the path given with `--config`, and warns when
  PyYAML is not installed (a `config.yaml` was generated but then ignored
  without a word; loading now warns too).
- **`data-unmask`**:
  - `-o` overwrote any file without asking — including the mapping itself
    when given by mistake. It now refuses an existing file without `--force`
    and a path equal to the masked file or the mapping (exit code 2); the
    default name gets a random suffix so parallel runs do not collide; the
    result is written atomically with mode 0600 (it is more sensitive than
    the mapping).
  - `logging.*` from the configuration (level, file, console, `enabled`)
    and `max_input_size_mb` / `max_file_size_mb` apply to unmasking too;
    CLI flags still win.
  - JSON input: `--to-version N` was ignored (always a full restore) and the
    statistics were `0/0`, so `strict_mode` always failed. Both fixed.
  - Without `--map`, encrypted mappings and `--re-mask` chains next to an
    `output_*` file are found as well.
  - A mapping with a missing or unreadable `version` but a v2 structure
    restored nothing with exit code 0; the structure now decides. When a
    mapping restores nothing at all, a warning is printed.
  - `strict_mode` counted a document word that happens to equal a mask as
    "not restored"; only occurrences recorded in the mapping count now.
  - `.ENC` (upper case) is recognised as an encrypted mapping.
- The report for `--re-mask N` summed the statistics of all passes
  ("unique" values ×N) and left instance tracking empty; it now describes
  the first pass.
- `diagnose_mapping.py` returned exit code 0 on every error.
- `config.yaml`: `masking_rules.preserve_case` and `logging.log_to_file` are
  `null` by default, so `DATA_MASKING_PRESERVE_CASE` and a `logging.file`
  from `config_local.yaml` are no longer overridden by the committed file;
  the `system.temp_dir` comment says what it does and does not affect.
- Packaging: `MANIFEST.in` no longer lists a non-existent `README.md`; the
  release workflow picks the wheel and sdist by pattern, so pre-release
  versions (`3.2.0-beta` → `3.2.0b0`) can be published.
- Tests: `tests/test_cli_config_gaps.py`; two configuration tests no longer
  depend on the current directory.

## [3.1.9] - 2026-10

### Fixed — unmasking returned a different text (audit, part 3)
- **A mask could equal a word or number of the document that is not
  masked**, and `data-unmask` then swapped the two. `Наказ № 123` masked to
  `№ 778` while the text said `778 одиниць`; a rank mask equal to a rank
  standing without a name (`Командир роти капітан`); a first-name mask equal
  to a name standing alone (`Ім'я: Ігор`); a date mask equal to the date of
  a legal act, which is deliberately kept. Masks of ranks, names,
  patronymics, order/BR numbers and dates now avoid such words: ranks that
  will stay open are found by a trial run, the others are checked against
  the document text. Masks change only in documents where a collision
  would have occurred.
- **The same name in Title and UPPER case** (`Сидоренко Петро` /
  `СИДОРЕНКО ПЕТРО`) was counted per exact form when masking but merged
  case-insensitively when unmasking, so the third occurrence was restored
  with the wrong name. Unmasking now counts exact forms separately. The
  upper-case form of a surname also got a different synthetic stem than the
  title-case form; both now share one. **Surname masks change in documents
  that contain the same surname in different letter cases.**
- **A rank in quotes in an oblique case** (`«сержанта»`) was masked twice
  (`«головного сержанта»`), and unmasking stopped at `«старшого сержанта»`.
- **A rank was taken from the first occurrence in the line**, not from the
  word next to the name: in `рядовий склад … рядовий Петренко Іван
  Іванович і солдат Коваль Олег Петрович` the words `рядовий склад` were
  masked and the ranks of both people were not. A rank now belongs to a
  name only when it stands right before it.
- Order numbers with `І/Ї/Є/Ґ` letters (`№ 45-ЦІ`) were cut; a capitalised
  month in a written-out date was lower-cased; spaces inside initials
  (`Петренко  О.  П.`, `О.П.Петренко`) were normalised — all of these made
  unmasking return a slightly different text. The original spelling is
  kept now.
- Tests: `tests/test_roundtrip_gaps.py`.

## [3.1.8] - 2026-10

### Fixed — pattern types left unmasked (audit, part 2)
- **Dates glued to letters** were not masked: `31.12.2024р.`, `2024року`,
  `01.01.2024по`. Any `DD.MM.YYYY` not surrounded by digits is a date now, and
  `D.M.YYYY` without leading zeros (`1.1.2025`) is masked too, keeping its
  width. `data-unmask` restores numeric masks (dates, IPN, numbers) that
  stand next to letters.
- **Ranks `прапорщик`, `старший прапорщик`, `ефрейтор`, `капітан-лейтенант`**
  were recognised but masked to themselves or left as they were: the first
  three were missing from the army hierarchy, the last two had no declension
  table. **Rank masks differ from 3.1.7** because the hierarchy now has three
  more steps; existing mappings unmask as before.
- **BR numbers without `№`**: `БР 566` and `БР-123` were not masked and the
  first segment of `БР 123/45` was kept. The `БР`/`БР-`/`№БР-` prefix is now
  stripped before masking the digits.
- **Brigades**: only the genitive (`окремої механізованої бригади`) was
  recognised; `72 окрема механізована бригада`, `93-ї ОМБр`, dative and
  instrumental forms are masked now. The masked number is never the
  original one (7 numbers out of 160 used to map to themselves).
- **Initials**: a surname with the typographic apostrophe `’` (Word's
  default), a hyphenated surname (`Нечуй-Левицький П.В.`), initials without
  the final dot (`О.П`), and initials after a year (`2024 р. П. Петренко`,
  where `р.` was taken for a sub-point marker) were not masked.
- **Identifiers**: a series with `І/Ї/Є/Ґ` (`ІВ 123456`), a unit written
  `А 1234`, and `ІПН1234567890` glued to its label were not masked. The
  series of a military ID keeps its case (`мт-123456` used to come back as
  `МТ-123456` after unmasking), and a lowercase word before a number
  (`до 150000`) is no longer taken for a series.
- `№ 123-к` (a personnel order) was classified as a BR number, so it followed
  the BR switch instead of the orders switch.
- **cp1251 output** failed when a generated name contained the apostrophe
  `ʼ` (U+02BC), leaving an empty output file and no mapping. Name masks now
  use the ASCII apostrophe, and the output is encoded before the file is
  opened, so a failure leaves nothing behind. **Masks of names with an
  apostrophe differ from 3.1.7** (`Лукʼянович` → `Лук'янович`).
- Tests: `tests/test_pattern_gaps.py`.

## [3.1.7] - 2026-10

### Fixed — names left unmasked by the line parser (audit, part 1)
An audit of the parser found inputs where a full name stayed in the clear.
All of them are masked now; masks of previously handled text are unchanged
(verified on 152 documents), and existing mappings unmask as before.

- **A line in capital letters without a rank** was taken for a heading:
  `КОВАЛЬ ТЕТЯНА СЕРГІЇВНА` (a signature) was not masked at all. A run of
  three capitalised words ending in a patronymic is now always a name,
  whatever the rest of the line looks like. Real headings
  (`НАКАЗ КОМАНДИРА ВІЙСЬКОВОЇ ЧАСТИНИ`) are still left alone.
- **Tabs, double spaces, non-breaking spaces or table bars `|` between the
  words of a name** — common in documents exported from Word or tables —
  made the whole name (and its rank) stay open, even `капітан\tКоваль\t…`.
  The words are now located with any separator, and the separators are kept
  in the output; `data-unmask` restores ranks written with such separators.
- **Line filters** rejected whole lines together with the name they
  contained: lines starting with `Згідно`/`Відповідно`, short lines
  (`Кіт Олег`), lines mentioning `статуту`/`закону`, or a surname that
  merely contains an office word (`Наказний`). The filters now skip the
  office phrase, not the line, and `наказ`, `статут` … are matched as whole
  words. A one-word surname after a rank may be 3 letters (`рядовий Кіт`).
- **Only 10 names per line** were masked; the 11th and later stayed open.
- **A surname standing alone** after the full name had been masked stayed
  open next to its own mask (`… Івенов Павло Данилович звільнений. Іванов
  отримав виплату.`). Known surnames are now masked wherever they appear,
  including other grammatical cases with the same ending (`Іванова`,
  `Іванову`), with the same synthetic stem.
- **A UTF-8 BOM** at the start of a file was glued to the first word, so
  the first surname was not masked. The BOM is kept in the output.
- Tests: `tests/test_pib_parsing_gaps.py`.

## [3.1.6] - 2026-10

### Added
- ТВО (тимчасово виконуючий обов'язки) and ТРО (територіальна оборона) are
  added to the built-in abbreviations, which are never masked as a surname.
  They are in `config.yaml` (`dictionaries.abbreviations`), the examples
  and the README.

### Fixed — names leaking next to abbreviations and in oblique cases
- An abbreviation in front of a name was parsed as the surname, which
  shifted the whole name. In "ТРО Петренко Іван Іванович", "Петренко" was
  masked as a first name, "Іван" as a patronymic, and the real patronymic
  "Іванович" **stayed in the clear**. Adding the abbreviation to
  `exclusions.abbreviations` did not help. Abbreviations from the list (ЗСУ,
  ТВО, ТРО …) are now never part of a name, so the whole name is masked and
  the abbreviation is kept.
- A first name in an oblique case could be masked as the same name in
  another case, which revealed it: "Олега" → "Олег", "Петра" → "Петро",
  "Романа" → "Роман" (7 of 15 common names in the genitive). Only the exact
  form used to be excluded. Masks of first names and patronymics are now
  never a case form of the original. This changes the masks of the affected
  names; existing mappings still unmask as before.
- Tests: `tests/test_abbreviations_and_name_forms.py`.

## [3.1.5] - 2026-10

### Changed — surname masks keep at least the first 2 letters
- The default of `masking_rules.surname_prefix_min` is now 2 (it was 1 in
  3.1.4). A surname mask keeps 2 or 3 leading letters of the original;
  `surname_prefix_length` (3) is still the maximum, and at least one letter
  of the stem is still replaced. Examples:

  | Surname | Mask |
  |---|---|
  | Петренко | Пебоженко |
  | Мазуренка | Маліженка |
  | Іванов | Івенов |
  | Кравчук | Кристук |
  | Бондаренко | Босиленко |
  | Коваль | Ковар (unchanged) |

- Masks of surnames that kept fewer than 2 letters differ from 3.1.4.
  Existing mappings still unmask as before. Set `surname_prefix_min: 1` for
  the 3.1.4 masks, or `0` for those of 3.1.3 and earlier.

## [3.1.4] - 2026-10

### Changed — surname masks keep at least the first letter
- Surnames whose preserved ending is already half of the word kept no
  letter of the original: the "-енко" surnames (Петренко → Єрченко,
  Мазуренко → Теліженко, Ткаченко → Акименко), and some others such as
  "-ського". The rule "prefix + preserved ending ≤ half of the surname" gave
  them a prefix of 0. Now at least the first letter is kept: Петренко →
  Поменко, Мазуренка → Меліженка, Ткаченко → Тіліпенко. Other surnames are
  unchanged (Коваль → Ковар, Іванов → Іщенов). At least one letter of the
  stem is still always replaced.
- New option `masking_rules.surname_prefix_min` (env
  `DATA_MASKING_SURNAME_PREFIX_MIN`), default 1. It sets the minimum number
  of letters kept, even beyond the half rule, and never exceeds
  `surname_prefix_length` (the maximum, 3). Set it to 0 to get the masks of
  3.1.3 and earlier; set it to 3 to keep 3 letters everywhere (Пет…енко).
- **Masks of these surnames differ from 3.1.3.** Existing mappings still
  unmask as before.

### Fixed — `config.yaml` was missing keys
- `config.yaml` (and `config_example.yaml` / `.py`) claimed to list every
  key but lacked `masking_rules.surname_prefix_length`,
  `system.faker_locale`, `validation.strict_mode`,
  `validation.max_input_size_mb` and `validation.allowed_encodings`. They are
  added with their defaults, and a test now checks that `config.yaml`
  contains every key the program reads.

## [3.1.3] - 2026-10

### Added — `config.yaml` in the repository root
- `config.yaml` is now part of the repository: the shared configuration,
  read automatically when the program runs from that directory. It lists
  every key with its default (the same data as `config_example.yaml`), so
  running with it masks exactly like running without a configuration.
- New section `dictionaries` holds the full exclusion lists that used to be
  visible only in the code, and they can be edited there:
  - `abbreviations` — never masked as a surname;
  - `non_name_words` — never part of a name, including every case of
    "Кабінет Міністрів";
  - `legal_acts` — a date after "<act> … від" is kept.

  A missing key or `null` uses the copy built into the program, which is
  used without PyYAML or with another configuration file. A test keeps that
  copy identical to `config.yaml`. The `exclusions` section still adds to
  these lists.
- `config_local.example.yaml` — template for the private
  `config_local.yaml`: `cp config_local.example.yaml config_local.yaml`.
  Only `config_local.yaml` is in `.gitignore` now.
- `--init-config`, `config_example.yaml` and `config_example.py` include the
  `dictionaries` section.
- Both files are included in the source archives and in the Windows release
  zip, next to the `.exe` files.
- Tests: `tests/test_root_config.py`. `conftest.py` now fails a test that
  changes the root `config.yaml` (and restores it) or leaves a
  `config_local.yaml` behind.

## [3.1.2] - 2026-10

### Fixed — unmasking statistics and strict mode
- When ranks were not masked (`--exclude rank`, `--only …`,
  `enable_ranks: false`), every rank in the document was counted as
  "пропущено" (skipped) by `data-unmask`, although the text was restored
  exactly. With `strict_mode` this made `data-unmask` exit with code 1.
  "Skipped" now counts only masks from the mapping that could not be matched
  to an original; ranks that were never masked are not counted.
- Tests: `tests/test_unmask_stats.py`.

## [3.1.1] - 2026-10

### Added — private configuration file `config_local.yaml`
- Shared settings stay in `config.yaml`; private ones go to
  `config_local.yaml`, which is applied on top of it. It is looked up in the
  user configuration directory (`~/.config/data-masking/`,
  `$XDG_CONFIG_HOME/data-masking/`, `%APPDATA%\data-masking\` on Windows)
  and next to `config.yaml` (or in the current directory); the one next to
  `config.yaml` is applied last.
- Every key set to a non-null value replaces the shared value. Sections merge
  key by key, lists are replaced as a whole, `null` keeps the shared value.
  Priority: CLI > ENV > `config_local.yaml` > `config.yaml` > `config.py` >
  defaults.
- `--config-local FILE` uses a specific file instead, `--no-local-config`
  ignores local files; both work for `data-mask` and `data-unmask`.
- Unknown keys are reported per file, and strict mode applies to local files
  too. A warning is printed when a local file is readable by other users, or
  when it cannot be read because PyYAML is not installed.
- `config_local.yaml` is in `.gitignore`.

### Added — configurable exclusions
- The built-in exclusion lists moved from `masking/constants.py` to
  `datamasking/masking/exclusions.py`, unchanged. Masks without a
  configuration are identical to 3.1.0 (verified on 152 documents).
- The new `exclusions` section adds to the built-in lists:
  - `abbreviations` — never masked as a surname;
  - `words` — never taken as part of a name;
  - `phrases` — never masked at all, e.g. `"Верховн* Рад*"`;
  - `legal_acts` — the act name is not masked, and a date after
    "<act> … від" is not shifted;
  - `always_mask` — always masked with a same-shape mask, restored by
    unmask (e.g. call signs);
  - `remove` — drops built-in entries.

  A trailing `*` matches any ending, and matching is case-insensitive.
  Invalid entries are configuration errors.
- `data-mask --list-exclusions` prints the lists in effect.
- README: the "Exceptions" section now lists every built-in abbreviation (КМУ
  and ОТЦКСП were missing), the words that are never part of a name
  (including "Кабінет Міністрів") and the legal-act date rule.

### Fixed
- A date after a legal act whose name was protected by a `skip` custom
  pattern or a phrase (`постановою <protected> від 12.03.2020`) was shifted:
  the legal-act check now sees the original text.
- Tests: `tests/test_exclusions_config.py`, `tests/test_config_local.py`.
  `conftest.py` points the user configuration directory to a temporary one,
  so a developer's own `config_local.yaml` never affects the tests.

## [3.1.0] - 2026-10

Minor release: the configuration file is now fully functional. Every option
in the full example (`config_example.yaml` / `config_example.py`) and in the
`--init-config` template is read by the program — up to 3.0.20 most of them
were silently ignored. Details are in the 3.0.21 – 3.0.30 entries below.

### Highlights since 3.0.20
- **All configuration options work** (3.0.27 – 3.0.30): 72 options in four
  levels, from aliases of existing settings to new features. Defaults keep
  the previous behaviour and the previous masks — without a configuration
  nothing changes.
- **New features behind options:** cp1251 and other input encodings
  (`system.encoding`, recorded in the mapping for unmasking); custom regex
  patterns with `mask` / `skip` / `warn` actions; configurable processing
  order; scrypt key derivation (new `.enc` format 2, only when chosen);
  separate switches for surnames, patronymics, written-out dates and
  document numbers; password composition rules; log format and rotation;
  strict mode; gender-neutral name masks.
- **Configuration checks:** keys the program does not know produce a
  warning; options that cannot be switched off (`consistent_mapping`,
  `save_chain`, …) accept only `true`; impossible values are configuration
  errors, not silent fallbacks.
- **Masking fixes:** dates of birth and other pre-2015 dates are now masked
  (3.0.22); the date shift is never zero; dates of legal acts are kept;
  "Кабінет Міністрів" in any case is no longer taken for a name (3.0.24);
  `№` numbers follow their own type's switch (3.0.28).

### Compatibility
- Mappings and `.enc` files written by 3.0.x unmask unchanged. The default
  `.enc` format is still format 1, readable by all versions; format 2 is
  written only with `security.key_derivation: scrypt` or a non-default
  `salt_length`, and needs 3.0.29+ to read.
- Without a configuration file, masks are the same as in 3.0.20 for the same
  input, except dates that were previously left unmasked (pre-2015 dates and
  the former zero-shift dates) and "Кабінет Міністрів", which is no longer
  masked.
- **Check old configuration files.** Options that used to be ignored now
  apply. A file copied from the pre-3.0.21 example may contain values that
  change masks or behaviour (e.g. `hash_digest_size: 8`,
  `validate_ipn_checksum: true`, `key_derivation: scrypt`,
  `max_date_year: 2030`). Compare it with the current `config_example.yaml`
  or regenerate it with `data-mask --init-config`.
- A configuration that sets one of the options below to `false` now fails
  instead of being ignored: `consistent_mapping`, `instance_tracking`,
  `context_aware`, `validate_rank_dictionary`, `remask.save_chain`,
  `remask.auto_numbering`.
- `--only` / `--exclude`: `name` now means the first name only; use `names`
  for the whole name, as before.

## [3.0.30] - 2026-10

### Added — level 4 of the configuration options: all options now implemented
The last six options from the full example describe behaviour that cannot be
switched off without breaking unmasking. They are no longer ignored: each one
accepts only `true` (the default), and any other value is a configuration
error (exit code 1, nothing written) that explains why it cannot be turned
off and what to use instead.

- `masking_rules.consistent_mapping` — the same value always gets the same
  mask; otherwise unmasking could not restore the original.
- `masking_rules.instance_tracking` — unmasking restores every occurrence by
  its number in the mapping.
- `masking_rules.context_aware` — names and ranks are recognised only by
  context; to stop masking them use `enable_names` / `enable_ranks`.
- `validation.validate_rank_dictionary` — ranks are recognised only by the
  built-in dictionary; to stop masking them use `enable_ranks: false`.
- `remask.save_chain` — in `--re-mask` mode the chain file is the mapping.
- `remask.auto_numbering` — re-mask passes are always numbered;
  `--to-version` relies on it.

With this, no option in `config_example.yaml`, `config_example.py` or the
`--init-config` template is ignored any more: the `[не реалізовано]` marks and
the header notes about them are removed. Configurations that already set
these keys to `true` behave exactly as before.

## [3.0.29] - 2026-10

### Added — level 3 of the planned configuration options
The last 10 options that change behaviour now work; their `[не реалізовано]`
marks are removed. Defaults keep the previous behaviour, the previous masks
and the previous `.enc` format. See `docs/TODO-config-options.md`.

- **scrypt key derivation:** `security.key_derivation: scrypt` with
  `scrypt_n` / `scrypt_r` / `scrypt_p`, and `salt_length`. These need a new
  `.enc` format (format 2): a `DMENC2` header records the method and its
  parameters and is authenticated by AES-GCM, so it cannot be altered
  unnoticed. Format 2 is written **only** when scrypt or a non-default salt
  length is chosen; the default stays format 1 (PBKDF2, 16-byte salt), which
  all versions read. `data-unmask` recognises both formats by itself. Older
  versions cannot read format 2.
- **Custom patterns:** `masking_rules.custom_patterns` — a regular
  expression, or `{pattern, name, action}`; group 1, if present, is the part
  to mask. Actions:
  - `mask` — a deterministic mask of the same shape (digits → digits,
    letters → letters of the same alphabet and case), stored in the mapping
    and restored by unmask; it never equals text already in the document;
  - `skip` — the match is protected from all masking (numbers, dates, names,
    ranks), e.g. law numbers `№ 1932-XII`;
  - `warn` — like `skip`, plus a warning with the number of matches left
    open.
  `router_rules.default_action` is the action for entries without one.
  Invalid patterns (bad syntax, patterns that match empty text, unknown
  keys) are configuration errors.
- **Processing order:** `router_rules.processing_order` and
  `priority_overrides` set the order of the pattern-based types (`custom`,
  `order_number`, `br_number`, `ipn`, `passport_id`, `military_id`,
  `military_unit`, `brigade_number`, `date`, `date_text`); on overlaps the
  earlier one wins. Types left out keep the default order; `rank` and `pib`
  are accepted but always run after them (they parse whole lines).
- **Gender-neutral masks:** `masking_rules.preserve_gender: false` — the
  gender of first-name and patronymic masks is pseudo-random (derived from
  the value), so masks no longer reveal it. Surname endings (`-ова`),
  feminine ranks and verbs can still reveal it, and a name and patronymic
  of one person may get different genders — a note is printed.

### Changed
- Example values that would have changed behaviour are corrected:
  `key_derivation` scrypt → pbkdf2; `processing_order` now lists the
  engine's actual order (dates were first and `military_unit` last). The
  full example now masks exactly like no configuration at all.
- The masking engine runs its pattern-based phases from a table; the
  default order is the previous one (verified with the round-trip fuzzer).
- Tests: `tests/test_config_level3.py` (37 tests).

## [3.0.28] - 2026-10

### Added — level 2 of the planned configuration options
26 more options from the full example now work; their `[не реалізовано]`
marks are removed. Defaults keep the previous behaviour and the previous
masks. See `docs/TODO-config-options.md`.

- **Generated password:** `use_special_chars` (either section) and
  `min_uppercase` / `min_lowercase` / `min_digits` / `min_special`; an
  impossible policy (minimums longer than the password, special characters
  required but disabled) is a configuration error.
- **Logging:** `logging.format` (log file lines), `max_log_size_mb` +
  `log_rotation_count` (rotating log file), `log_performance` (read / mask /
  save timings), `log_sensitive_data` (originals never appear in debug
  output unless this is true).
- **Input encoding:** `system.encoding` — `utf-8` (default), any Python
  encoding such as `cp1251`, or `auto` (the first of
  `validation.allowed_encodings` that decodes the file). The output is
  written in the same encoding; the mapping records it, so `data-unmask`
  reads and writes the masked file correctly without any configuration.
  Before, a cp1251 file was rejected.
- **Names:** `masking_rules.enable_surnames` / `enable_patronymics` switch
  surnames and patronymics separately (by default they follow
  `enable_names`, so `enable_names: false` still turns off the whole name).
- **Document numbers:** `masking_rules.enable_document_numbers` covers
  `№ N` that is not an order number (certificates, reports, protocols);
  numbers after `наказ…` / `розпорядження…` / `директива…` in the same
  sentence stay under `enable_orders`. By default it follows `enable_orders`.
- **Strict mode:** `system.strict_mode` / `validation.strict_mode` turn
  configuration warnings (unknown keys, a config for a newer version, an
  invalid log format …) into errors, and make `data-unmask` exit with 1 when
  some masked values were not restored (the output is still written).
- `system.temp_dir` (directory for temporary files; atomic writes stay next
  to their target) and `security.secure_delete_temp` (the temporary file of
  a failed mapping write is overwritten with zeros before deletion).
- `validation.validate_ipn_checksum`: a valid IPN gets a mask with a valid
  check digit (changes IPN masks, off by default).
- `system.hash_digest_size`: blake2b digest size, 1–64 (64 is the default;
  any other value changes every mask; blake2b only).
- `validation.min_name_length` / `max_name_length` (default 3 / no limit),
  `allow_abbreviated_patronymic: false` (initials are not masked — with a
  warning), `strict_pib_format: true` (only full three-word names are masked
  — with a warning).

### Changed
- `--only` / `--exclude`: `surname`, `name` and `patronymic` are now
  separate switches — `--exclude patronymic` used to do nothing, and
  `--only patronymic` masked whole names. `names` / `імена` mean the whole
  name, as before.
- Example values that would have changed behaviour are corrected:
  `hash_digest_size` 8 → 64, `validate_ipn_checksum` true → false,
  `min_name_length` 2 → 3.

### Fixed
- `№` numbers were masked whenever orders *or* BR numbers were enabled,
  regardless of their type: with `enable_orders: false` order numbers were
  still masked if BR numbers were on, and vice versa. Each type now follows
  its own switch.
- Tests: `tests/test_config_level2.py` (48 tests, no pyyaml needed).

## [3.0.27] - 2026-10

### Added — level 1 of the planned configuration options
30 options from the full example (`config_example.yaml`) now work; their
`[не реалізовано]` marks are removed. Defaults keep the previous behaviour —
without a configuration nothing changes. See `docs/TODO-config-options.md`.

- **Aliases of existing settings:** `masking_rules.preserve_case` (overrides
  `system.preserve_case`), `system.max_file_size_mb` (the smaller of it and
  `validation.max_input_size_mb` applies), `password_generation.length` in
  both sections (the longest configured password length wins),
  `router_rules.only_types` / `skip_types` (like `--only` / `--exclude`; the
  CLI flags take precedence, the two together are an error).
- **Password:** `security.password_env_var` / `password_generation.env_var`
  name the environment variable with the password, for masking and
  unmasking; `security.auto_generate_password: false` (or
  `password_generation.enabled: false`) makes `--encrypt` without a password
  an error instead of generating one; `security.password_file` saves a
  *generated* password (mode 0600, after the mapping is written, never
  overwritten without `--force`).
- **Dates:** `validation.min_date_year` / `max_date_year` set which years are
  recognised as dates; `validate_date_range: false` removes the limit.
  `masking_rules.enable_date_text` switches written-out dates separately
  (default: same as `enable_dates`).
- `masking_rules.rank_line_break_fix: false` turns off joining ranks broken
  across lines.
- `system.version`: a warning when the file is for a newer major version.
- **Logging:** `logging.enabled`, `log_to_console`, `log_to_file`,
  `log_statistics` (hide the statistics block).
- `system.backup_enabled` / `backup_suffix`: copy of an existing output file
  before it is overwritten with `--force`.
- `remask.enabled: false` forbids `--re-mask`; `remask.max_passes` caps it
  (2–10).
- Keys with one supported value are validated instead of ignored:
  `security.encryption_algorithm` (AES-256-GCM),
  `security.password_generation.algorithm` (secrets), `remask.chain_format`
  (json). Any other value is a configuration error.

### Changed
- `data-unmask` now loads `./config.yaml` / `./config.py` like `data-mask`
  does (before only with `-c`), so shared settings such as the password
  variable apply to both.
- Example values that would have changed behaviour once these options
  worked are corrected: `max_date_year` 2030 → 2100, `max_file_size_mb`
  50 → 100, `backup_enabled` true → false, `remask.max_passes` 5 → 10.
- `remask.save_chain` moved to the options that can only be validated: when
  re-masking, the chain file *is* the mapping.

### Fixed
- Setting up the logger again in the same process kept the first handlers,
  so a new log file or console setting was ignored.
- Tests: engine settings written by a configuration are restored after each
  test (`tests/conftest.py`); new `tests/test_config_level1.py` (45 tests,
  no pyyaml needed).

## [3.0.26] - 2026-10

### Changed — planned configuration options are marked, not warned about
- The full example (`config_example.yaml` / `.py`) keeps every option. The 65
  options that have no effect yet are marked `[не реалізовано]` in place, and
  the 9 such keys in the `--init-config` template `[not implemented yet]`; the
  header of each file explains the mark. Nothing else in the files changed.
- These planned keys (`PLANNED_KEYS` in `datamasking/extras/config.py`) are
  accepted without the 3.0.22 warning; it now fires only for keys that exist
  nowhere (typos, made-up sections). The full example and a generated
  template load silently.
- `docs/TODO-config-options.md`: every planned option grouped into 31 tasks,
  ordered from simple to complex (12 simple, 13 medium, 4 complex, 2 that can
  only be validated), with what to do, the risk, and the example values that
  would change behaviour once the option is implemented.
- Tests check that the marks in both examples and the template match
  `PLANNED_KEYS` exactly, that planned and effective keys never overlap, and
  that the TODO mentions every planned key.

## [3.0.25] - 2026-10

### Fixed — configuration example named the wrong cipher
- `config_example.yaml` / `config_example.py` said the mapping is encrypted
  with AES-128-CBC (Fernet). It is AES-256-GCM; the comment and the
  `encryption_algorithm` value now say so. Nothing else in the examples
  changed.

## [3.0.24] - 2026-10

### Fixed — "Кабінет Міністрів" masked as a name
- `постанови Кабінету Міністрів` became `постанови Кабалу Михайло`: the two
  capitalised words were taken for a surname and a first name. All case
  forms of `Кабінет` (Кабінет, Кабінету, Кабінетові, Кабінетом, Кабінеті,
  Кабінете) and `Міністрів` are now excluded words; a name later on the same
  line is still masked.
- Tests: `tests/test_exclusions.py`.

## [3.0.23] - 2026-10

### Reverted — full configuration example restored
- 3.0.21 rewrote `config_example.yaml`, `config_example.py` and the
  `--init-config` template down to the keys the program currently reads,
  dropping every other option. That was not what was asked: the full example
  is restored exactly as in 3.0.20 (all options and defaults), and so is the
  `--init-config` template. The scenario sets in `docs/config-examples/`
  (`share`, `strict`, `pii`) stay as additional examples.
- The 3.0.22 warning still lists options that have no effect yet when such a
  file is loaded; copying the full example therefore prints it.
- Tests: the template and example tests are back to their 3.0.20 form; the
  "effective keys only" check now covers the scenario sets only.

## [3.0.22] - 2026-10

### Fixed — dates of birth were never masked
- `DD.MM.YYYY` dates were recognised only for the years 2015–2035 — the
  range meant for *shifting* document dates was also used for *detecting*
  them. Dates of birth (`12.05.1985 р.н.`) and any other date before 2015
  stayed visible next to the masked name. Dates are now recognised for
  1900–2100. Dates of birth are shifted without being pulled into the
  2015–2035 window (a 1985 birth date stays in the 1980s).
- The ±30-day shift could be zero, leaving ≈1 date in 61 unchanged; the shift
  is now never zero. Masks of 2015–2035 dates are otherwise unchanged
  (verified against 3.0.21 on 383 dates: only the 5 former zero-shift ones
  differ), so existing mappings and documents stay consistent.
- Dates that belong to a legal act reference are left as they are — a date
  right after `Закону …`, `Кодексу …`, `Конституції …`, `Указу Президента …`
  or `постанови Кабінету Міністрів / Верховної Ради …` followed by `від`
  (`Закону України від 06.12.1991`). They are not personal data, and
  shifting them broke the references now that pre-2015 dates are detected.

### Added — warning about configuration keys that do nothing
- Keys in `config.yaml` / `config.py` that the program does not read used to
  be ignored silently, so an outdated file (the old 81-key example) seemed to
  work while only 16 keys applied. Both `data-mask` and `data-unmask` now
  print one warning per file to stderr: how many keys were ignored, the first
  ten, and how to get a current template. Loading still succeeds.
- Tests: `tests/test_dates_and_config_warnings.py`.

## [3.0.21] - 2026-10

### Changed — configuration examples
- `config_example.yaml` and `config_example.py` were still the v2.6.0
  template: 57 of their keys were silently ignored by the program
  (`strict_mode`, `backup_enabled`, `router_rules`, `scrypt_n`,
  `enable_date_text`, `enable_document_numbers`, …) and they described the
  mapping encryption as AES-128-CBC/Fernet with scrypt, while it is
  AES-256-GCM with PBKDF2. Both now list exactly the keys the program reads,
  with their defaults, the matching environment variables and correct
  command examples. `config_example.py` is a plain `CONFIG` dict that works
  when copied as `./config.py`.
- New ready-made sets in `docs/config-examples/`:
  - `share.yaml` — people, IDs and military details masked; dates and
    order / BR numbers kept (chronology and document references), mapping
    encrypted;
  - `strict.yaml` — everything masked, fully synthetic surnames
    (`surname_prefix_length: 0`), encrypted mapping only;
  - `pii.yaml` — personal data and IDs only; ranks, units, dates and
    document numbers kept (internal use).
- `--init-config` writes the same set of keys; keys that are never read
  (`password_generation`, `router_rules`, `validation.strict_mode`,
  `allowed_encodings`, `logging.format`, `security.password_env_var`) are no
  longer offered. Old files that contain them still load.
- README: the configuration sections show YAML instead of editing
  variables in `data_masking.py`, and `--config` instead of the
  non-existent `-c` for masking.
- Tests: `tests/test_config_examples.py` checks every example and the
  template against the list of keys the program reads
  (`datamasking.extras.config.EFFECTIVE_KEYS`), and masks a sample with
  each scenario set to confirm what stays open.

## [3.0.20] - 2026-10

### Fixed — CI
- `tests/test_release_notes.py` is skipped when `.github/` is absent: the
  `package` CI job runs the suite from the unpacked sdist, which does not
  (and should not) ship the release tooling.

## [3.0.19] - 2026-10

### Changed — release pipeline
- Release notes are generated from `CHANGELOG.md`: the description of a
  GitHub Release now contains every entry after the previous release tag up
  to the tagged version (a release usually spans several patch versions),
  plus installation commands and the compare link
  (`.github/scripts/release_notes.py`, stdlib only). Before, it was a list
  of commit subjects and had to be replaced by hand.
- Creating the release in the GitHub web form (tag chosen there) is the
  supported flow: the pipeline attaches the files and replaces the
  description only if it is empty or generated by GitHub / by this pipeline.
  Text written by hand in the form is kept; the title is set only when left
  empty. Approach adopted from the `xlsx2txt` release workflow.
- The release fails before publishing if `CHANGELOG.md` has no entry for
  the version; a workflow_dispatch dry run shows the notes in the run
  summary and as the `release-notes` artifact.
- `SHA256SUMS` for all release files and a GitHub build-provenance
  attestation for each (`gh attestation verify <file> --repo …`); the notes
  show both commands. A new release is created as a draft and published
  only once it carries every file; a frozen (immutable) existing release
  fails with an explanation instead of a bare 403. Adopted from the
  `zvolrescue` release workflow.
- Tests: `tests/test_release_notes.py`, including a check on every push
  that the current version has a CHANGELOG entry.

## [3.0.18] - 2026-10

### Fixed — rank/PIB parser (found by fuzzing)
A fuzzer that masks and unmasks random lines mixing ranks, full names,
initials, numbers and dates showed that before this release ~65% of 3000
documents did not round-trip and ~50% left a surname visible in the masked
text. After the fixes below: 0 failures on 10 000 fresh documents.
- **Word alignment.** The rank position was counted on the words of the
  normalized line while the PIB was taken from the raw words; normalization
  splits `Г.Г.` / `т.ч.` into several words, so after initials the index
  shifted and a neighbouring word was taken as the rank
  (`сержанта Мазуренка`, `Коваля`), leaving the real surname unmasked. A
  leading list number without a dot (`1 рядовий Іванов …`) shifted it the
  same way and the surname fell out of the PIB. The line is now normalized
  word by word and every rank match maps back to a real word.
- **Whole-word ranks.** `майора` is no longer matched inside `генерал-майора`.
- **No double masking.** A surname already masked by the initials pass
  (`сержант Коваль П.П.` → `Ковар К.К.`) was masked again when only the
  surname followed the rank (`Ковар` → `Ковк`), which unmask could not undo.
- **Name-mask collisions.** The "already masked" check also looked at
  first-name masks, which may equal a real name later in the line
  (`Олега` → `Олег`), so a real `Ґудзь Олег Олегович` was skipped and leaked.
  Only surname masks are checked now (they never equal a document word).
- **Official openers.** Lines starting with `Відповідно` / `Згідно` /
  `На підставі` were skipped entirely even with a rank and a name
  (`Відповідно до рапорту старшого сержанта Мазуренка …`). A rank now
  overrides these exclusions; official text without a name is unchanged.
- **3.0.14 regression.** A placeholder token could reach the output
  (`майора ___RANK_MASKED_5___`); placeholders are never parsed as a rank
  or PIB, and are substituted in reverse order.
- Tests: `tests/test_parser_alignment.py` (each case above plus a
  deterministic 200-document property test).

## [3.0.17] - 2026-09

### Changed — tooling
- `prepare-commit-msg` no longer hard-codes the co-author model. Different
  models may write the code and the commits within one session and the
  environment does not expose the current model, so the committing model
  passes `Co-Authored-By` explicitly via `git commit --trailer`; the hook
  keeps it and appends `Claude-Session` / `Generated-With`. Without an
  explicit trailer the hook falls back to `CLAUDE_COAUTHOR`, then
  `git config claude.coauthor`, then a generic
  `Claude <noreply@anthropic.com>` with a warning (never a wrong model name).
- `CLAUDE.md`, `.githooks/README.md`, `docs/INSTALL.md` updated accordingly.

## [3.0.16] - 2026-09

### Changed — surname prefix rule
- The "at most half of the surname" limit now counts the preserved ending
  as well as the prefix. Before, only the prefix was capped, so with a long
  ending most of the original stayed visible (`Мазуренка → Мазиденка`:
  7 of 9 letters unchanged, `Іванов → Іва…ов`: 5 of 6). Now prefix +
  ending ≤ half of the base (nominative) form of the surname, and long
  endings shorten the prefix: `Коваль → 3`, `Ґудзь → 2`, `Іванов → 1`,
  `Кравчук → 1`, `Бондаренко → 1`, `Петренко → 0` (`-енко` alone is half
  of the word, so the stem is fully synthetic). The budget is computed from
  the base form, so all grammatical cases of one surname keep the same
  prefix (`Іванов / Іванова / Івановим → 1`).
- `masking_rules.surname_prefix_length` still sets the upper bound (0 =
  fully synthetic). Docs, config template and comments updated.
- Tests in `tests/test_surname_prefix.py` updated to the new table, plus
  `test_prefix_plus_ending_at_most_half`.

## [3.0.15] - 2026-09

### Fixed — surname masks
- The synthetic surname stem is now seeded from the lower-cased stem of the
  original instead of its surface form. Before, `МАЗУРЕНКА`, `Мазуренка`
  and `Мазуренко` (one person: upper case in the header, title case in the
  body, different grammatical cases) got three unrelated masks
  (`МАЗИДЕНКА` / `Мазісниченка` / `МАЗАНЕНКО`). Now all case and
  grammatical-case forms share one synthetic stem and differ only by the
  preserved ending and letter case (`МАЗІЖЕНКА` / `Мазіженка` /
  `Мазіженко`). Unmask is unaffected (it relies on the mapping only);
  masks of existing mapping files stay valid.
- Tests: `TestCaseAndFormConsistency` in `tests/test_surname_prefix.py`.

## [3.0.14] - 2026-09

### Fixed — masking engine
- Several ranks / names on one line no longer corrupt each other. Masks were
  substituted with `line.replace(original, mask, 1)` on the partially masked
  line, so when the mask of one rank contained the form of another rank on
  the same line (`рядовий → старший солдат`, `солдат → рядовий`) the second
  substitution hit the freshly inserted mask:
  `рядового МАЗУРЕНКА та солдата КОВАЛЕНКА` became
  `старшого рядового МАЗИДЕНКА та солдата КОВИЛЕНКА` (a rank that does not
  exist, the second rank left unmasked, and unmask restoring the wrong rank).
  Replacements are now collected as numbered placeholders in the working
  copy of the line and substituted once at the end, so a mask can never be
  matched by a later replacement. Same fix for full-name (PIB) replacements.
- Tests: `tests/test_same_line_replacement.py` (cross-masked ranks on one
  line, several PIBs per line, round-trip through unmask).

## [3.0.13] - 2026-09

### Changed — tooling
- `CLAUDE.md`: back to a single persistent working branch; PRs are merged
  with a merge commit (not squash) so the branch is marked merged and the
  merges are visible in the `main` graph — no branch deletion needed.

## [3.0.12] - 2026-09

### Changed — tooling
- `prepare-commit-msg` hook now writes the full attribution block instead
  of a single line: `Co-Authored-By`, `Claude-Session` (URL derived from
  `CLAUDE_CODE_REMOTE_SESSION_ID`) and `Generated-With: Claude Code <version>`
  (from `CLAUDE_CODE_VERSION`); each trailer is added only if missing.
  Documented in `.githooks/README.md`, `docs/INSTALL.md`, `CLAUDE.md`.

## [3.0.11] - 2026-09

### Changed — tooling
- `CLAUDE.md`: branch deletion cannot be done from the Claude Code
  environment (the git proxy rejects `push --delete`, like tags) — the
  repository should have GitHub's *Automatically delete head branches*
  enabled; sessions must not try to delete branches themselves.

## [3.0.10] - 2026-09

### Changed — tooling
- `CLAUDE.md`: the working branch is now temporary — created from `main`
  per task and deleted on origin after the squash-merge, so no side
  branches linger between tasks.

## [3.0.9] - 2026-09

### Added — tooling
- Versioned git hooks in `.githooks/` (enable with
  `git config core.hooksPath .githooks`): `prepare-commit-msg` appends the
  `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>` trailer to
  commits made from a Claude Code session (`CLAUDECODE` env), idempotently;
  merge/squash commits untouched; co-author overridable via
  `git config claude.coauthor`. Documented in INSTALL.md.
- `CLAUDE.md`: per-repository instructions for Claude Code sessions (enable
  the hooks on a fresh clone, commit/version rules, workflow, invariants
  the tests protect, release procedure).

## [3.0.8] - 2026-09

### Added — surname prefix and faker locale (requirements)
- **Surname masks keep the first characters of the original again.** The
  3.0.2 synthetic algorithm dropped the leading letters the old
  `original[:3]…` formula had preserved implicitly. Now the mask =
  first N characters of the original + synthetic stem + the original's
  grammatical ending (`Петренку → Петаченку`, `Іванова → Іварунова`,
  `Ґудзь → Ґузій`). N defaults to 3; **short surnames keep at most half
  of the word** (`Ґудзь → 2`, `Ткач → 2`, `Рак → 1`). The prefix is taken
  from the surface form regardless of where the ending starts, but never
  reaches into the ending. All no-leak checks stay in force (mask never
  equals/contains the original, its stem, or any document word); the
  prefix/stem joint is kept pronounceable (vowel + consonant).
- **`masking_rules.surname_prefix_length`** (YAML) /
  **`DATA_MASKING_SURNAME_PREFIX_LENGTH`** (ENV): the N above; `0`
  restores fully synthetic masks (3.0.2–3.0.7 behaviour); negative or
  non-integer values are a fatal config error.
- **`system.faker_locale`** (YAML) / **`DATA_MASKING_FAKER_LOCALE`**
  (ENV), default `uk_UA`: the faker dictionaries used for synthetic
  surname stems, given-name fallbacks and patronymics. Ukrainian
  morphology (surname endings, rank declension, patronymic gender) is
  unchanged; locales without patronymics (most of them) fall back to
  `uk_UA` for patronymics; an unknown locale is rejected at start-up.
  `Faker('uk_UA')` is no longer hard-wired at import — see
  `constants.set_faker_locale()`.
- Tests: `tests/test_surname_prefix.py` (prefix lengths incl. short
  surnames, ending/case preservation, hyphenated parts, pronounceable
  joint, YAML/ENV wiring, locale switch, unknown locale, patronymic
  fallback).

### Compatibility
- Surname masks differ from 3.0.2–3.0.7 (same input → new, stable masks).
  Unmasking of files from any earlier version is unaffected.

## [3.0.7] - 2026-09

### Changed — static typing: mypy is clean and blocking
- All 58 mypy errors fixed (`mypy datamasking/` → 0). Mostly honest
  annotations: `Optional[...]` where `None` really flows
  (`gender_hint`, `patronymic_hint`, `exclude`, `max_size`, `password`),
  typed empty containers, a `TypedDict` for rank matches in the unmask
  engine, `isinstance` guards after `json.load`. The CI mypy job is now
  **blocking** (was advisory).

### Fixed — found by the type checker
- **`unmask_data.py --to-version` was dead code**: it called
  `ChainUnmasker.convert_to_version`, which does not exist, and passed a
  dict where a `MappingChain` is expected — every invocation crashed with
  `TypeError`. Reimplemented as partial chain restore: `--to-version N`
  unmasks a `--re-mask` output back to the state after pass N
  (0 = original); non-chain mappings and out-of-range N are rejected.
  `unmask_chain(..., to_version=N)` added to the engine.
- `ChainUnmasker._apply_reverse_pass` (extras API) treated mapping values
  (`{"masked_as": …}` dicts) as strings and ignored instance tracking, so
  it could never restore text — it now delegates to the real unmask
  engine. `get_chain_info` accepts a chain dict as well as a
  `MappingChain` (the CLI always passed a dict).
- Tests: `tests/test_to_version.py` (engine, CLI, `ChainUnmasker`,
  `get_chain_info`).

## [3.0.6] - 2026-09

### Fixed — rank restore with overlapping forms (`--re-mask` chain bug)
- `unmask_ranks_gender_aware` collected every rank form found in the
  text, including a shorter form nested inside a longer one
  (`майстер-сержант` inside `головний майстер-сержант`). Both consumed an
  instance number, so a genuine standalone occurrence of the short form
  got a non-existent instance and was skipped or restored to the wrong
  rank. This surfaced with `--re-mask`, where masks of different passes
  overlap as substrings (pass 2: `лейтенант → головний майстер-сержант`
  and `головний майстер-сержант → майстер-сержант`) — reproduced on
  `input_example.txt`. Matches are now taken longest-first without
  overlap; the 2-pass chain restore of `input_example.txt` is identical to
  the single-pass restore. Tests: `tests/test_chain_unmask.py`.

## [3.0.5] - 2026-09

### Changed — CI, packaging, release pipeline, docs (audit items 13–14, 16, 20–21)
- **CI** (`ci.yml`): runs on every branch push and PR; test matrix
  ubuntu 3.9/3.11/3.13 + **windows 3.12** (the exe is a release target,
  so tests must pass there too); the package is `pip install -e '.[full]'`-ed
  and console scripts/`python -m datamasking` are exercised; new
  **core-only job** (faker only) proves encryption/YAML tests skip
  rather than fail and that `--encrypt` degrades with a clean error;
  **package job** builds wheel+sdist, runs `twine check`, extracts the
  sdist and runs the test suite inside it, and asserts the wheel contains
  only `datamasking`; advisory (non-blocking) mypy job; coverage now
  targets `datamasking`.
- **Release** (`release.yml`): restructured into `build-python` +
  `build-windows` (parallel) → `publish` (tag only, needs both). The
  GitHub release is created only after the Windows exe exists — a
  PyInstaller failure no longer leaves a release without the zip
  INSTALL.md points to. Version/tag check and pre-release detection are
  done once and shared; source archives now include
  `pyinstaller_utf8_hook.py`, `CHANGELOG.md`, `MANIFEST.in`, `mypy.ini`;
  the Windows roundtrip test also covers `--encrypt` (only `.enc` written,
  restored via `DATA_MASKING_PASSWORD`).
- **Packaging**: `MANIFEST.in` makes the sdist self-contained and
  testable (root wrappers, shims, tests with `conftest.py`, `pytest.ini`);
  `license = "BSD-3-Clause"` + `license-files` (PEP 639, setuptools ≥ 77)
  replaces the deprecated table form and classifier; `requirements.txt`
  documents core vs optional deps and no longer pulls pytest.
- `--encrypt` without the `cryptography` package is refused up front with
  a clear message (exit 1) instead of failing after the output was written.
- Tests that need cryptography/pyyaml carry `skipif` markers (core
  install: 690 passed, 24 skipped; full: 713 passed).
- **Docs**: README EN/UK describe the real output names
  (`output_*`, `masking_map_*`, `masking_report_*`, `input_recovery_*`,
  next to `-o`), use the `-i` flag in every example; `__main__.py`
  docstring no longer advertises the invalid `python -m data-masking`.
- `.pre-commit-config.yaml`: mypy hook was always failing with "Missing
  target module" (now targets `datamasking`); out-of-sync isort hook removed.

## [3.0.4] - 2026-09

### Fixed — configuration & environment (audit item 9)
- `DATA_MASKING_*` environment overrides were ignored unless a
  `config.yaml` existed (the loader was never run); the loader now always
  runs, so the documented priority CLI > ENV > YAML > defaults holds.
- `DATA_MASKING_PASSWORD` was mapped onto `security.password_env_var`,
  i.e. the *password value* was stored where a *variable name* belongs and
  the documented variable was never used for encryption. The mapping is
  removed (the CLI reads the variable directly); a new
  `DATA_MASKING_PASSWORD_ENV_VAR` sets the variable name.
- Malformed YAML or a non-mapping document used to be swallowed (defaults
  applied, "Loaded config" printed, exit 0) — now a fatal error; an
  explicitly given `--config` that does not exist is fatal too.
- `security.encrypt_output: true` and `validation.max_input_size_mb`
  were documented but dead — now wired (`encrypt_output` ≡ `--encrypt`).
- The CLI's own config template disagreed with the loader schema
  (`security.password_generation: true` replaced the dataclass with a
  bool; "AES-128-CBC via Fernet" text) — the CLI now delegates to the
  single loader template, and a bare bool is accepted as
  `password_generation.enabled`.
- Python config is loaded only from `./config.py` (never an arbitrary
  `config` module found on `sys.path`, which `python -m datamasking` made
  trivially possible).

### Fixed — CLI details
- `data_masking.py` gained the same Windows UTF-8 stdout fix as unmask
  (the `✅` summary raised `UnicodeEncodeError` on cp1252 consoles after
  files were already written).
- Output/mapping/report name suffix is re-rolled when a clash exists
  (two runs within one second could silently overwrite each other).
- `encrypt_mapping` rejects an empty password; `estimate_crack_time` no
  longer overflows on very long passwords; unmask treats `.JSON` like
  `.json`.

### Fixed — test suite hygiene (audit items 11–12)
- `conftest.py` no longer deletes the developer's `config.yaml` from the
  repository root after every test (it now fails a test that leaves one
  behind) and restores `os.environ` instead of popping every `DM_*`.
- ~12 tests that could not fail (`except Exception: assert True`,
  `assert X in [True, False]`, `… or True`, silent `pytest.skip` on CLI
  failure) rewritten as real in-process assertions; 8 new config/ENV tests.

## [3.0.3] - 2026-09

### Fixed — recognition leaks (audit item 4)
- **Hyphenated surnames** (`Петренко-Іванова`, `Нечуй-Левицький`) were not
  recognised at all (capital letter after the hyphen failed the name
  check) — the whole PIB stayed in clear text. Both parts must now look
  like names; the mask keeps the `X-Y` structure with a synthetic mask per
  part; mixed-case restore no longer lower-cases such surnames.
- **Full PIB after the same person's initials** (`Іванов П.А. … Іванов
  Петро Андрійович`) stayed in clear text: the parser only tried the first
  capitalised anchor and, when it yielded fewer than two words (e.g. the
  already-masked initials form), abandoned the whole line. It now tries
  every anchor in the line. A PIB is accepted only if it appears verbatim
  in the line (no more phantom mapping entries and idle iterations), and a
  punctuation mark after a word ends the PIB (`Сергійович, ІПН …`).
- **Rank + bare surname** (`рядовий Іванов прибув`, `капітан Петренко`,
  `підполковнику Сидоренку`) is now masked — a rank is strong enough
  context for a single following surname. Without a rank a lone
  capitalised word is still left alone.
- **Surname that is also a rank word** (`капітан Майор Іван Іванович`)
  is masked as a surname when it is Title-case, directly follows a real
  rank and precedes a name.
- **Text dates with a quoted day** (`«31» грудня 2025 року`, the most
  common form in orders) masked fine but never unmasked: the mapping key
  has no quotes while the text does. The unmask alternation now tolerates
  quotes/spaces around the day and restores the date keeping the quotes.
- **Patronymic gender**: `-евич`, `-ич`, `-іч` (Їжакевич, Ілліч, Кузьмич,
  Лукич) are male — previously "unknown", which produced a feminine mask.
- **Given names mapped to themselves**: Марія, Юлія, Катерина, Тетяна,
  Ірина (and any name that is the only whitelist entry for its first
  letter) were returned unchanged as their own "mask". The original is now
  excluded from candidates; if no other name starts with the same letter,
  any other name is used.
- **All-caps PIB** (`ІВАНОВ ПЕТРО МИКОЛАЙОВИЧ`) had surname and name
  swapped; the "emphasised surname" heuristic now applies only when the
  first word is not itself upper-case.
- `ІПН`, `РНОКПП`, `паспорт` added to the exclude list (were accepted as
  name-like words).
- Bonus: mixed-case-safe case restoration also fixed the long-standing
  `БР 123/… → бр 123/…` loss on unmask — legacy fixtures now restore
  byte-exact (former xfail tests are now regular tests).

### Performance
- Overlap checks in the item collector were O(items²) (`any(...)` over
  all collected spans per candidate) and took ~60% of masking time on
  large files; replaced by position-coverage bytearrays. 5000-line
  benchmark: masking is faster than 3.0.2 despite the broader parser.

### Tests
- `tests/test_recognition.py` (≈55 tests) covering every case above plus
  official-text non-regression.

## [3.0.2] - 2026-09

### Fixed — surname masks no longer reveal the original (audit item 3)
- Up to 3.0.1 a surname mask was `original[:3] + random middle +
  original[-5:]`; for 5–8-letter surnames prefix and suffix overlapped and
  the **whole original was readable inside the mask** (`Ґудзь →
  Ґудузіґудзь`, `Коваль → Ковавриліоваль`, `Сидоренко → Сидкоробренко`,
  `ПЕТРО → ПЕТАЛЕНПЕТРО`). Masks are now fully synthetic
  (`datamasking/masking/surname.py`): the surface form is split into
  stem + inflectional ending by a table of Ukrainian surname suffixes
  (-енко/-енку, -ов/-ова/-ової, -ський/-ського, -ук/-ука, -єць, …), the
  stem is replaced by a faker-derived stem of the same family and similar
  length, and the original ending is re-attached — so grammatical case and
  gender are preserved (`капітану Петренку → капітану Гайденку`,
  `Іванова Марія → Юхимова Марія`). Bare surnames (Ґудзь, Коваль, Шамрай)
  get a whole synthetic surname.
- Collision protection: the engine registers the document's vocabulary
  before masking, and a mask is rejected if it equals any word of the
  document or contains any 5+-letter document word — a mask can no longer
  coincide with another person's real surname (which would make unmask
  replace their occurrences too), regardless of the order in which the
  surnames appear. Checks also reject masks equal to already issued
  masks/originals and masks containing the original or its stem.
- Still deterministic (seeded by the original); the vocabulary is cleared
  after each document so identical inputs give identical mappings.

### Compatibility
- Surname masks differ from those produced by ≤ 3.0.1 (same input → new
  but stable masks). Unmasking of files produced by any earlier version is
  unaffected — it uses the mapping file, not the algorithm (legacy-fixture
  tests for v2.3.0/v2.5.1/v2.6.5 pass unchanged).

### Tests
- `tests/test_surname_mask.py` (≈120 tests): no-leak for the previously
  leaky cases, stem invisibility, endings preserved across cases/genders,
  determinism, no collision with any document word, vocabulary cleared
  between documents, case preservation, whitelist, roundtrips.

## [3.0.1] - 2026-09

Security/CLI hardening after the 3.0.0 audit. All items below were
confirmed reproducible on 3.0.0 and are now covered by in-process CLI tests.

### Fixed — CRITICAL
- **`--encrypt` left the plaintext mapping on disk.** `masking_map_*.json`
  with every original value was written first and never removed; `.enc`
  was written next to it. Now only the `.enc` file is written — plaintext
  never touches the disk. Mapping files (json and enc) are written
  atomically with mode 0600.
- **Encrypted mappings could not be restored via CLI at all**:
  `unmask_data.py … --map x.enc` crashed with `TypeError` on every run
  (`MappingSecurityManager(password)` / missing password argument in
  `unmasking/io.py`, broken since 2.5.0).
- **`--only` silently masked nothing.** The CLI had its own type table
  (`ranks`, `names`, …) that disagreed with `--list-types`/`selective.py`
  (`rank`, `name`, …) and with the README comma form; an unknown name
  only warned while every `MASK_*` flag was already cleared → output
  byte-identical to input, exit 0. `--only/--exclude` now go through
  `extras.selective` (canonical names, plurals, Ukrainian aliases, groups,
  comma or space separated); an unknown type is a usage error (exit 2)
  and nothing is written. `--list-types` prints groups and aliases.
- **`--re-mask N --encrypt` ignored `--encrypt`** and wrote the chain in
  plaintext; the summary also printed a `masking_map_*.json` path that
  was never written. The chain is now written as `masking_chain_*.enc`
  when encrypting and the summary shows the real file.

### Fixed — data safety
- `-o` refuses to point at the input file and refuses to overwrite an
  existing file without `--force` (previously `-i in.txt -o in.txt`
  destroyed the original silently). `--init-config` likewise no longer
  clobbers an existing `config.yaml` without `--force`.
- Mapping and report are written next to the `-o` output (previously
  always in cwd, so unmask auto-pairing could not find them).
- Password handling: `--password-env VAR` with an unset/empty variable is
  a fatal error before any file is written (previously a random password
  was silently generated); empty `--password` rejected; both CLIs read
  `DATA_MASKING_PASSWORD` by default (legacy `MASKING_PASSWORD` /
  `UNMASK_PASSWORD` still accepted on the unmask side).
- Exit codes: `main()` returns 0/1/2 and all entry points
  (`data_masking.py`, `unmask_data.py`, `python -m datamasking`, console
  scripts) propagate it — errors no longer exit 0. Unmask catches
  `ValueError`/`RuntimeError` (bad schema, wrong password, missing
  cryptography) as clean messages instead of tracebacks; `-c FILE`
  without `--password` no longer crashes on the Config dataclass.

### Added — tests
- `tests/test_cli_inprocess.py` (27 tests): mask→unmask through
  `main(argv)` in `tmp_path` for txt/json, `--encrypt` (+ wrong password,
  env var on both sides, generated password to stderr), `--only`
  (canonical/plural/Ukrainian/comma, unknown type), `--exclude`,
  `--re-mask` (plain and encrypted chain), `-o` safety, exit codes.
- `tests/fixtures/legacy_mappings/{v2.3.0,v2.5.1,v2.6.5}/` — REAL
  output/mapping/recovered files produced by the code at those git tags,
  with `tests/test_legacy_mappings.py` asserting current unmask restores
  the original input (case-insensitive) and does not regress vs the old
  version's own restore. Note: v2.3.0's own unmask left 24 lines
  unrestored; current code restores them.

### Known (documented as xfail / next)
- `БР 123/…` restores as `бр 123/…` — case of the BR prefix is lost on
  restore (long-standing, all versions).
- Multi-pass (`--re-mask`) unmask can restore a wrong rank when rank
  masks of different passes overlap as substrings (e.g. pass 2 maps both
  `лейтенант → головний майстер-сержант` and
  `головний майстер-сержант → майстер-сержант`); reproduced on
  `input_example.txt`, single-line cases are fine.

## [3.0.0] - 2026-07

**Major release: пакетна структура.** Повна зворотна сумісність:
старі імпорти працюють через shim-и, mapping-файли 2.x розмасковуються
без змін, CLI-скрипти та їхні аргументи не змінилися.

### Changed — BREAKING (import paths)
- Увесь код переїхав в один top-level пакет **`datamasking`**:
  `masking/` → `datamasking/masking/`, `unmasking/` → `datamasking/unmasking/`,
  `modules/` → `datamasking/extras/`, `rank_data.py` → `datamasking/rank_data.py`,
  `diagnose_mapping.py` → `datamasking/diagnose.py`. Це прибирає загальні
  top-level імена (`modules`, `rank_data`), які конфліктували б у
  site-packages.
- Старі пласкі шляхи (`import masking`, `from modules.tools import …`,
  `from rank_data import …`) працюють з checkout репозиторію через
  кореневі shim-и з `DeprecationWarning`; `sys.modules`-аліаси гарантують
  єдиний стан модулів (живі прапорці `MASK_*` спільні для обох шляхів).
  У wheel shim-и не потрапляють.

### Added — packaging
- **`pyproject.toml`**: `pip install .`; extras `[security]` (cryptography),
  `[yaml]` (pyyaml), `[full]`, `[dev]`; ядро залежить лише від faker.
- **Console scripts**: `data-mask`, `data-unmask`, `data-masking-diagnose`;
  запуск модулем: `python -m datamasking mask|unmask`.
- Єдине джерело версії — `datamasking/_version.py` (без імпортів,
  setuptools читає статично).

### Changed — release pipeline
- `release.yml` переписано під нову структуру: PyInstaller
  hidden-imports `datamasking.*`, збірка та публікація wheel+sdist,
  smoke-тест wheel (console scripts + перевірка, що shim-и не втекли у
  site-packages), реальний mask→unmask roundtrip зібраних Windows-exe
  з перевіркою маскування/відновлення ІПН, dry-run режим
  (`workflow_dispatch`) з будь-якої гілки без тега, dev-версії
  автоматично позначаються pre-release.

### Fixed
- `check_mapping_version` відправляв mapping версії 3.x у v1-логіку
  розмаскування; major/minor тепер парсяться числами (те саме у
  валідації схеми `unmasking/io.py`, включно з major ≥ 10).
- Застарілий кореневий `__init__.py` змушував PyInstaller шукати модулі
  в батьківській директорії — Windows-exe збирався без пакета; файл
  видалено, усі PyInstaller-виклики отримали явний `--paths=.`.
- `datamasking/__init__` ліниво делегує метадані (PEP 562):
  `diagnose_mapping.py` знову stdlib-only і не потребує faker.
- `extras/re_mask.py` штампував захардкоджену версію "2.6.0" у нові
  chain-mapping; сім модулів `extras/*` несли застарілі локальні
  `__version__` — всюди єдина версія пакета.

### Documentation
- README (EN/UK) і INSTALL.md переписані під пакетну структуру:
  pip-установка з extras, консольні команди, приклади
  `datamasking.extras.*`, оновлені інструкції локальної PyInstaller-збірки.

## [2.6.10] - 2026-07

### Removed
- Rank **«рекрут»** removed from all rank lists: `RANK_DECLENSIONS`,
  `ARMY_RANKS` (rank_data.py), army regex in `RANK_PATTERNS`
  (masking/constants.py) and its copy in `modules/tools.py`, plus README
  rank tables and examples. The rank is no longer recognized in text and
  is never produced as a mask.

### Note
- Removing «рекрут» from the army hierarchy shifts deterministic mask
  choices for adjacent low ranks — the same input text may now mask ranks
  differently than in ≤2.6.9. Unmasking of old files is unaffected:
  it uses the mapping JSON, not the hierarchy.

## [2.6.9] - 2026-07

### Fixed
- Official letter openings are no longer masked as PIB:
  `Повідомляємо Вам, що …` was treated as "Surname Name". Words with
  1st/2nd-person-plural verb endings (`-ємо`, `-имо`, `-емо`, `-єте`,
  `-ите`, `-ете`) are rejected as name candidates; pronouns
  `Вам/Вами/Ваш(-а/-е)` and common verbs (`Повідомляємо`, `Просимо`,
  `Направляємо`, `Надаємо`) added to `EXCLUDE_WORDS`. Real PIB after such
  phrases is still masked.

## [2.6.8] - 2026-07

### Added
- **Standalone ranks in quotes are now masked.** A rank wrapped in quotes as
  a value on its own — `«молодший сержант»`, `звання «капітан» присвоєно`,
  or log lines `… → «молодший сержант» …` — is masked even without an
  accompanying PIB. Only exact known rank forms (`ALL_RANK_FORMS`) inside the
  quotes are touched; arbitrary quoted text (`«важливо»`, `«138»`) is left
  alone. Quotes stay in place; unmask restores via the `rank` mapping.

### Known limitation
- If a masked rank happens to collide with a *different, unmasked* bare rank
  elsewhere in the same line (e.g. `капітан «майор»` where `майор` masks to
  `капітан`), roundtrip may be ambiguous — an inherent property of
  deterministic masking on collisions, not specific to quotes. Realistic
  formats (one quoted rank, or several distinct quoted ranks) round-trip
  correctly.

## [2.6.7] - 2026-07

### Fixed
- **PIB preceded by service labels / noise is now masked.** In lines like
  `ПІБ: Петренко Іван Васильович` or log lines
  `… ІПН=3698521592 — ПІБ «138» → «Міронов Андрій Петрович» …` the real name
  was skipped: the PIB anchor latched onto `ІПН=…` (starts uppercase) or the
  marker `ПІБ`, then stopped. Now `is_pib_anchor` strips trailing punctuation
  and rejects tokens containing digits/`=`; `ПІБ` and `звання` are excluded
  markers.

### Known limitation
- A bare rank with **no** following PIB (e.g. `звання «…» → «молодший сержант»`)
  is still not masked — long-standing behavior that avoids false positives on
  rank words in prose; independent of this fix.

## [2.6.6] - 2026-06

### Fixed
- **Quoted values are now masked.** Names, rank+PIB and IPNs wrapped in quotes
  (`«…»`, `"…"`, `„…“`) were skipped because words stuck to the quote chars
  (`«Петренко`, `сержант»`) and only `,.!?;:` was stripped. Quotes are now
  stripped in recognition (`looks_like_name`, `is_pib_anchor`,
  `is_likely_surname_by_case`, PIB/rank token extraction) and normalized to
  spaces in `normalize_string`. Quotes stay in place; roundtrip preserved.
  Note: a bare rank without a following PIB is still not masked (unchanged
  behavior, independent of quotes).

## [2.6.5] - 2026-06

### Changed
- The combined-unmask-regex fallback (v2.6.4) now logs a `WARNING` when the
  alternation regex fails to compile, instead of silently switching to the
  slow per-mask path

## [2.6.4] - 2026-06

### Performance
- Unmask of non-rank data is now a single alternation-regex pass instead of
  one full-text scan per mask — ~10× faster on large documents
  (278 KB: ~30 s → ~2.8 s). Longer masks take priority over substrings;
  per-mask occurrence counter keeps instance tracking exact. Slow per-mask
  path kept as fallback for masks that break regex compilation

## [2.6.3] - 2026-06

### Fixed
- Lettered sub-items no longer masked as initials: `п. В. Петренко` (item B),
  `ст. А. Кодексу`, `абз. Б. …` etc. — when a service abbreviation
  (`п.`, `пп.`, `ч.`, `ст.`, `абз.`, `гл.`, `розд.`, …) directly precedes an
  initials+surname pattern, the leading letter is treated as a clause marker,
  not a name

## [2.6.2] - 2026-06

### Fixed
- Windows: close log file handlers before `os.unlink()` in tests
  (`PermissionError: [WinError 32]` from held file locks)

## [2.6.1] - 2026-06

### Changed
- `docs/README.md` translated to English; Ukrainian original moved to
  `docs/README_UK.md`; both cross-linked

## [2.6.0] - 2026-06

Release rollup of 2.5.2–2.5.8 (reversible initials, instance tracking fixes,
live `MASK_*` flags, O(n) replacements, threat model docs, stderr passwords).

### Changed
- Version strings synchronized across all file headers (were stuck at 2.5.1)
- Historical "extracted during vX refactoring" phrases pinned to v2.5.0
  so they no longer drift with version bumps

## [2.5.8] - 2026-06

### Performance
- Replacement loops (mask engine, initials phase, both unmask passes) build
  the result via segment join instead of rebuilding the whole string per
  replacement — O(n) instead of O(n²) on large documents

### Fixed
- Mask engine processes items in document order: instance numbers now match
  occurrence order (was reverse — wrong original could be restored when two
  different values masked to the same string)

## [2.5.7] - 2026-06

### Security
- Generated encryption passwords are printed to **stderr** (not stdout) with
  a "shown once" warning — keeps them out of redirected output, pipes and
  CI logs

## [2.5.6] - 2026-06

### Changed
- README updated for the package architecture (`masking/`, `unmasking/`,
  `__main__.py`), initials masking documented
- README: new "Модель загроз та обмеження" section — honest statement that
  this is pseudonymization (partial digit/letter preservation, deterministic
  unsalted hashing, rank shift ±1-2, date shift ±30 days)
- Wrapper docstrings: corrected `python -m` mention (actual invocation is
  `python . mask` / `python . unmask` from the repo root)

## [2.5.5] - 2026-06

### Changed
- `modules/rank_data.py` is now a re-export of the root `rank_data.py`
  (was a full 636-line copy that could silently diverge)

## [2.5.4] - 2026-06

### Fixed
- `data_masking.MASK_*`, `DEBUG_MODE`, `PRESERVE_CASE`, `HASH_ALGORITHM` are
  live again: reads and writes through the wrapper delegate to
  `masking.constants` (after the v2.5.0 refactoring writes were silently
  ignored — broken backward compatibility)

### Changed
- Removed unused imports in `masking/cli.py` (`SelectiveFilter`,
  `apply_filter_to_globals`, `ReMasker`)

## [2.5.3] - 2026-06

### Fixed
- Repeated text dates (`06 жовтня 2025 року` twice in a document) now track
  instances `[1, 2, ...]` — previously only the first occurrence was restored
  by unmask
- Text date masking inside the engine is now deterministic (the internal copy
  of the function never seeded the RNG)

### Changed
- Removed duplicated `_mask_date_text` implementation (~50 lines);
  it is now an alias of `mask_date_text`

## [2.5.2] - 2026-06

### Fixed
- **Initials are now reversible**: masked initials (`Іванов П.А.` etc.) are stored
  in the mapping under new `initials` category — unmask restores them
- Initials regexes no longer match across line breaks (`П.А.\nСлово` false positive)
- Main PIB parser no longer re-masks surnames already masked by the initials
  phase (nested masks broke unmask)
- Initials mapping is written in document order — instance tracking stays
  consistent with occurrence order

### Added
- `tests/test_initials.py` — 27 tests covering all formats and mask→unmask roundtrip
- Version asserts in tests are now dynamic (compare against `masking.constants`)

## [2.5.1] - 2026-04

### Fixed
- Unmask broken for v2.3+ mappings (`check_mapping_version` fell through to v1 logic)
- `_mask_initial` now uses surname as seed context (different PIBs produce different initials)
- `_UA_UPPER` completed with missing letters (Ї, Є, Ґ, Щ, Ч, Ш, Й)

### Changed
- Performance: `EXCLUDE_WORDS` and `RANKS_LIST` cached as `frozenset` for O(1) lookups
- Performance: `normalize_broken_ranks` regex compiled once (lazy cached)

## [2.5.0] - 2026-04

### Changed
- **Refactoring**: split `data_masking.py` (2654 lines) into `masking/` package with 8 modules:
  `constants`, `helpers`, `language`, `context`, `mask_personal`, `mask_military`, `engine`, `cli`
- **Refactoring**: split `unmask_data.py` (1369 lines) into `unmasking/` package with 4 modules:
  `helpers`, `engine`, `io`, `cli`
- Root-level `data_masking.py` and `unmask_data.py` are now thin wrappers with full backward compatibility

### Added
- `__main__.py` — run as `python . mask [args]` or `python . unmask [args]`
- `masking/` package — modular masking implementation
- `unmasking/` package — modular unmasking implementation
- PIB masking with initials: `Іванов П.А.`, `П. Агранов`, `К.П. Іванов`, `Т. А. Сидоренко`, `КОВАЛЕНКО І.В.`

## [2.3.2] - 2026-04

### Fixed
- Rank and PIB masking in lines with section numbering (e.g. `20.1.2.1.`)
- Trailing punctuation (`,`) preserved when extracting PIB words
- CI: release workflow handles existing releases (create or upload)

## [2.3.1] - 2026-03

### Fixed
- Unicode output crash on Windows (PyInstaller cp1252 encoding issue)
- Replaced Cyrillic text in argparse help with English for cross-platform compatibility
- Added PyInstaller runtime hook to force UTF-8 on Windows

### Changed
- CI: replaced softprops/action-gh-release with `gh` CLI
- CI: opted into Node.js 24 for GitHub Actions runners
- Docs: updated copyright year range to 2025-2026

## [2.3.0] - 2026

### Added
- `modules/security.py` — AES-256-GCM encryption/decryption for mapping files
- `modules/config.py` — YAML + ENV + CLI configuration with priority chain (CLI > ENV > YAML > Default)
- `modules/masking_logger.py` — structured logging (JSON + colored console output)
- `modules/selective.py` — `--only` / `--exclude` filters for selective masking
- `modules/re_mask.py` — multi-pass re-masking with chain tracking
- `modules/tools.py` — atomic masking functions for programmatic API usage
- `modules/password_generator.py` — cryptographically secure password generation
- CI/CD: GitHub Actions for linting, testing (Python 3.13, 3.9 compat), and releases
- CI/CD: Windows binary builds via PyInstaller

### Changed
- Complete migration to `modules/` package architecture
- UTF-8 encoding fixes (mojibake prevention)

## [2.2.14] - 2025

### Changed
- Improved code documentation with detailed docstrings
- Added inline comments for complex logic
- Improved block comments for code sections

## [2.2.13] - 2025

### Changed
- Merged `data_masking.py` (v2.2.10) and `data_masking_v2_2_12_fixed.py`
- Preserved all bug fixes from v2.2.12

## [2.2.12] - 2025

### Fixed
- Bug #18: `mask_rank()` did not preserve Title Case for multi-word ranks
  ("Старший Лейтенант" now correctly maps to "Майор" in Title Case)

## [2.2.11] - 2025

### Fixed
- Bug #16: `mask_rank()` did not preserve case when using `.title()`
  ("Капітан" now correctly maps to "Майор" in Title Case)
- Bug #17: `mask_name()` did not apply case for names already in mapping
  ("петро" now correctly maps to "павло" in lowercase)

## [2.2.10] - 2025

### Fixed
- Bug #15: "старшого\nсержанта" was incorrectly masked as "старшого старшого сержанта"
  Added `normalize_broken_ranks()` function to handle line-broken ranks
- Restored full report format and statistics output

## [2.1.16] - 2025

### Added
- Abbreviation whitelist support (ЗСУ, МОУ, ВСУ, etc. are no longer masked)

## [2.0.0] - 2025

### Added
- Instance tracking for all masked values
- Deterministic masking via blake2b hash-based seed generation
- v2.0 mapping file format with per-instance tracking
- Support for Ukrainian military ranks with all grammatical cases (nominative, genitive, dative, instrumental)
- Gender-aware masking (male/female rank forms)
- Case preservation (UPPER, Title, lower)
- Support for "у відставці" / "в запасі" / "на пенсії" suffixes

### Supported data types
- PIB (names, surnames, patronymics) with declension support
- IPN (10-digit tax identification numbers)
- Passports (AA123456) and ID passports (9-digit)
- Military IDs (МТ123456)
- Military ranks (Army, Navy, Legal, Medical services)
- Brigades, military units (в/ч А1234)
- Order numbers (наказ №123)
- BR numbers (75/25/3400/Р)
- Dates (DD.MM.YYYY with ±30 day shift)
