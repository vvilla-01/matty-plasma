# English number-pad data

`keypad-en.txt` and `keypad-context.txt` are data adaptations distributed under [Creative Commons Attribution-ShareAlike 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The license covers these data indexes. The vocabulary was filtered, reordered and grouped by number, with additional conversational terms, contractions, partial spellings and completions. The context index contains ranked continuations from repeated word pairs and triples, including short conversational lists with one intervening word.

- [wordfreq 3.1.1](https://pypi.org/project/wordfreq/3.1.1/) data, copyright 2022 Robyn Speer. See the [complete upstream attribution notice](wordfreq-NOTICE.md). Credits include the freely available SUBTLEX word lists by Marc Brysbaert and colleagues, OpenSubtitles via OPUS, Wikipedia, ParaCrawl, Google Books Ngrams and the University of Leeds.
- Grady Ward’s [Moby Word Lists](https://www.gutenberg.org/ebooks/3201), placed in the public domain by the author. The [source page](https://www.gutenberg.org/files/3201/3201-h/3201-h.htm) links to the common dictionary and the two frequency lists.
- [Tatoeba](https://tatoeba.org/en/downloads) contributors, [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). Only the English CC0 subset was used, from the December 19, 2026 export.

- Tao Chen and Min-Yen Kan (2013), [Creating a Live, Public Short Message Service Corpus: The NUS SMS Corpus](https://arxiv.org/abs/1112.2468). The [collection described by Chen](https://kite1988.github.io/) supplied statistics from the training partition of the [public English SMS archive](https://github.com/kite1988/nus-sms-corpus). Only aggregate counts and rankings of reviewed vocabulary are used. No message bodies or sender information are included.

The 0.21 context index also groups repeated continuations by opening phrase, related vocabulary and two-digit prefix. Each requires support from two or more distinct training messages. Its vocabulary and data license are unchanged.

## Reproduce the indexes

Use a development environment with Python and `msgpack`. Place these inputs together in a directory.

1. Extract `wordfreq/data/large_en.msgpack.gz` from the 3.1.1 wheel.
2. Save `common.txt`, `freq.txt` and `freq-int.txt` from Moby.
3. For context regeneration also save [eng_sentences_CC0.tsv.bz2](https://downloads.tatoeba.org/exports/per_language/eng/eng_sentences_CC0.tsv.bz2). This export changes weekly. Use the pinned snapshot to reproduce the context index. Review changes in the source, license and evaluation before updating its digest.

4. For context regeneration also save [smsCorpus_en_xml_2015.03.09_all.zip](https://github.com/kite1988/nus-sms-corpus/blob/master/smsCorpus_en_xml_2015.03.09_all.zip) as `nus.zip`. Only the training partition contributes to the index. See the [split and evaluation](../docs/prediction.md).

Run `python3 tools/build_keypad.py DIRECTORY`. The generator verifies each input against its pinned SHA-256 digest before parsing. Omitting the context snapshot leaves the checked-in context index intact. Building the RPM and typing both use the checked-in indexes offline. Neither source corpus is bundled.
