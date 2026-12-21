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
