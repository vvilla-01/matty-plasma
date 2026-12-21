# Predictive typing from the couch

On the standard telephone layout, **8378464** can spell both **testing** and **vesting**. In 0.15 the offline dictionary contained only the second spelling. Even the best ranking could not retrieve a missing entry. The fix in 0.16 covers ordinary inflections, common chat abbreviations, contractions and Matty vocabulary.

## Using the HP MCE remote

| Input | Effect |
|---|---|
| 2–9 | Enter one digit per letter. The highlighted guess is already in the draft. |
| * | Cycle alternatives. After a space, insert the first next-word suggestion if one is showing. Press again to cycle. |
| Left | Step back through alternatives after cycling in the message field. |
| OK or Right | Accept a pending choice. At the end of a chat draft a T9 word gets a space automatically. On a receiver mapped to Enter, another OK can send the finished draft if Enter to send is enabled. |
| 0 | Finish the current word and add a space. An automatic space is reused. Type digits immediately to ignore the next-word suggestions. |
| Clear | Remove one digit from a typed word. Undo a whole next-word suggestion before accepting it. |
| 1 or # | Cycle punctuation in place of an automatic space, or switch input mode. Multi-tap is useful for uncommon names. |

For a shorter route to “testing”, press **83784** and then **\***. For “see you later”, press **733 → OK → \* → OK → \***. Pressing a space never inserts a suggested word on its own.

After you use **\*** to pick an alternate spelling or try a next word, a digit from 2 through 9 can begin the following word immediately. **OK** or **Right** confirms the word and shows the next suggestions. Sending drops the last automatic space. Editing in the middle of a draft, searching, multi-tap, numeric mode and secret fields keep manual spacing.

## Improvements in 0.22

The predictor recognizes 87 more shorthand forms and 147 new conversation prompts. It expands abbreviations only to look up likely continuations. Your draft keeps the text you typed. Short forms like “r” can make the strip offer “u” and “ur”. Spelling out “you” or “your” in the recent context restores those forms immediately.

| At the end of a draft, after a space | First suggestion with **\*** |
|---|---|
| how r | u |
| how r u | doing |
| how are | you |
| omw | home |
| idk | if |
| lmk | when |
| anyone wanna | play |
| the invite | link |
| you are on | mute |

Broad prompts such as “do you” keep a preferred first choice and let the offline model rank the alternatives. Rare repeated continuations receive a smaller weight. Two matching digits can offer a second common completion when the context leaves a slot open. Complete dictionary spellings still come first.

| Same held-out messages | 0.21 | 0.22 |
|---|---:|---:|
| Correct next word first, before digits | 33,678 (8.87%) | 34,867 (9.19%) |
| Correct next word among three, before digits | 58,090 (15.31%) | 60,078 (15.83%) |
| Positions with suggestions | 375,391 (98.92%) | 377,290 (99.42%) |
| Correct among three when shown | 15.47% | 15.92% |
| At least four digits, correct among three before digits | 13,737 (7.22%) | 14,266 (7.50%) |
| At least four digits, correct among three after two digits | 55,776 (29.33%) | 57,569 (30.27%) |
| Correct first spelling after entering all digits | 80.28% | 80.28% |

