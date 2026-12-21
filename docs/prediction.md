# Predictive typing from the couch

On the standard telephone layout, **8378464** can spell both **testing** and **vesting**. In 0.15 the offline dictionary contained only the second spelling. Even the best ranking could not retrieve a missing entry. The fix in 0.16 covers ordinary inflections, common chat abbreviations, contractions and Matty vocabulary.

## Using the HP MCE remote

| Input | Effect |
|---|---|
| 2–9 | Enter one digit per letter. The highlighted guess is already in the draft. |
| * | Cycle alternatives. After a space, insert the first next-word suggestion if one is showing. Press again to cycle. |
| Left | Step back through alternatives after cycling in the message field. |
| OK or Right | Accept a pending choice. On a receiver mapped to Enter, another OK can send the finished draft if Enter to send is enabled. |
| 0 | Finish the current word and add a space. Type digits immediately to ignore the next-word suggestions. |
| Clear | Remove one digit from a typed word. Undo a whole next-word suggestion before accepting it. |
| 1 or # | Cycle punctuation or switch input mode. Multi-tap is useful for uncommon names. |

For a shorter route to “testing”, press **83784** and then **\***. For “see you later”, press **733 → 0 → \* → 0 → \***. Pressing a space never inserts a suggested word on its own.

## Research and choices

