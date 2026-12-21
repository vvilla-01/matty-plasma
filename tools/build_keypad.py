#!/usr/bin/env python3
"""Build the offline T9 index. See matty/keypad-NOTICE.md for sources and licenses."""

import bz2
import gzip
import hashlib
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from matty.keypad_words import KEYS, SHORT_FORMS, TOPICS
from tools.keypad_corpus import samples

SOURCES = {
    "freq.txt": "ace4ecc06acf0d3df397cf4d680d0d9c7a308e4860c10eb9b9edf2f4e31076c9",
    "freq-int.txt": "179f741bbedba1aec01c134a2f399518d46372acb79995ed19ead76a8c55410b",
    "eng_sentences_CC0.tsv.bz2": "5f618742ccf2485934b2f56573d6b4f61bc7a6ccc6e87e0c12ddb6a47f554cfa",
    "large_en.msgpack.gz": "dffae8066b78dce0a6667cf5f58e567054f902674667090a7ac8a8a44628b05c",
    "common.txt": "c7aa03c522e9e28bba1db692372119f21c73c646671af24b53a840e2d6f84fa7",
}


# Prefer conversational vocabulary over older formal or technical usages.
# The core words keep short text abbreviations from displacing everyday terms.
CORE = """
one two three four five six seven eight nine ten zero any way much big top per
fun mom walk bag cat sky hat world yes hello tonight tomorrow
""".split()

CHAT = """
not well hmm how what who why when where there the find bus dear say time be back school today
tomorrow really text voice need sound yes typing a i u s n d k x b c e f g h j l m o p q r t v w y z
hi hey hello good home gone hood world no ok okay thanks thank you see me so by if or am as an oh ah
ha pm tv up yo of we are on in go to do at it is can my us its your for and he i'm im don't can't
won't didn't doesn't isn't shouldn't couldn't wouldn't i'll i've i'd we're we'll you're they're that's
what's let's there's it's here's you'll you've haven't hasn't aren't wasn't weren't she'll he'll how's
too all get id ad ex ma ai pc pi uk eu vr hd ip io dm now have here new more like love that this then
them just want great cool nice done sure happy birthday later morning night tonight evening weekend
soon ready wait away late sorry please again help call talk join room chat message team meeting meet
send read reply post clip clips live watch watching play game games gaming stream audio video volume
mute mic camera headset headphones remote phone online offline everyone friends family house work out
lunch dinner coffee pizza food quick check try link share file photo picture movie show music news
update matty mattermost mumble kde plasma qubes linux fedora selinux android bigscreen wifi server
channel log login password code settings app plugin bug fix test testing tested tests texting sending
seeing trying talking checking joining calling playing streaming working coming going leaving doing
making looking waiting upload uploading download downloading disconnect reconnect reconnecting muting
muted unmute replay pause resume webcam bluetooth microphone laptop notification would could should
think from getting people anyone hear afternoon fine sounds awesome lol haha yeah yep nope wow thx cya
brb afk idk buy btw omg ping emoji gif ur ya yup nah cuz dun dont cant wont didnt couldnt wouldnt
havent arent isnt wasnt doesnt youre theyre lets ill ive ll gg kk np omw gn gm ty rn irl asap ngl tbh
lmk imo fyi pls plz alr yall yeh yea yikes okie hehe ahh ohh hmmm ooh ooo gotta kinda gonna wanna nvm
msg msgs fr sms ez jk xd gl nt tmr thurs wed fri tue sat sun jan feb apr aug sep oct nov dec heard
fixed fixes lag lagging down reset reboot calls joined leave left mics unmuted unmuting deafened
keyboard keypad streams streamers streamed screen screenshare pinged dropping crashes crashed crashing
config logout logged signing signed connection disconnected blocked changed updated updates updating
installing installed install tried works worked connected connecting posted replied accepted seen sent
replies messages youtube twitch github discord spotify telegram signal whatsapp wireguard wayland xorg
pipewire oops hee sigh huh yay ttyl bah oof oop sob dunno duh meh thru tho coz cos ouch tyvm til sup
nw bruh hbu wtf rofl lmao regarding tom sos gd idc fwiw ily afaik rlly ic bbl wyd bday smh chatgpt
icymi abt ab iirc com net org pdf docs ppt pic pics questions answers person deleted wrote reaction
reactions controller captions subtitle subtitles demo popcorn laggy lower higher restart delay tired
meant
""".split()


