# Translations

Snipux speaks English, Spanish (`es`), Portuguese as spoken in Brazil
(`pt_BR`), German (`de`), French (`fr`), Japanese (`ja`) and Simplified
Chinese (`zh_CN`). It follows the system's language unless one is picked in
Settings → General → Language, and a change applies the next time it
starts.

**None of the translations has been read by a native speaker yet.** They were
written in one go when the languages were added, aiming for the same short,
plain tone as the English. Expect the odd stiff or wrong phrase. Corrections
are very welcome, and are the easiest change there is to make.

## How it works

- Every piece of text a user sees is written in English in the code, inside
  `tr("...")`, or `ntr("{n} file", "{n} files", count)` when it counts
  something (`snipux/i18n/`).
- `snipux/i18n/catalogs/<language>.json` maps that English to the
  translation. English has no catalog: the code is the English.
- A counted entry is a list of forms: two (one, many) in Spanish, Portuguese,
  German and French; one in Japanese and Chinese. French and Portuguese use
  the singular for 0 too.
- `{name}` placeholders are filled in after translating, so a translation
  may move them anywhere in the sentence. It must keep every one of them,
  spelt exactly as in the English.
- Anything missing or malformed shows the English rather than failing.
- Qt's own words -- the buttons of a standard dialog, the file chooser, the
  menu of a text field -- come from Qt's `qtbase_<language>.qm`, which ships
  with Qt.
- Not translated, on purpose: the log, the crash log, `snipux --help`, the
  stamps' badge words (NEW, FIXED, BUG, TODO, OK, NO), anything the user
  typed, and what `snipux mcp` tells an AI tool (docs/MCP.md).

## Correcting a translation

Edit the value in `snipux/i18n/catalogs/<language>.json`. Keep the
`{placeholders}` and key combinations like `Ctrl+Alt+S` as they are, then run

```sh
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_i18n_catalogs.py
```

which checks every catalog against the code: nothing missing, nothing left
over, the same placeholders as the English. German and French run about a
third longer than English; if a translation is much longer than that, look
at where it shows -- most bars and buttons have room, not unlimited room.

## Changing English text

Changing the English changes the key, so every catalog needs the entry
renamed and re-translated. `python -m tests.translations` lists what each
catalog is missing and what it holds that nothing uses any more.

## Adding a language

1. Add it to `LANGUAGES` in `snipux/i18n/languages.py`, by its own name, and
   to `_ONE_FORM` / `_ZERO_IS_ONE` there if its counted words need it.
   `language_for_locale` maps the system's locale to it.
2. Copy a catalog to `snipux/i18n/catalogs/<code>.json` and translate every
   value.
3. Add the code to `QT_LANGUAGES` in `packaging/bundle_data.py`, so the
   bundles keep Qt's `qtbase_<code>.qm` for it.
4. Run the whole suite, and look at Settings, the bars and the tour in it.
