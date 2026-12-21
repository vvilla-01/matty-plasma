"""Shared keypad spelling rules for the offline index and the chat editor."""

KEYS = str.maketrans("abcdefghijklmnopqrstuvwxyz", "22233344455566677778889999", "'")

# Only the predictor uses these aliases. Never rewrite a person's draft.
SHORT_FORMS = {
    "u": "you",
    "ur": "your",
    "im": "i'm",
    "ive": "i've",
    "dont": "don't",
    "cant": "can't",
    "wont": "won't",
    "didnt": "didn't",
    "doesnt": "doesn't",
    "isnt": "isn't",
    "whats": "what's",
    "thats": "that's",
    "youre": "you're",
    "pls": "please",
    "plz": "please",
    "tmr": "tomorrow",
    "msg": "message",
    "thx": "thanks",
    "dun": "don't",
    "abt": "about",
    "lets": "let's",
    "havent": "haven't",
    "couldnt": "couldn't",
}

# Sparse contexts include uncommon devices and dates. Supply plausible
# continuations without moving a specific phrase such as "see you later".
TOPICS = {
    word: ("@" + words.split()[0], choices.split())
    for words, choices in (
        ("monday tuesday wednesday thursday friday saturday sunday", "at night morning"),
        ("tomorrow yesterday today", "at morning afternoon"),
        ("morning afternoon evening night midnight lunch dinner", "at tomorrow then"),
        ("seconds minutes hours days weeks months years", "ago later left"),
        ("meeting class practice training", "at starts tomorrow"),
        ("home here there outside office town station", "at now soon"),
        (
            "headset mic microphone webcam camera audio video bluetooth keyboard keypad remote controller "
            "laptop tv phone screen pc computer volume wifi connection",
            "is works fine",
        ),
        (
            "stream clip song film show movie book game post photo message picture file gif replay app server "
            "channel chat room link feed profile password emoji plugin",
            "is from was",
        ),
        ("text call ping tell email notify dm invite ask remind", "me you them"),
        ("hi hey hello yo", "there how everyone"),
        ("yes yeah yup yep ok okay sure alright", "i will thanks"),
        ("going coming leaving arriving heading driving walking moving", "to home back"),
        (
            "typing writing playing watching working looking getting feeling talking waiting checking reading "
            "trying doing listening streaming running thinking uploading downloading editing studying sending "
            "joining saying eating asking hearing",
            "the with it",
        ),
        ("speak talk meet hang", "with to later"),
        ("everyone anyone everybody anybody someone somebody", "is was wants"),
        (
            "happy good sad sleepy tired late hungry bored sick pretty awesome excited angry surprised sorry "
            "scared busy ready fine",
            "to about for",
        ),
        ("i you we they", ""),
        ("he she it", ""),
        ("my your his our their", ""),
        ("can could will should may would might", ""),
        ("me us him her them", ""),
        ("can't don't won't wouldn't shouldn't couldn't didn't cannot", ""),
        ("why where what when how who", "do are is"),
        (
            "play watch share get open send check try join read use see update change download install copy "
            "find hear finish fix buy do need like have start cancel stop mute restart",
            "the a it",
        ),
    )
    for word in words.split()
}

# Expand shorthand only for the next-word model. A draft keeps its exact
# spelling and a complete number sequence keeps its normal dictionary ranking.
CHAT_EXPANSIONS = {
    alias: tuple(phrase.split())
    for names, phrase in (
        ("ty", "thank you"),
        ("otw", "on the way"),
        ("bbl", "be back later"),
        ("ily", "i love you"),
        ("hbu", "how about you"),
        ("wbu", "what about you"),
        ("np", "no problem"),
        ("r", "are"),
        ("b", "be"),
        ("c", "see"),
        ("y", "why"),
        ("n", "and"),
        ("k kk", "ok"),
        ("okie", "okay"),
        ("yeap", "yeah"),
        ("wht wat", "what"),
        ("dat", "that"),
        ("nite", "night"),
        ("tmrw tmw tml", "tomorrow"),
        ("shld", "should"),
        ("cld", "could"),
        ("wld", "would"),
        ("goin", "going"),
        ("gud gd", "good"),
        ("frm", "from"),
        ("sch", "school"),
        ("nxt", "next"),
        ("thru", "through"),
        ("wif", "with"),
        ("ppl", "people"),
        ("msgs", "messages"),
        ("txt", "text"),
        ("sry srry", "sorry"),
        ("thnx thanx tks", "thanks"),
        ("nvr", "never"),
        ("cuz coz cos bc", "because"),
        ("wk", "week"),
        ("wks", "weeks"),
        ("hr", "hour"),
        ("hrs", "hours"),
        ("mins", "minutes"),
        ("rlly", "really"),
        ("bday", "birthday"),
        ("thk tink", "think"),
        ("juz jus", "just"),
        ("gonna", "going to"),
        ("wanna", "want to"),
        ("gotta", "have to"),
        ("omw", "on my way"),
        ("lmk", "let me know"),
        ("idk", "i don't know"),
        ("dunno", "don't know"),
        ("brb", "be right back"),
        ("gm", "good morning"),
        ("gn", "good night"),
        ("gtg", "got to go"),
        ("btw", "by the way"),
        ("rn", "right now"),
        ("nvm", "never mind"),
        ("arent", "aren't"),
        ("werent", "weren't"),
        ("wasnt", "wasn't"),
        ("wouldnt", "wouldn't"),
        ("youll", "you'll"),
        ("youve", "you've"),
        ("hasnt", "hasn't"),
        ("hadnt", "hadn't"),
        ("shouldnt", "shouldn't"),
        ("theyre", "they're"),
        ("whos", "who's"),
        ("hahaha hahahaha hehe", "haha"),
        ("lols", "lol"),
    )
    for alias in names.split()
}
SMS_STYLE = frozenset(
    "u ur r y n c b wat wht dat tmr tml tmrw goin ppl nxt frm thru wif msg dun pls shld cld wld thx".split()
)
SHORT_PRONOUNS = {"you": "u", "your": "ur"}