def checked(folder, name):
    data = (folder / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCES[name]:
        raise ValueError(f"Unexpected source file {name}")
    return data


def build(folder):
    import msgpack  # Regeneration only. Neither the app nor the RPM build needs this.

    data = gzip.decompress(checked(folder, "large_en.msgpack.gz"))
    header, *buckets = msgpack.unpackb(data, raw=False)
    if header != {"format": "cB", "version": 1}:
        raise ValueError("Unexpected wordfreq format")

    # Rank familiar inflections ahead of rare dictionary entries, then fall
    # back to Moby. Avoid obscure abbreviations in the shortest sequences.
    ranked = dict.fromkeys([*CORE, *CHAT])
    for bucket in buckets[:650]:
        for word in bucket:
            if re.fullmatch("[a-z]{3,20}", word):
                ranked.setdefault(word)
    for name in ("freq.txt", "freq-int.txt"):
        for line in checked(folder, name).decode("latin1").splitlines():
            word = line.split()[-1] if line.split() else ""
            if re.fullmatch("[a-z]{3,20}", word):
                ranked.setdefault(word)
    common = checked(folder, "common.txt").decode("latin1").splitlines()
    for word in common:
        if re.fullmatch("[a-z]{3,20}", word):
            ranked.setdefault(word)

    exact, prefixes, completions = {}, {}, {}
    for rank, word in enumerate(ranked):
        digits = word.translate(KEYS)
        exact.setdefault(digits, []).append(word)
        plain = word.replace("'", "")
        for n in range(1, len(digits)):
            key = digits[:n]
            prefixes.setdefault(key, plain[:n])
            if rank < 14000 and n >= 3:
                options = completions.setdefault(key, [])
                if len(options) < 3:
                    options.append(word)
    # Show the start of a familiar word ahead of an obscure abbreviation.
    # Keep every real spelling and make likely completions easy to select.
    familiar = set(list(ranked)[:6000])
    lines = []
    for key in sorted(exact.keys() | prefixes.keys()):
        words = exact.get(key, [])
        more = completions.get(key, [])
        if not words or (more and words[0] not in familiar and prefixes[key] in words):
            words = [prefixes[key], *words]
        options = [*words, *more]
        options = list(dict.fromkeys(options))
        lines.append(f"{key} {' '.join(options)}\n")
    return "".join(lines), set(ranked)


# Only these short chat words and reviewed everyday vocabulary can influence
# rankings from the SMS sample. Do not copy names or arbitrary abbreviations.
EVERYDAY = {
    word
    for word in CORE
    + CHAT
    + """
able about actually after ago agree ahead almost alone already alright also always another anything
anyway around ask asked asleep ate attend available bad because been before being best better bit
book both bought boy break bring brother brought but called came cannot car care case cause chance
change class come confirm couple course dad day decided depends did different discuss does door
dreams drink drop each early eat else email end ended enjoy even every everything far fast feel fell
few finish finished first floor fly forget forgot forward found free friday friend front full gets
girl give got group guess guys had half hang happen happened hard has having head helping her him
his hope hopefully hour idea instead interested keep kind knew know knows last least lesson let
likely little long look looks lost lot lots luck mail make many may maybe mean means middle might
min mind mins minute minutes miss missed monday money most must name near never next nothing number
off office old once only open other our over paper parents part pass pay pick place plan planning
possible price probably problem put quite reach reached remember remind rest right safe said same
save saw says seat second seem seems shall she shut since sleep sleeping small some someone
something start stay still stop study stuff such sunday supposed take taking talked tell than they
thing things thinking though thought through till together told took town train understand until use
used usual very wake wanted wants was water week weeks went were whether which while whole will wish
with within without woke wonder worries worry write wrong year yet
absolutely anywhere awake broke busy catch custom den dog drive due earlier eh either favorite
finally gave gimme honestly hours ideas job loves man outside paid ppl reading reason results
somebody stories tmrw totally weather yourself zoo
account add address along angry answer anytime apply asking bank bed believe bet between breakfast
business buying bye cake camp canteen card close collect company computer contact cook copy crazy
cute dance date days decide definitely doc dude during easy eating ends enough ever exam express
extra face feeling fetch form guy gym hair hall hand happiness heart high hold holiday hospital
hostel hot hotel hug hungry ice important inside interview into issue lab lazy lecture level life
low lucky made mall math matter met mine missing month mum myself order own page pain party past
personal plus practice present presentation pretty project rain random real receive red report
return ring run sad saying service set she's shirt shop shopping short sick side sign sing sir
sister sitting slot slow smile somewhere song stand station staying stuck super sweet table tea
teach their those throw tight training treat trip true tuition type via walking wear weird whatever
wonderful yesterday yours
""".split()
    if len(word) > 1 or word in {"a", "i"}
}


def conversation_counts(messages):
    """One vote per continuation per distinct message, even in repeated phrases."""
    counts = defaultdict(Counter)
    for words in messages:
        observed = set()
        prior = []
        for position, token in enumerate(words):
            word = SHORT_FORMS.get(token, token)
            if word not in EVERYDAY:
                prior = []
                continue
            # Group frequent four-letter and longer words by their first two
            # digits. They supply completions only when the context lacks one.
            digits = word.translate(KEYS)
            if len(digits) >= 4:
                observed.add(("#" + digits[:2], word))
            if prior:
                if prior[-1] in TOPICS:
                    observed.add((TOPICS[prior[-1]][0], word))
                if position == len(prior):
                    observed.add(("!" + ".".join(prior), word))
                observed.add((prior[-1], word))
                if len(prior) == 2:
                    observed.add((".".join(prior), word))
                    observed.add(("^" + prior[0], word))
            prior = [*prior[-1:], word]
        for key, word in observed:
            counts[key][word] += 1
    return counts


def build_context(folder, vocabulary, conversations):
    """Keep repeated continuations, never raw sentences or single observations."""
    counts = defaultdict(Counter)
    source = bz2.decompress(checked(folder, "eng_sentences_CC0.tsv.bz2")).decode()
    for row in source.splitlines():
        _, language, sentence, *_ = row.split("\t")
        if language != "eng":
            continue
        prior = []
        for token in re.findall(r"[a-zA-Z]+(?:'[a-zA-Z]+)?|[^\s]", sentence.replace("’", "'")):
            word = token.lower()
            # Stop at punctuation, names and unknown words. Don't bridge gaps.
            if word not in vocabulary or (prior and token[0].isupper() and word != "i"):
                prior = []
                continue
            if prior:
                counts[prior[-1]][word] += 1
                if len(prior) == 2:
                    counts[".".join(prior)][word] += 1
            prior = [*prior[-1:], word]
    # Give conversational usage precedence over textbook English. Never
    # include a pair or triple on the strength of isolated observations.
    # Keep the short conversational lists separate from the broader dictionary.
    # A ^ row predicts across exactly one intervening reviewed word.
    lines = []
    for key, options in conversation_counts(conversations).items():
        repeated = sorted(
            (word for word, n in options.items() if n >= 2 and word in vocabulary),
            key=lambda word: (-options[word], word),
        )
        if repeated:
            if key.startswith("#"):
                lines.append(f"{key} {' '.join(repeated[:2])}\n")
                continue
            label = key if key.startswith(("^", "!", "@")) else "+" + key
            # Keep aggregate support for interpolation. Never include a singleton.
            ranked = (f"{word}:{options[word]}" for word in repeated[:10])
            lines.append(f"{label} {' '.join(ranked)}\n")
        if key.startswith(("^", "!", "@")):
            continue
        for word, n in options.items():
            if n >= 3 and word in vocabulary:
                counts[key][word] += 20 * n
    for key in counts:
        order = sorted(counts[key].items(), key=lambda pair: (-pair[1], pair[0]))
        options = [word for word, n in order[:24] if n >= 3]
        if options:
            lines.append(f"{key} {' '.join(options)}\n")
    return "".join(sorted(lines))


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[1] / "matty" / "keypad-en.txt"
    folder = Path(sys.argv[1])
    index, vocabulary = build(folder)
    if (folder / "eng_sentences_CC0.tsv.bz2").exists():
        model = build_context(folder, vocabulary, samples(folder / "nus.zip", "train"))
        target.with_name("keypad-context.txt").write_text(model, encoding="ascii")
    target.write_text(index, encoding="ascii")