Across 379,485 prediction opportunities in 37,606 held-out [NUS English SMS](https://github.com/kite1988/nus-sms-corpus) messages, the correct next word appeared 1,988 more times among the first three. Of those gains, 529 involved words requiring at least four digits. The two-digit test used the same 190,180 longer words, including positions where the strip stayed empty. Shorthand is common in this historical sample, so results will vary with writing style. The evaluation counts matches and does not measure typing speed or distraction.

The two packaged indexes are unchanged. When a phrase has a complete set of suggestions, Matty skips loading and scoring the statistical index for that lookup. The predictor uses only the last three words up to the cursor and forgets the shorthand style as soon as the relevant words fall out of that context. Nothing is learned from stored chat or shared across users.

## Improvements in 0.21

After “talk to you ” press **\*** for “later”. Try “push to ” for “talk”, “my mic is ” for “muted” or “the new ” for “channel”. If the next word you want is missing, type its first two digits. After “good luck ”, press **8 6 → \*** for “tomorrow” or **8 6 → \* → \*** for “today”. Press **OK** to accept and add a space.

Matty now checks how conversations begin, groups related words such as days of the week and device names, and reduces suggestions that repeat the previous word. Two digits search more contextual alternatives. For sparse matches Matty can also offer common chat words with that prefix. All complete spellings still come first. Category names and the channel management search field accept T9 with the same dictionary as other searches. Next-word suggestions are confined to chat.

| Held-out simulation | 0.20 | 0.21 |
|---|---:|---:|
| Correct next word first, before digits | 33,432 (8.81%) | 33,678 (8.87%) |
| Correct next word among three, before digits | 57,540 (15.16%) | 58,090 (15.31%) |
| Positions where suggestions appeared | 375,391 (98.92%) | 375,391 (98.92%) |
| Correct among three when shown | 15.33% | 15.47% |
| Four or more letters, correct among three before digits | 13,505 (7.10%) | 13,737 (7.22%) |
| Four or more letters, correct among three after two digits | 22,830 (12.00%) | 55,776 (29.33%) |
| Correct first spelling after entering all digits | 80.28% | 80.28% |

Both versions used the same 37,606 held-out messages from the [NUS English SMS archive](https://github.com/kite1988/nus-sms-corpus). The simulation uses the three most recent reference words, or fewer at the start of a message. The two-digit test counts only the 190,180 non-initial words requiring at least four digits, including those with no suggestions. Among them, 43,682 words appeared in the first three after two digits despite being absent before typing. The comparable count in 0.20 was 10,953. The gain before typing was smaller at 550 more matches in 379,485 opportunities. These are matches in the picker. They do not measure typing speed or account for reading and cycling choices.

The [generator](../tools/build_keypad.py) adds 219 opening contexts, 24 groups and 55 prefixes from the training partition only. Each choice must occur in at least two distinct normalized training messages. The vocabulary and original context rows are unchanged. The predictor uses a sparse lookup table for the 162,111 vocabulary rows and decodes the packaged word counts on demand. The small cache holds only published count lists and their scores. It receives no lookup phrases, typed digits or draft text. No additional downloads, user files or permissions are required.

## Improvements in 0.20

The chat composer checks up to three words at the cursor. After “how are you ”, press **\*** for “doing”. The same button after “where are you ” gives “now”, and after “when are you ” it gives “free”. This works with “u” too. Press **8 6** then **\*** after “how are you ” to complete “today”. A line break or punctuation ends the previous phrase.

Specific questions and common voice, clip and chat phrases take priority. Other contexts use the previous two-word model. Short lists for topics such as weekdays and audio devices supply additional choices. A word requiring at least four digits receives a 25% boost when ranking the remaining suggestions. Sparse results can include general words such as “i”, “you” or “and”. A lookup across an unfamiliar name now keeps the model's internal counts out of the suggestions. All processing is local. The two data indexes are unchanged.

| Simulated next word | 0.19 | 0.20 |
|---|---:|---:|
| Correct first | 32,094 (8.46%) | 33,432 (8.81%) |
| Correct within three | 55,230 (14.55%) | 57,540 (15.16%) |
| Correct within three for words of at least four digits | 12,725 (6.69%) | 13,505 (7.10%) |
| Positions with suggestions | 334,513 (88.15%) | 375,391 (98.92%) |
| Correct within three when suggestions appeared | 16.51% | 15.33% |

Both runs used 37,606 held-out English SMS messages and 379,485 opportunities, including 190,180 words with four or more digits. The correct word appeared 2,310 more times, including 780 more matches among those longer words. The tradeoff is more frequent suggestions. A smaller share of the displayed lists contained the right word. Most next words still need typing. Across all 417,091 words, the first spelling after entering every digit remained correct 80.28% of the time.

The benchmark supplies up to three previous reference words for 0.20 and two for 0.19. It uses the same normalized words and message boundaries as the earlier runs. This simulation does not measure typing speed, distraction or individual conversations.

## Improvements in 0.19

T9 combines the last pair of words, the last word alone and a continuation with one intervening word. For example, “see Taylor” can offer “tomorrow” even if the name is absent from the model. Pressing **8 6** keeps “tomorrow” available after “to”. For “call Taylor”, try **5 2** then **\*** to complete “later”. In Matty conversations, “are you still” leads with “there”, “share the” with “link” and “testing the” with “mic”.

The generator now keeps up to ten repeated counts per conversational row from the same training partition. Its reviewed vocabulary covers more everyday topics. The index contains 10,377 general rows, 1,707 chat rankings and 366 rows with one intervening word. No raw messages or personal names were added to the conversational vocabulary. When two words are available, the three context weights are 1, 0.35 and 0.04 respectively. Each count is divided by the row total plus five to reduce the influence of sparse observations. General English rankings contribute more when conversational evidence is weak. Curated phrases keep priority. The development sample was used to compare settings before evaluation.

| Measure | 0.18 | 0.19 |
|---|---:|---:|
| Next word first | 31,471 (8.29%) | 32,094 (8.46%) |
| Within three | 54,218 (14.29%) | 55,230 (14.55%) |
| Positions with suggestions | 333,636 | 334,513 |
| First after all digits | 80.25% | 80.28% |

The same 37,606 held-out messages give 379,485 next-word opportunities and 417,091 total words. The improvement is modest. Most next words still need typing. The last line measures complete digit sequences, including the first word of each message.

## Improvements in 0.18

The next-word strip gives repeated chat phrases more weight. For example, “on our” now offers “meeting”. When fewer than three words fit the immediate context, the predictor looks one word farther back. The pattern “see … tomorrow” can work with an unfamiliar name in the middle. Explicit phrases like “see you later” keep their priority.

The offline index has 10,368 general rows, 1,583 chat rankings and 345 rows that allow one intervening word. The last two lists rank up to three words seen in at least two distinct normalized training messages. They only affect next-word predictions. Training stops at excluded words and punctuation. The general model retains the three-observation threshold described below. The dictionary of telephone spellings is unchanged.

| Before pressing any digits for the next word | 0.17 | 0.18 |
|---|---:|---:|
| Correct first | 29,414 (7.75%) | 31,471 (8.29%) |
| Correct within three | 48,863 (12.88%) | 54,218 (14.29%) |
| Positions with suggestions | 286,271 | 333,636 |

The same 37,606 held-out messages include 379,485 prediction opportunities, including positions where the strip stayed empty. This gives 5,355 more matches in the first three. More frequent suggestions can also be distracting. On this sample, most next words still need typing. After entering all digits, first-choice accuracy stayed at 80.25% and top-three accuracy at 88.14% over 417,091 words. These are simulated results on the public SMS sample, not measurements of personal typing speed.

## Research and choices

- **Context and ambiguity.** [Gong, Tarasewich and MacKenzie](https://www.yorku.ca/mack/Nordichi2008-p152.pdf) studied how contextual ordering affects the number of presses needed on ambiguous keypads. Matty uses a compact word-pair and three-word model with a few conversational preferences. It uses two preceding words when available, then one, then the default ranking. “Going” promotes “home” for 4663, while “sounds” favors “good”.
- **Frequency and coverage.** [wordfreq](https://pypi.org/project/wordfreq/3.1.1/) brings modern usage and inflected forms. [Moby](https://www.gutenberg.org/ebooks/3201) preserves less common words. The combined index covers 77,333 vocabulary entries, plus partial spellings. Word forms compete by frequency and conversational priority. Early prototypes placed completions before many full matches and cost more button presses. The final index keeps full matches ahead of longer completions.
- **Whole-word predictions.** The [Tatoeba CC0 export](https://tatoeba.org/en/downloads) supplied 41,516 English sentences. The general model keeps repeated continuations with at least three observations, with bounded lists and some local chat phrases. Version 0.16 had 10,150 indexed contexts. Version 0.17 combines these counts with repeated short conversational phrases for a total of 10,366 contexts. A [study of the attention cost of suggestions](https://research.google/pubs/a-costbenefit-study-of-text-entry-suggestion-interaction/) informed the decision to offer three next words briefly after a space. They never take focus or obscure the draft. [Traditional T9](https://ddimo.eu/tt9/manual/) also supports stepping backward through candidates, useful when overshooting with a remote.
- **Offline operation.** Prediction uses two sorted read-only indexes, loaded on first use. Matty reads at most 64 characters before the current word in the chat editor to extract up to three words. Explicit alternate choices are held in a bounded map for the current editing session. Focus loss, channel change, account change and mode preference changes clear the map. No message history, contacts, private vocabulary file, global keyboard hooks, model downloads or network service are used. Passwords and one-time codes stay literal. Search uses the word list without chat context.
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