- **Context and ambiguity.** [Gong, Tarasewich and MacKenzie](https://www.yorku.ca/mack/Nordichi2008-p152.pdf) studied how contextual ordering affects the number of presses needed on ambiguous keypads. Matty uses a compact word-pair and three-word model with a few conversational preferences. It uses two preceding words when available, then one, then the default ranking. “Going” promotes “home” for 4663, while “sounds” favors “good”.
- **Frequency and coverage.** [wordfreq](https://pypi.org/project/wordfreq/3.1.1/) brings modern usage and inflected forms. [Moby](https://www.gutenberg.org/ebooks/3201) preserves less common words. The combined index covers 77,333 vocabulary entries, plus partial spellings. Word forms compete by frequency and conversational priority. Early prototypes placed completions before many full matches and cost more button presses. The final index keeps full matches ahead of longer completions.
- **Whole-word predictions.** The [Tatoeba CC0 export](https://tatoeba.org/en/downloads) supplied 41,516 English sentences. Only repeated continuations with at least three observations are kept, with bounded lists and some local chat phrases. Version 0.16 had 10,150 indexed contexts. Version 0.17 combines these counts with repeated short conversational phrases for a total of 10,366 contexts. A [study of the attention cost of suggestions](https://research.google/pubs/a-costbenefit-study-of-text-entry-suggestion-interaction/) informed the decision to offer three next words briefly after a space. They never take focus or obscure the draft. [Traditional T9](https://ddimo.eu/tt9/manual/) also supports stepping backward through candidates, useful when overshooting with a remote.
- **Offline operation.** Prediction uses two sorted read-only indexes, loaded on first use. Matty reads at most 43 characters before the current word in the chat editor to extract two words. Explicit alternate choices are held in a bounded map for the current editing session. Focus loss, channel change, account change and mode preference changes clear the map. No message history, contacts, private vocabulary file, global keyboard hooks, model downloads or network service are used. Passwords and one-time codes stay literal. Search uses the word list without chat context.
- **Alternatives.** A generic spelling corrector can change the typed number sequence. A speech model would add a large dependency and solves a different task. The [Android LatinIME English word list](https://android.googlesource.com/platform/packages/inputmethods/LatinIME/+/refs/heads/main/dictionaries/en_US_wordlist.combined.gz) was useful for comparison but lacked the conversational word pairs needed here. The data sources and reproduction instructions are in the [index notice](../matty/keypad-NOTICE.md).

## Improvements in 0.17

After “I don’t ” or “i dont ”, press **5 6** then **\*** for “know”. After “the voice ”, **2 4** followed by two presses of **\*** completes “channel”. The predictor recognizes casual spellings in the last two words without rewriting the draft. It can add up to two likely completions after two or more digits. Each must match the digits already typed, save at least two letters and follow all exact spellings.

The new context index blends the Tatoeba counts with repeated pairs and triples from the English [NUS SMS Corpus](https://github.com/kite1988/nus-sms-corpus) collected by [Tao Chen and Min-Yen Kan](https://arxiv.org/abs/1112.2468). The generator uses a small reviewed vocabulary for SMS, normalizes common contractions, stops at punctuation or excluded tokens and counts a continuation at most once per distinct normalized message. A phrase needs at least three distinct messages to influence the score. Each qualifying occurrence adds 20 to its Tatoeba count to give conversational usage more influence. The output holds up to 24 choices per context. Some phrases, such as “join the voice channel”, have explicit priorities for Matty.

Using the same deduplication and SHA-256 split as 0.16, the first byte values 0–39 select 7,374 training messages, 40–49 select 1,852 validation messages and 50–255 select the unchanged 37,606-message evaluation set. No test message is used to build the model. The evaluation counts 379,485 non-initial words across the held-out messages, including cases with no suggestions.

| Measurement | 0.16 | 0.17 |
|---|---:|---:|
| Correct next word first | 19,677 (5.19%) | 29,414 (7.75%) |
| Correct next word within three | 34,290 (9.04%) | 48,863 (12.88%) |
| Positions with any suggestion | 253,497 | 286,271 |
| Correct first spelling after entering all digits | 79.80% | 80.25% |
| Correct spelling within three after all digits | 88.14% | 88.14% |

The correct next word was in the strip 14,573 more times. Suggestions are still optional. This simulation scores English and regional SMS shorthand. It cannot measure typing speed, attention cost or performance on an individual’s conversations.

## Original 0.16 evaluation

I compared the 0.15 index, the expanded word list alone, and the complete 0.16 predictor on the [NUS English SMS corpus](https://github.com/kite1988/nus-sms-corpus). The development split contained 9,226 distinct normalized messages. The final split below was held out during tuning and contained **37,606 messages and 417,091 word occurrences**. These measurements are from a simulated keypad, not a timed human typing study.

| Configuration | First choice | Within three | Reachable | Extra * presses per 100 shared words |
|---|---:|---:|---:|---:|
| 0.15 | 66.94% | 78.45% | 78.98% | 19.62 |
| Expanded vocabulary | 78.84% | 88.14% | 91.28% | 11.99 |
| Expanded vocabulary and context | 79.80% | 88.14% | 91.28% | 10.78 |

For words with three or more letters, first choice improved from 67.83% to 80.20%. The top three contained the correct spelling 87.29% of the time. In the separate next-word test, 34,290 of 379,485 non-initial words appeared in the three suggestions before the first digit. The model offered suggestions for 253,497 of those positions. This is most useful for familiar phrases. Uncommon names, multilingual chat, punctuation and local abbreviations remain difficult.

The cost measure follows the idea of [counting actual key actions](https://www.yorku.ca/mack/hcimobile02.html). It counts forward presses of * on full sequences for 327,634 words available in both versions, including any intervening choices. It excludes the identical digit presses, spaces, optional shortcuts, correction, time spent reading and multi-tap fallback. The reduction of about 45% applies to these **extra selection presses** only.

The check lowercases Latin words and contractions, strips numeric material, links, addresses and placeholders, and deduplicates normalized messages. The first SHA-256 byte of each normalized message assigns values below 50 to development. It uses the two previous reference words with context reset for every message. It does not simulate mistyping, learning, or context interruptions at punctuation. The historical SMS sample includes regional language and texting shorthand. Results will vary with a person's vocabulary and server. No SMS messages are packaged.

To evaluate the checked-out predictor against the 0.15 vocabulary, use the [English XML archive](https://github.com/kite1988/nus-sms-corpus/blob/master/smsCorpus_en_xml_2015.03.09_all.zip) with the checkout's Qt Python environment. The script verifies the archive digest before reading it and prints only aggregate results.

```bash
git show 8f219a8:matty/keypad-en.txt > /tmp/previous-index.txt
python3 tools/check_keypad_corpus.py smsCorpus_en_xml_2015.03.09_all.zip --baseline /tmp/previous-index.txt
```

Pass `--development` to score just the validation partition. To compare historical prediction rates, run the benchmark on the corresponding version of the app using the same English ZIP. The 0.16 benchmark reports top-three hits. Count the first element alone for first-choice accuracy.
